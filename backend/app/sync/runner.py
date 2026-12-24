"""Decides what is due, runs it, and records every attempt.

The same code runs in the web server's background thread, in the scheduled
GitHub Action, and by hand:  python -m backend.app.sync.runner [--force] [source ...]
"""

from __future__ import annotations

import argparse
import logging
import threading
import time
from datetime import datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ..config import get_settings
from ..database import session_factory, utcnow
from ..models import Authority, SyncRun
from .sources import SOURCES, Source, SourceError

log = logging.getLogger("traffic_sentinel.sync")
RETRY_AFTER = timedelta(minutes=10)
BUSY = "HTTP 429"
KEEP_RUNS = timedelta(days=30)


def scopes(db: Session, source: Source) -> list[str]:
    if source.scope == "authority":
        return list(db.scalars(select(Authority.slug).order_by(Authority.slug)))
    return ["all"]


def last_run(db: Session, source: str, scope: str, ok: bool | None = None) -> SyncRun | None:
    query = select(SyncRun).where(SyncRun.source == source, SyncRun.scope == scope)
    if ok is not None:
        query = query.where(SyncRun.ok == ok)
    return db.scalar(query.order_by(SyncRun.finished_at.desc()).limit(1))


def told_to_wait(db: Session, source: Source, now: datetime) -> bool:
    """The provider said "too many requests" recently: leave the whole source alone."""
    return db.scalar(select(SyncRun.id).where(
        SyncRun.source == source.name, SyncRun.error == BUSY,
        SyncRun.finished_at > now - 3 * RETRY_AFTER).limit(1)) is not None


def is_due(db: Session, source: Source, scope: str, now: datetime) -> bool:
    latest = last_run(db, source.name, scope)
    if latest is None:
        return True
    wait = source.every if latest.ok else min(RETRY_AFTER, source.every)
    return now - latest.finished_at >= wait


def _describe(exc: Exception) -> str:
    """Short and safe to publish: no URLs with parameters, no stack traces."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, SourceError):
        return str(exc)[:200]
    return type(exc).__name__


def run_one(sessions: sessionmaker, client: httpx.Client, source: Source, scope: str) -> bool:
    try:
        with sessions() as db, db.begin():
            rows, newest = source.run(db, client, scope)
            db.add(SyncRun(source=source.name, scope=scope, ok=True, rows=rows, newest=newest))
        log.info("%s/%s: %d rows", source.name, scope, rows)
        return True
    except Exception as exc:  # one bad source must not stop the others
        log.warning("%s/%s failed: %s", source.name, scope, _describe(exc))
        log.debug("details", exc_info=True)
        with sessions() as db, db.begin():
            db.add(SyncRun(source=source.name, scope=scope, ok=False, error=_describe(exc)))
        return False


def run_due(sessions: sessionmaker, *, only: list[str] | None = None, force: bool = False,
            client: httpx.Client | None = None, stop: threading.Event | None = None,
            seconds: float | None = None) -> dict[str, list[int]]:
    """Run everything that is due. Returns {source: [succeeded, failed]}.

    With ``seconds``, nothing new starts after that time; the rest waits for the next run.
    """
    ends = None if seconds is None else time.monotonic() + seconds
    own = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=True,
                                    transport=httpx.HTTPTransport(retries=2),  # slow links: try to connect 3 times
                                    headers={"User-Agent": get_settings().http_user_agent})
    tally: dict[str, list[int]] = {}
    try:
        for source in SOURCES.values():
            if only and source.name not in only:
                continue
            with sessions() as db:
                now = utcnow()
                if not force and told_to_wait(db, source, now):
                    continue
                due = [s for s in scopes(db, source) if force or is_due(db, source, s, now)]
                # Longest waiting first, so a place that keeps failing cannot hold up the others.
                tried = {s: run.finished_at for s in due if (run := last_run(db, source.name, s))}
                due.sort(key=lambda s: (s in tried, tried.get(s, now)))
            for i, scope in enumerate(due):
                if stop and stop.is_set():
                    return tally
                if ends is not None and time.monotonic() >= ends:
                    log.warning("%s: out of time, %d left for the next run", source.name, len(due) - i)
                    break
                if i:
                    with sessions() as db:
                        if told_to_wait(db, source, now + timedelta(seconds=1)) and not force:
                            break
                if i and source.pause:
                    (stop.wait if stop else time.sleep)(source.pause)
                ok = run_one(sessions, client, source, scope)
                tally.setdefault(source.name, [0, 0])[0 if ok else 1] += 1
        with sessions() as db, db.begin():
            db.execute(delete(SyncRun).where(SyncRun.finished_at < utcnow() - KEEP_RUNS))
    finally:
        if own:
            client.close()
    return tally


def freshness(db: Session) -> list[dict]:
    """How old is each source, honestly? Judged by its worst scope."""
    now, out = utcnow(), []
    for source in SOURCES.values():
        good, failing = [], []
        names = scopes(db, source)
        for scope in names:
            success, latest = last_run(db, source.name, scope, ok=True), last_run(db, source.name, scope)
            if success:
                good.append(success)
            if latest and not latest.ok:
                failing.append({"scope": scope, "error": latest.error, "at": latest.finished_at})
        oldest = min((g.finished_at for g in good), default=None)
        if not good:
            status = "NO_DATA"
        elif len(good) < len(names):
            status = "PARTIAL"
        elif now - oldest > source.stale_after:
            status = "STALE"
        else:
            status = "LIVE"
        out.append({
            "source": source.name, "title": source.title, "status": status,
            "last_synced": oldest, "newest_observation": max((g.newest for g in good if g.newest), default=None),
            "refresh_minutes": int(source.every.total_seconds() // 60),
            "stale_minutes": int(source.stale_after.total_seconds() // 60),
            "covered": f"{len(good)}/{len(names)}", "failing": failing,
            "licence": source.licence, "link": source.link, "note": source.note,
        })
    return out


class BackgroundSync:
    """Checks once a minute for anything due, in a daemon thread."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="sync", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                run_due(session_factory(), stop=self._stop)
            except Exception:
                log.exception("sync pass failed")
            self._stop.wait(60)


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the open-data sources")
    parser.add_argument("sources", nargs="*", choices=[*SOURCES, []], default=[])
    parser.add_argument("--force", action="store_true", help="ignore the refresh intervals")
    parser.add_argument("--minutes", type=float, help="start nothing new after this long")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    tally = run_due(session_factory(), only=args.sources, force=args.force,
                    seconds=args.minutes * 60 if args.minutes else None)
    for name, (good, bad) in tally.items():
        print(f"{name}: {good} ok, {bad} failed")
    # Fail only if everything failed; single outages show up in /public/freshness.
    return 1 if tally and not any(good for good, _ in tally.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Crash import: strict, safe to repeat, and never drops a row without saying so."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from analysis.grid import Grid
from analysis.stats import haversine_m

from ..database import utcnow
from ..models import Authority, Crash, Site
from ..schemas import CrashIn

COLUMNS = ("external_ref", "occurred_at", "severity", "lat", "lon", "deaths",
           "serious_injuries", "slight_injuries", "road_users")
REQUIRED = COLUMNS[:5]
PERSONAL = re.compile(r"name|phone|tel|mobile|contact|address|plate|registration|licen[cs]e|"
                      r"passport|\bnin\b|national_?id|email|birth", re.I)
MAX_ROWS = 20_000
MAX_KM = 80
SITE_RADIUS_M = 50
MAX_ERRORS = 5_000


class ImportRejected(ValueError):
    def __init__(self, message: str, errors: list[dict] | None = None, valid_rows: int = 0):
        super().__init__(message)
        self.errors, self.valid_rows = errors or [], valid_rows


def as_utc(value: datetime, authority: Authority) -> datetime:
    """A time without a zone is local time at the council."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(authority.timezone))
    return value.astimezone(UTC)


def site_finder(db: Session, authority: Authority) -> Callable[[float, float], str | None]:
    """A function giving the nearest site within SITE_RADIUS_M of a crash, or None."""
    sites = list(db.scalars(select(Site).where(Site.authority_id == authority.id).order_by(Site.id)))
    grid = Grid([(s.lat, s.lon) for s in sites], SITE_RADIUS_M)

    def nearest(lat: float, lon: float) -> str | None:
        best = min(grid.near(lat, lon), default=None)
        return sites[best[1]].id if best else None

    return nearest


def parse_csv(raw: bytes) -> tuple[list[CrashIn], list[dict]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportRejected("The file is not UTF-8 text. Save it as 'CSV UTF-8'.") from None
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in reader.fieldnames or []]
    personal = [h for h in header if PERSONAL.search(h)]
    if personal:
        raise ImportRejected("Remove columns with personal data first: " + ", ".join(personal[:10]))
    missing, unknown = set(REQUIRED) - set(header), set(header) - set(COLUMNS)
    if missing or unknown:
        raise ImportRejected("; ".join(filter(None, (
            missing and "missing columns: " + ", ".join(sorted(missing)),
            unknown and "unknown columns: " + ", ".join(sorted(unknown)[:10])))))
    reader.fieldnames = header
    good, errors, seen = [], [], set()
    for line, row in enumerate(reader, start=2):
        if line > MAX_ROWS + 1:
            raise ImportRejected(f"More than {MAX_ROWS} rows. Split the file.")
        if None in row or None in row.values():
            errors.append({"line": line, "problem": "wrong number of columns"})
            continue
        clean = {k: v.strip() for k, v in row.items() if v.strip()}
        if "road_users" in clean:
            clean["road_users"] = [u.strip() for u in clean["road_users"].split("|") if u.strip()]
        try:
            crash = CrashIn.model_validate(clean)
        except ValidationError as exc:
            first = exc.errors(include_url=False, include_input=False)[0]
            where = ".".join(str(p) for p in first["loc"])
            errors.append({"line": line, "problem": f"{where}: {first['msg']}".lstrip(": ")})
            continue
        if crash.external_ref in seen:
            errors.append({"line": line, "problem": "external_ref appears twice in the file"})
            continue
        seen.add(crash.external_ref)
        good.append(crash)
    return good, errors


def place_problem(authority: Authority, crash: CrashIn, now: datetime) -> str | None:
    if as_utc(crash.occurred_at, authority) > now:
        return "occurred_at is in the future"
    km = haversine_m(authority.lat, authority.lon, crash.lat, crash.lon) / 1000
    if km > MAX_KM:
        return f"location is {km:.0f} km from {authority.name}; are lat and lon swapped?"
    return None


def store(db: Session, authority: Authority, crashes: list[CrashIn]) -> dict:
    """Insert new crashes and update known ones, matched on external_ref."""
    nearest_site = site_finder(db, authority)
    refs = [c.external_ref for c in crashes]
    known: dict[str, Crash] = {}
    for i in range(0, len(refs), 500):
        known |= {c.external_ref: c for c in db.scalars(select(Crash).where(
            Crash.authority_id == authority.id, Crash.external_ref.in_(refs[i:i + 500])))}
    added = 0
    for item in crashes:
        row = known.get(item.external_ref)
        if row is None:
            row = Crash(authority_id=authority.id, external_ref=item.external_ref)
            db.add(row)
            added += 1
        for field in ("severity", "lat", "lon", "deaths", "serious_injuries", "slight_injuries"):
            setattr(row, field, getattr(item, field))
        row.road_users = sorted(set(item.road_users))
        row.occurred_at = as_utc(item.occurred_at, authority)
        row.site_id = nearest_site(item.lat, item.lon)
    db.flush()
    return {"added": added, "updated": len(crashes) - added}


def import_csv(db: Session, authority: Authority, raw: bytes, dry_run: bool,
               skip_bad_rows: bool = False) -> dict:
    """One bad row stops the file, unless the council chose to save the good rows only."""
    parsed, errors = parse_csv(raw)
    now, crashes = utcnow(), []
    for crash in parsed:
        problem = place_problem(authority, crash, now)
        if problem:
            errors.append({"external_ref": crash.external_ref, "problem": problem})
        else:
            crashes.append(crash)
    if errors and not (skip_bad_rows and crashes):
        raise ImportRejected(f"{len(errors)} rows have problems. Nothing was saved.",
                             errors[:MAX_ERRORS], len(crashes))
    if not crashes:
        raise ImportRejected("The file has no rows.")
    skipped = {"skipped": len(errors)} if errors else {}
    if dry_run:
        return {"dry_run": True, "valid_rows": len(crashes), **skipped}
    return {**store(db, authority, crashes), **skipped}


def reassign_sites(db: Session, authority: Authority) -> None:
    """After a site is added, give every crash its nearest site again."""
    nearest_site = site_finder(db, authority)
    for crash in db.scalars(select(Crash).where(Crash.authority_id == authority.id)):
        crash.site_id = nearest_site(crash.lat, crash.lon)
    db.flush()

"""Turns stored crashes into rankings, clusters and evaluations."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from analysis.evaluation import evaluate, expected_before
from analysis.hotspots import Point, find_clusters
from analysis.screening import SiteCount, screen
from analysis.volume import crashes_per_million, vehicles_per_day

from ..database import utcnow
from ..models import Authority, Crash, Intervention, Site, TrafficCount

INJURY = ("fatal", "serious", "slight")


def _day_start(day: date, authority: Authority) -> datetime:
    return datetime.combine(day, time(), ZoneInfo(authority.timezone)).astimezone(UTC)


def _counts(db: Session, authority: Authority, start: datetime, end: datetime,
            severities: tuple[str, ...]) -> dict[str, int]:
    return dict(db.execute(
        select(Crash.site_id, func.count()).where(
            Crash.authority_id == authority.id, Crash.site_id.is_not(None),
            Crash.occurred_at >= start, Crash.occurred_at < end, Crash.severity.in_(severities))
        .group_by(Crash.site_id)).all())


def daily_vehicles(db: Session, authority: Authority) -> dict[str, float]:
    """Vehicles a day at each site whose cameras all cover the whole day.

    Uses the newest two weeks of each camera. Each camera name is one counting line,
    and the lines at a site are added together.
    """
    zone, totals = ZoneInfo(authority.timezone), {}
    cameras = db.execute(
        select(TrafficCount.site_id, TrafficCount.camera, func.max(TrafficCount.started_at))
        .where(TrafficCount.authority_id == authority.id)
        .group_by(TrafficCount.site_id, TrafficCount.camera)).all()
    for site, camera, newest in cameras:
        rows = db.scalars(select(TrafficCount).where(
            TrafficCount.site_id == site, TrafficCount.camera == camera,
            TrafficCount.started_at > newest - timedelta(days=14)))
        daily = vehicles_per_day([
            (r.started_at.astimezone(zone), r.minutes,
             sum(n for kind, n in r.counts.items() if kind != "pedestrian")) for r in rows])
        totals.setdefault(site, []).append(daily)
    return {site: sum(lines) for site, lines in totals.items() if None not in lines}


def screening(db: Session, authority: Authority, years: int, severities: tuple[str, ...]) -> dict:
    """The window ends at the newest crash on file, so late data entry is not read as safety."""
    span = select(func.min(Crash.occurred_at), func.max(Crash.occurred_at)).where(
        Crash.authority_id == authority.id)
    first, newest = db.execute(span).one()
    sites = {s.id: s for s in db.scalars(select(Site).where(Site.authority_id == authority.id))}
    if newest is None or not sites:
        return {"status": "NOT_ENOUGH_DATA", "reason": "Add sites and import crashes first.",
                "sites": []}
    end = newest + timedelta(seconds=1)
    start = max(end - timedelta(days=365.25 * years), first)
    covered = (end - start).days / 365.25
    if covered < 0.95:
        return {"status": "NOT_ENOUGH_DATA", "sites": [],
                "reason": "At least one year of crashes is needed to rank sites."}
    counts = _counts(db, authority, start, end, severities)
    ranked = screen([SiteCount(s.id, s.reference_group, counts.get(s.id, 0))
                     for s in sites.values()], covered)
    traffic = daily_vehicles(db, authority)
    rows = [{**asdict(r), "name": sites[r.site_id].name, "lat": sites[r.site_id].lat,
             "lon": sites[r.site_id].lon, "vehicles_per_day": traffic.get(r.site_id),
             "crashes_per_million_vehicles": crashes_per_million(
                 r.crashes, traffic.get(r.site_id, 0), covered)} for r in ranked]
    return {"status": "OK", "from": start, "to": newest, "years": round(covered, 2),
            "severities": severities, "sites": rows,
            "method": "HSM method of moments (docs/METHODOLOGY.md)"}


def clusters(db: Session, authority: Authority, years: int, radius_m: float, minimum: int) -> list[dict]:
    """Groups of crashes away from every known site."""
    since = utcnow() - timedelta(days=365.25 * years)
    rows = db.scalars(select(Crash).where(
        Crash.authority_id == authority.id, Crash.site_id.is_(None), Crash.occurred_at >= since)
        .order_by(Crash.occurred_at.desc()).limit(20_000))
    found = find_clusters([Point(c.id, c.lat, c.lon, c.severity == "fatal") for c in rows],
                          radius_m, minimum)
    return [{"lat": round(c.lat, 6), "lon": round(c.lon, 6), "crashes": c.crashes,
             "fatal_crashes": c.fatal_crashes} for c in found]


def patterns(db: Session, authority: Authority, years: int) -> dict:
    since = utcnow() - timedelta(days=365.25 * years)
    zone = ZoneInfo(authority.timezone)
    hours, days, users, severity, months = Counter(), Counter(), Counter(), Counter(), Counter()
    deaths = 0
    for c in db.scalars(select(Crash).where(Crash.authority_id == authority.id,
                                            Crash.occurred_at >= since)):
        local = c.occurred_at.astimezone(zone)
        hours[local.hour] += 1
        days[local.strftime("%a")] += 1
        months[local.strftime("%Y-%m")] += 1
        severity[c.severity] += 1
        users.update(c.road_users)
        deaths += c.deaths
    return {"crashes": sum(severity.values()), "deaths": deaths, "by_severity": dict(severity),
            "by_hour": [hours[h] for h in range(24)],
            "by_day": {d: days[d] for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")},
            "by_month": dict(sorted(months.items())), "by_road_user": dict(users.most_common())}


def evaluate_intervention(db: Session, authority: Authority, item: Intervention,
                          years: int = 3) -> dict:
    """Compare equal windows either side of the works; the works period is left out."""
    first, newest = db.execute(select(func.min(Crash.occurred_at), func.max(Crash.occurred_at))
                               .where(Crash.authority_id == authority.id)).one()
    began = _day_start(item.works_started, authority)
    ended = _day_start(item.works_finished + timedelta(days=1), authority)
    if newest is None or newest <= ended or first >= began:
        return {"verdict": "NOT_ENOUGH_DATA", "reason": "Crashes are needed before and after the works."}
    window = min(timedelta(days=365.25 * years), newest - ended, began - first)
    if window < timedelta(days=365):
        return {"verdict": "NOT_ENOUGH_DATA",
                "reason": f"Only {window.days} days are available on both sides; a year is needed."}
    before = _counts(db, authority, began - window, began, INJURY)
    after = _counts(db, authority, ended, ended + window, INJURY)
    group = db.get(Site, item.site_id).reference_group
    treated = set(db.scalars(select(Intervention.site_id).where(
        Intervention.authority_id == authority.id)))
    peers = [s for s in db.scalars(select(Site).where(Site.authority_id == authority.id,
                                                      Site.reference_group == group))]
    ranked = {r.site_id: r for r in screen(
        [SiteCount(s.id, group, before.get(s.id, 0)) for s in peers], 1.0)}
    mine = ranked[item.site_id]
    if mine.expected_per_year is None:
        return {"verdict": "NOT_ENOUGH_DATA", "reason": mine.reason}
    expected, spread = expected_before(mine, len(peers))
    untreated = [s.id for s in peers if s.id not in treated]
    result = evaluate(expected, spread, after.get(item.site_id, 0),
                      sum(before.get(s, 0) for s in untreated),
                      sum(after.get(s, 0) for s in untreated))
    return {**asdict(result), "days_each_side": window.days, "crashes_before": mine.crashes,
            "comparison_sites": len(untreated)}

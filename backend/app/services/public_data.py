"""Everything the public portal shows. Used by the API and by the static snapshot."""

from __future__ import annotations

import json
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__
from ..config import ROOT, countries
from ..database import utcnow
from ..models import Authority, Indicator, NewsItem, RoadFeature, Weather
from ..sync.runner import freshness
from .insight import INJURY, screening

HEAVY_RAIN_MM = 7.6  # an hour; the usual meteorological threshold for heavy rain
MODERATE_RAIN_MM = 2.5
FOG_M = 1_000


def advisories(w: Weather) -> list[dict]:
    """Plain facts about road weather. Not a crash prediction."""
    out = []
    for code, when, rain, sight in (("now", "now", w.rain_mm, w.visibility_m),
                                    ("next", "next 6 hours", w.peak_rain_6h_mm, w.min_visibility_6h_m)):
        if rain is not None and rain >= MODERATE_RAIN_MM:
            kind = "heavy_rain" if rain >= HEAVY_RAIN_MM else "rain"
            out.append({"kind": kind, "when": code,
                        "text": f"{'Heavy rain' if kind == 'heavy_rain' else 'Rain'} {when} ({rain:g} mm/h)"})
        if sight is not None and sight < FOG_M:
            out.append({"kind": "low_visibility", "when": code,
                        "text": f"Low visibility {when} ({sight:g} m)"})
    return out


@lru_cache
def reference(name: str) -> dict:
    return json.loads((ROOT / "data" / "reference" / f"{name}.json").read_text(encoding="utf-8"))


def _series(db: Session, country: str, metric: str) -> list[dict]:
    return [{"year": i.year, "value": i.value, "low": i.low, "high": i.high}
            for i in db.scalars(select(Indicator).where(
                Indicator.country == country, Indicator.metric == metric).order_by(Indicator.year))]


def country_summary(db: Session, code: str) -> dict:
    info = countries()[code]
    news = db.scalars(select(NewsItem).where(NewsItem.country == code)
                      .order_by(NewsItem.seen_at.desc()).limit(12))
    return {
        "code": code, "name": info["name"], "languages": info["languages"], "status": info["status"],
        "death_rate": _series(db, code, "road_deaths_per_100k"),
        "deaths": _series(db, code, "road_deaths"),
        "population": _series(db, code, "population")[-1:],
        "news": [{"title": n.title, "url": n.url, "domain": n.domain, "seen_at": n.seen_at}
                 for n in news],
        "areas": [area_summary(db, a) for a in db.scalars(
            select(Authority).where(Authority.country == code).order_by(Authority.name))],
    }


def area_summary(db: Session, a: Authority) -> dict:
    w = db.get(Weather, a.id)
    features = dict(db.execute(select(RoadFeature.kind, func.count())
                               .where(RoadFeature.authority_id == a.id)
                               .group_by(RoadFeature.kind)).all())
    return {
        "slug": a.slug, "name": a.name, "lat": a.lat, "lon": a.lon, "enrolled": a.enrolled,
        "weather": w and {"observed_at": w.observed_at, "rain_mm": w.rain_mm,
                          "visibility_m": w.visibility_m, "gust_kmh": w.gust_kmh,
                          "is_day": w.is_day, "advisories": advisories(w)},
        "road_features": features,
    }


def published_priorities(db: Session, a: Authority) -> dict:
    """Sites an enrolled council has chosen to publish: names and status, no raw counts."""
    if not (a.enrolled and a.publish_screening):
        return {"published": False, "sites": []}
    result = screening(db, a, 3, INJURY)
    return {"published": True, "status": result["status"],
            "sites": [{"name": s["name"], "lat": s["lat"], "lon": s["lon"], "status": s["status"]}
                      for s in result["sites"] if s["status"] in ("PRIORITY", "WATCH")][:20]}


def snapshot(db: Session) -> dict:
    return {
        "version": __version__, "generated_at": utcnow(),
        "freshness": freshness(db),
        "countries": [country_summary(db, code) for code in countries()],
        "published_hotspots": [reference("kampala_high_risk_2022_2024")],
        "survey_hotspots": reference("uganda_highway_hotspots_2020"),
    }

"""The open-data sources, how often each is refreshed, and how each is stored.

Every ``sync_*`` function fetches one scope, writes it, and returns
``(rows, newest observation)``. It raises on any problem; the runner records the
failure and the previous data stays in place.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import countries, get_settings
from ..database import utcnow
from ..models import Authority, Indicator, NewsItem, RoadFeature, Weather

Result = tuple[int, datetime | None]
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


class SourceError(RuntimeError):
    """The source answered, but not with usable data."""


@dataclass(frozen=True)
class Source:
    name: str
    title: str
    scope: str  # "all" | "authority"
    every: timedelta
    stale_after: timedelta  # since the last successful sync
    licence: str
    link: str
    run: Callable[[Session, httpx.Client, str], Result]
    pause: float = 0.0  # seconds between requests, as the provider asks
    note: str = ""


def _get(client: httpx.Client, url: str, **kwargs):
    response = client.get(url, **kwargs)
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError(f"not JSON: {response.text[:80]!r}") from exc


# ── Weather ─────────────────────────────────────────────────────────────────


def _known(values: list | None) -> list[float]:
    return [v for v in values or [] if v is not None]


def sync_weather(db: Session, client: httpx.Client, _scope: str) -> Result:
    places = list(db.scalars(select(Authority).order_by(Authority.slug)))
    if not places:
        return 0, None
    data = _get(client, "https://api.open-meteo.com/v1/forecast", params={
        "latitude": ",".join(str(p.lat) for p in places),
        "longitude": ",".join(str(p.lon) for p in places),
        "current": "precipitation,visibility,wind_gusts_10m,is_day",
        "hourly": "precipitation,visibility", "forecast_hours": 6, "timezone": "UTC",
    })
    data = data if isinstance(data, list) else [data]
    if len(data) != len(places):
        raise SourceError(f"asked for {len(places)} places, got {len(data)}")
    newest = None
    for place, item in zip(places, data, strict=True):
        now, hourly = item["current"], item.get("hourly", {})
        observed = datetime.fromisoformat(now["time"]).replace(tzinfo=UTC)
        rain, sight = _known(hourly.get("precipitation")), _known(hourly.get("visibility"))
        is_day = now.get("is_day")
        db.merge(Weather(
            authority_id=place.id, observed_at=observed, rain_mm=now.get("precipitation"),
            visibility_m=now.get("visibility"), gust_kmh=now.get("wind_gusts_10m"),
            is_day=None if is_day is None else bool(is_day),
            peak_rain_6h_mm=max(rain, default=None), min_visibility_6h_m=min(sight, default=None)))
        newest = max(newest or observed, observed)
    return len(places), newest


def sync_weather_met(db: Session, client: httpx.Client, _scope: str) -> Result:
    """MET Norway: one request per city. It gives no visibility or gusts outside the Nordic area."""
    newest = None
    places = list(db.scalars(select(Authority).order_by(Authority.slug)))
    for place in places:
        url = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
        spot = {"lat": round(place.lat, 3), "lon": round(place.lon, 3)}
        try:
            data = _get(client, url, params=spot)
        except httpx.TransportError:  # 26 requests in a row: allow each one dropped connection
            data = _get(client, url, params=spot)
        this_hour = utcnow().replace(minute=0, second=0, microsecond=0)
        hours = []
        for step in data["properties"]["timeseries"]:
            at = datetime.fromisoformat(step["time"].replace("Z", "+00:00"))
            ahead = step["data"].get("next_1_hours")
            if ahead and this_hour <= at < this_hour + 6 * HOUR:
                hours.append((at, ahead["details"].get("precipitation_amount"),
                              ahead.get("summary", {}).get("symbol_code", "")))
        if not hours:
            raise SourceError(f"no current hours for {place.slug}")
        at, rain, symbol = hours[0]
        db.merge(Weather(
            authority_id=place.id, observed_at=at, rain_mm=rain, visibility_m=None, gust_kmh=None,
            is_day=True if symbol.endswith("_day") else False if symbol.endswith("_night") else None,
            peak_rain_6h_mm=max(_known([h[1] for h in hours]), default=None), min_visibility_6h_m=None))
        newest = max(newest or at, at)
    return len(places), newest


# ── Yearly indicators ───────────────────────────────────────────────────────


def _put_indicator(db: Session, source: str, country: str, metric: str, year: int,
                   value: float, low: float | None = None, high: float | None = None) -> None:
    row = db.scalar(select(Indicator).where(
        Indicator.source == source, Indicator.country == country,
        Indicator.metric == metric, Indicator.year == year))
    if row is None:
        row = Indicator(source=source, country=country, metric=metric, year=year)
        db.add(row)
    row.value, row.low, row.high = value, low, high


def sync_who(db: Session, client: httpx.Client, _scope: str) -> Result:
    by_iso3 = {c["iso3"]: code for code, c in countries().items()}
    wanted = " or ".join(f"SpatialDim eq '{iso}'" for iso in by_iso3)
    rows, last_year = 0, 0
    for code, metric in (("RS_196", "road_deaths"), ("RS_198", "road_deaths_per_100k")):
        data = _get(client, f"https://ghoapi.azureedge.net/api/{code}",
                    params={"$filter": wanted})
        for item in data["value"]:
            # Some indicators are also split by sex; keep the both-sexes total only.
            if item.get("Dim1") not in (None, "SEX_BTSX", "BTSX") or item["NumericValue"] is None:
                continue
            _put_indicator(db, "who", by_iso3[item["SpatialDim"]], metric, int(item["TimeDim"]),
                           item["NumericValue"], item.get("Low"), item.get("High"))
            rows += 1
            last_year = max(last_year, int(item["TimeDim"]))
    if not rows:
        raise SourceError("no usable rows")
    return rows, datetime(last_year, 12, 31, tzinfo=UTC)


def sync_world_bank(db: Session, client: httpx.Client, _scope: str) -> Result:
    by_iso3 = {c["iso3"]: code for code, c in countries().items()}
    data = _get(client, f"https://api.worldbank.org/v2/country/{';'.join(by_iso3)}"
                        "/indicator/SP.POP.TOTL",
                params={"format": "json", "mrnev": 1, "per_page": 100})
    items = [i for i in (data[1] if len(data) > 1 and data[1] else []) if i["value"] is not None]
    if not items:
        raise SourceError("no usable rows")
    for item in items:
        _put_indicator(db, "world_bank", by_iso3[item["countryiso3code"]], "population",
                       int(item["date"]), item["value"])
    return len(items), datetime(max(int(i["date"]) for i in items), 12, 31, tzinfo=UTC)


# ── OpenStreetMap ───────────────────────────────────────────────────────────

OSM_RADIUS_M = 8_000
OVERPASS = ("https://overpass-api.de/api/interpreter",
            "https://overpass.private.coffee/api/interpreter")


def _overpass(client: httpx.Client, query: str) -> dict:
    """Ask the main server, then the mirror. "Too many requests" is respected, not dodged."""
    problem: Exception | None = None
    for url in OVERPASS:
        try:
            response = client.post(url, data={"data": query}, timeout=70)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise
            problem = exc
        except (httpx.TransportError, ValueError) as exc:
            problem = exc
        else:
            if data.get("remark"):  # timeouts arrive here, with HTTP 200 and partial data
                raise SourceError(data["remark"][:150])
            return data
    raise problem


def _osm_kind(tags: dict) -> str | None:
    if tags.get("highway") in ("traffic_signals", "crossing", "mini_roundabout"):
        return tags["highway"]
    if "traffic_calming" in tags:
        return "traffic_calming"
    return "school" if tags.get("amenity") == "school" else None


def sync_roads(db: Session, client: httpx.Client, slug: str) -> Result:
    place = db.scalars(select(Authority).where(Authority.slug == slug)).one()
    around = f"(around:{OSM_RADIUS_M},{place.lat},{place.lon})"
    query = (f'[out:json][timeout:60];('
             f'node["highway"~"^(traffic_signals|crossing|mini_roundabout)$"]{around};'
             f'node["traffic_calming"]{around};nwr["amenity"="school"]{around};);out center 20000;')
    data = _overpass(client, query)
    found: dict[str, RoadFeature] = {}
    for item in data["elements"]:
        tags = item.get("tags", {})
        spot, kind = item.get("center", item), _osm_kind(tags)
        if kind and "lat" in spot:
            osm_id = f"{item['type'][0]}{item['id']}"
            found[osm_id] = RoadFeature(authority_id=place.id, osm_id=osm_id, kind=kind,
                                        name=tags.get("name", "")[:160],
                                        lat=spot["lat"], lon=spot["lon"])
    before = db.scalar(select(func.count()).select_from(RoadFeature)
                       .where(RoadFeature.authority_id == place.id))
    if len(found) < before / 2:
        raise SourceError(f"only {len(found)} features, had {before}; keeping the old set")
    db.execute(delete(RoadFeature).where(RoadFeature.authority_id == place.id))
    db.add_all(found.values())
    stamp = data["osm3s"]["timestamp_osm_base"]
    return len(found), datetime.fromisoformat(stamp.replace("Z", "+00:00"))


# ── News ────────────────────────────────────────────────────────────────────

# Wide on purpose: Tanzania, Rwanda, Ethiopia and DR Congo have only a few road
# stories a month in this index, and narrower words found none of them.
NEWS_WORDS = ('("road crash" OR "road accident" OR "road accidents" OR "traffic accident" OR "bus accident" '
              'OR "car accident" OR "traffic police" OR "road safety" OR "accident de la route")')
NEWS_KEEP = timedelta(days=30)


def sync_news(db: Session, client: httpx.Client, _scope: str) -> Result:
    """One request for all countries: the provider asks callers to go gently."""
    places = " OR ".join(f"sourcecountry:{c['gdelt']}" for c in countries().values())
    by_name = {c["name"].lower(): code for code, c in countries().items()}
    by_name["democratic republic of the congo"] = by_name["congo"] = "CD"
    data = _get(client, "https://api.gdeltproject.org/api/v2/doc/doc", params={
        "query": f"{NEWS_WORDS} ({places})", "mode": "artlist", "format": "json",
        "maxrecords": 250, "timespan": "7d", "sort": "datedesc"})
    if not data.get("articles"):  # a week without one story in six countries is an outage
        raise SourceError("empty answer")
    known = {tuple(r) for r in db.execute(select(NewsItem.country, NewsItem.url))}
    rows, newest = 0, None
    for item in data["articles"]:
        url, country = item.get("url", ""), by_name.get(item.get("sourcecountry", "").lower())
        if country is None or urlsplit(url).scheme not in ("http", "https") or len(url) > 600:
            continue
        seen = datetime.strptime(item["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        newest = max(newest or seen, seen)
        if (country, url) not in known:
            known.add((country, url))
            db.add(NewsItem(country=country, url=url, title=" ".join(item["title"].split())[:300],
                            domain=item.get("domain", "")[:120],
                            language=item.get("language", "")[:40], seen_at=seen))
            rows += 1
    db.execute(delete(NewsItem).where(NewsItem.seen_at < utcnow() - NEWS_KEEP))
    return rows, newest


WEATHER = {
    "open-meteo": Source(
        "weather", "Open-Meteo road weather", "all", timedelta(minutes=15), 3 * HOUR,
        "CC BY 4.0", "https://open-meteo.com/", sync_weather,
        note="The free service is for non-commercial use. A paid plan is needed "
             "before the first paying council."),
    "met-norway": Source(
        "weather", "MET Norway road weather", "all", HOUR, 3 * HOUR,
        "CC BY 4.0, data from MET Norway", "https://api.met.no/", sync_weather_met,
        note="Forecast for the current hour. No visibility for this region."),
}

SOURCES: dict[str, Source] = {s.name: s for s in (
    WEATHER[get_settings().weather_source],
    Source("who", "WHO road traffic deaths", "all", DAY, 14 * DAY,
           "CC BY-NC-SA 3.0 IGO (confirm before commercial use)",
           "https://www.who.int/data/gho", sync_who,
           note="Modelled estimates with a range, usually higher than police counts."),
    Source("world_bank", "World Bank population", "all", DAY, 14 * DAY,
           "CC BY 4.0", "https://data.worldbank.org/", sync_world_bank),
    Source("news", "GDELT news index", "all", HOUR, 12 * HOUR,
           "Free with attribution", "https://www.gdeltproject.org/", sync_news,
           note="Media mentions, not a crash count. Headlines link to the publisher."),
    # Last: it is the only slow one, and must not hold up the others.
    Source("roads", "OpenStreetMap road features", "authority", DAY, 7 * DAY,
           "ODbL 1.0, © OpenStreetMap contributors", "https://www.openstreetmap.org/copyright",
           sync_roads, pause=10,
           note="Volunteer mapping: a missing crossing may exist but not be mapped."),
)}



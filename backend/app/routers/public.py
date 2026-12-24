"""Open endpoints: no key, limited per address, nothing personal."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response
from sqlalchemy import select, text

from analysis.stats import haversine_m

from .. import __version__
from ..config import countries, get_settings
from ..models import Authority, Hazard, RoadFeature
from ..schemas import HazardIn
from ..security import Db, limit
from ..services import public_data
from ..sync.runner import freshness

router = APIRouter(tags=["public"])
Slug = Annotated[str, Path(max_length=60)]
HAZARD_KM = 40


def find_area(db: Db, slug: str) -> Authority:
    area = db.scalar(select(Authority).where(Authority.slug == slug))
    if area is None:
        raise HTTPException(404, "Unknown area.")
    return area


def new_reference() -> str:
    # No vowels or look-alike characters: easy to read out over the phone.
    return "TS-" + "".join(secrets.choice("BCDFGHJKMNPQRTVWXY346789") for _ in range(8))


@router.get("/health")
def health(db: Db) -> dict:
    db.execute(text("select 1"))
    return {"status": "ok", "version": __version__, "ussd": bool(get_settings().ussd_token)}


@router.get("/public/freshness")
def get_freshness(db: Db, request: Request, response: Response) -> list[dict]:
    limit(request, "public", 120, 60)
    response.headers["Cache-Control"] = "public, max-age=30"
    return freshness(db)


@router.get("/public/snapshot")
def get_snapshot(db: Db, request: Request, response: Response) -> dict:
    limit(request, "public", 120, 60)
    response.headers["Cache-Control"] = "public, max-age=60"
    return public_data.snapshot(db)


@router.get("/public/countries/{code}")
def get_country(code: Annotated[str, Path(pattern="^[A-Z]{2}$")], db: Db, request: Request) -> dict:
    limit(request, "public", 120, 60)
    if code not in countries():
        raise HTTPException(404, "Unknown country.")
    return public_data.country_summary(db, code)


@router.get("/public/areas/{slug}/priorities")
def get_priorities(slug: Slug, db: Db, request: Request) -> dict:
    limit(request, "public", 120, 60)
    return public_data.published_priorities(db, find_area(db, slug))


@router.get("/public/areas/{slug}/roads.geojson")
def get_roads(slug: Slug, db: Db, request: Request) -> dict:
    limit(request, "public", 120, 60)
    area = find_area(db, slug)
    return {"type": "FeatureCollection", "attribution": "© OpenStreetMap contributors, ODbL 1.0",
            "features": [{"type": "Feature",
                          "geometry": {"type": "Point", "coordinates": [f.lon, f.lat]},
                          "properties": {"kind": f.kind, "name": f.name, "osm": f.osm_id}}
                         for f in db.scalars(select(RoadFeature).where(
                             RoadFeature.authority_id == area.id))]}


@router.post("/public/areas/{slug}/hazards", status_code=201)
def report_hazard(slug: Slug, body: HazardIn, db: Db, request: Request) -> dict:
    limit(request, "hazard", 5, 3600)
    area = find_area(db, slug)
    if not area.enrolled:
        raise HTTPException(409, f"{area.name} does not receive reports here yet.")
    if haversine_m(area.lat, area.lon, body.lat, body.lon) > HAZARD_KM * 1000:
        raise HTTPException(422, f"That place is too far from {area.name}.")
    row = Hazard(reference=new_reference(), authority_id=area.id, category=body.category,
                 channel="web", lat=round(body.lat, 5), lon=round(body.lon, 5))
    db.add(row)
    db.commit()
    return {"reference": row.reference, "status": row.status}


@router.get("/public/hazards/{reference}")
def hazard_status(reference: Annotated[str, Path(pattern="^TS-[A-Z0-9]{8}$")], db: Db,
                  request: Request) -> dict:
    limit(request, "hazard-status", 30, 3600)
    row = db.scalar(select(Hazard).where(Hazard.reference == reference))
    if row is None:
        raise HTTPException(404, "No report with that reference.")
    return {"reference": row.reference, "category": row.category, "status": row.status,
            "reported": row.created_at, "acknowledged": row.acknowledged_at, "closed": row.closed_at}

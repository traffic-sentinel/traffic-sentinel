"""Council endpoints. Every route is scoped to one authority by its API key."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from analysis.evaluation import benefit_cost_ratio

from .. import audit
from ..config import get_settings
from ..database import utcnow
from ..models import ApiKey, AuditEvent, Crash, Hazard, Intervention, Site, TrafficCount
from ..schemas import (
    CountIn,
    CrashIn,
    EconomicsIn,
    HazardUpdate,
    InterventionIn,
    KeyIn,
    PortalUpdate,
    SiteIn,
)
from ..security import Admin, Editor, Viewer, issue_key
from ..services import crashes as crash_service
from ..services import insight
from ..services.report import render_report

router = APIRouter(prefix="/authorities/{slug}", tags=["council"])
Years = Annotated[int, Query(ge=1, le=10)]
Limit = Annotated[int, Query(ge=1, le=500)]
SCOPES = {"fatal": ("fatal",), "fatal_serious": ("fatal", "serious"), "injury": insight.INJURY,
          "all": (*insight.INJURY, "damage_only")}


def own_site(a: Viewer, site_id: str) -> Site:
    site = a.db.get(Site, site_id)
    if site is None or site.authority_id != a.authority.id:
        raise HTTPException(404, "No such site.")
    return site


def row_dict(row, *fields: str) -> dict:
    return {f: getattr(row, f) for f in fields}


@router.get("")
def overview(a: Viewer) -> dict:
    def total(model, *where) -> int:
        return a.db.scalar(select(func.count()).select_from(model)
                           .where(model.authority_id == a.authority.id, *where))
    return {**row_dict(a.authority, "slug", "name", "country", "timezone", "lat", "lon", "enrolled",
                       "publish_screening"), "role": a.key.role,
            "crashes": total(Crash), "sites": total(Site),
            "open_hazards": total(Hazard, Hazard.status.in_(("new", "acknowledged")))}


# ── Crashes ─────────────────────────────────────────────────────────────────

CRASH_FIELDS = ("external_ref", "occurred_at", "severity", "lat", "lon", "deaths",
                "serious_injuries", "slight_injuries", "road_users")


@router.get("/crashes")
def list_crashes(a: Viewer, size: Limit = 100, before: datetime | None = None) -> list[dict]:
    query = select(Crash).where(Crash.authority_id == a.authority.id)
    if before:
        query = query.where(Crash.occurred_at < crash_service.as_utc(before, a.authority))
    return [row_dict(c, *CRASH_FIELDS, "site_id")
            for c in a.db.scalars(query.order_by(Crash.occurred_at.desc()).limit(size))]


@router.post("/crashes", status_code=201)
def add_crash(a: Editor, body: CrashIn) -> dict:
    problem = crash_service.place_problem(a.authority, body, utcnow())
    if problem:
        raise HTTPException(422, problem)
    result = crash_service.store(a.db, a.authority, [body])
    audit.record(a.db, a.authority.id, a.actor, "crash.saved", ref=body.external_ref, **result)
    a.db.commit()
    return result


@router.post("/crashes/import")
def import_crashes(a: Editor, file: Annotated[UploadFile, File()], dry_run: bool = True,
                   skip_bad_rows: bool = False) -> dict:
    cap = get_settings().max_upload_bytes
    raw = file.file.read(cap + 1)
    if len(raw) > cap:
        raise HTTPException(413, f"The file is larger than {cap // 1_000_000} MB.")
    try:
        result = crash_service.import_csv(a.db, a.authority, raw, dry_run, skip_bad_rows)
    except crash_service.ImportRejected as exc:
        a.db.rollback()
        raise HTTPException(422, {"message": str(exc), "errors": exc.errors,
                                  "valid_rows": exc.valid_rows}) from exc
    if not dry_run:
        audit.record(a.db, a.authority.id, a.actor, "crash.import", **result)
        a.db.commit()
    return result


@router.delete("/crashes/{external_ref}", status_code=204)
def delete_crash(a: Admin, external_ref: str) -> None:
    row = a.db.scalar(select(Crash).where(Crash.authority_id == a.authority.id,
                                          Crash.external_ref == external_ref))
    if row is None:
        raise HTTPException(404, "No such crash.")
    a.db.delete(row)
    audit.record(a.db, a.authority.id, a.actor, "crash.deleted", ref=external_ref)
    a.db.commit()


# ── Sites ───────────────────────────────────────────────────────────────────


@router.get("/sites")
def list_sites(a: Viewer) -> list[dict]:
    return [row_dict(s, "id", "name", "reference_group", "lat", "lon") for s in a.db.scalars(
        select(Site).where(Site.authority_id == a.authority.id).order_by(Site.name))]


@router.post("/sites", status_code=201)
def add_sites(a: Editor, body: list[SiteIn]) -> dict:
    if not 1 <= len(body) <= 500:
        raise HTTPException(422, "Send between 1 and 500 sites.")
    rows = [Site(authority_id=a.authority.id, **s.model_dump()) for s in body]
    a.db.add_all(rows)
    try:
        a.db.flush()
    except IntegrityError:
        a.db.rollback()
        raise HTTPException(409, "A site with one of these names already exists.") from None
    crash_service.reassign_sites(a.db, a.authority)
    audit.record(a.db, a.authority.id, a.actor, "sites.added", count=len(rows))
    a.db.commit()
    return {"ids": [r.id for r in rows]}


# ── Analysis ────────────────────────────────────────────────────────────────


@router.get("/screening")
def get_screening(a: Viewer, years: Years = 3,
                  include: Literal["fatal", "fatal_serious", "injury", "all"] = "injury") -> dict:
    return insight.screening(a.db, a.authority, years, SCOPES[include])


@router.get("/clusters")
def get_clusters(a: Viewer, years: Years = 3,
                 radius_m: Annotated[float, Query(ge=20, le=500)] = 75,
                 minimum: Annotated[int, Query(ge=2, le=100)] = 3) -> list[dict]:
    return insight.clusters(a.db, a.authority, years, radius_m, minimum)


@router.get("/patterns")
def get_patterns(a: Viewer, years: Years = 3) -> dict:
    return insight.patterns(a.db, a.authority, years)


@router.get("/interventions")
def list_interventions(a: Viewer) -> list[dict]:
    rows = a.db.execute(select(Intervention, Site.name).join(Site, Site.id == Intervention.site_id)
                        .where(Intervention.authority_id == a.authority.id)
                        .order_by(Intervention.works_finished.desc()))
    return [{**row_dict(i, "id", "kind", "works_started", "works_finished", "cost"), "site": name,
             "evaluation": insight.evaluate_intervention(a.db, a.authority, i)} for i, name in rows]


@router.post("/interventions", status_code=201)
def add_intervention(a: Editor, body: InterventionIn) -> dict:
    own_site(a, body.site_id)
    row = Intervention(authority_id=a.authority.id, **body.model_dump())
    a.db.add(row)
    a.db.flush()
    audit.record(a.db, a.authority.id, a.actor, "intervention.added", id=row.id, kind=row.kind)
    a.db.commit()
    return {"id": row.id}


@router.post("/economics")
def economics(a: Viewer, body: EconomicsIn) -> dict:
    return {"benefit_cost_ratio": round(benefit_cost_ratio(**body.model_dump()), 2),
            "note": "Uses only the costs you entered. Get the cost per crash endorsed first."}


# ── Hazard reports ──────────────────────────────────────────────────────────


@router.get("/hazards")
def list_hazards(a: Viewer, status: Literal["new", "acknowledged", "resolved", "rejected"] | None = None,
                 size: Limit = 100) -> list[dict]:
    query = select(Hazard).where(Hazard.authority_id == a.authority.id)
    if status:
        query = query.where(Hazard.status == status)
    return [row_dict(h, "reference", "category", "channel", "lat", "lon", "place", "status",
                     "created_at", "acknowledged_at", "closed_at")
            for h in a.db.scalars(query.order_by(Hazard.created_at.desc()).limit(size))]


@router.patch("/hazards/{reference}")
def update_hazard(a: Editor, reference: str, body: HazardUpdate) -> dict:
    row = a.db.scalar(select(Hazard).where(Hazard.authority_id == a.authority.id,
                                           Hazard.reference == reference))
    if row is None:
        raise HTTPException(404, "No such report.")
    if row.status in ("resolved", "rejected"):
        raise HTTPException(409, f"This report is already {row.status}.")
    now = utcnow()
    row.status = body.status
    row.acknowledged_at = row.acknowledged_at or now
    if body.status != "acknowledged":
        row.closed_at = now
        row.place = ""  # free text is not needed once the case is closed
    audit.record(a.db, a.authority.id, a.actor, "hazard." + body.status, ref=reference)
    a.db.commit()
    return {"reference": reference, "status": row.status}


# ── Traffic counts ──────────────────────────────────────────────────────────


@router.post("/counts", status_code=201)
def add_count(a: Editor, body: CountIn) -> dict:
    own_site(a, body.site_id)
    started = crash_service.as_utc(body.started_at, a.authority)
    if started > utcnow() + timedelta(minutes=5):
        raise HTTPException(422, "started_at is in the future.")
    row = a.db.scalar(select(TrafficCount).where(
        TrafficCount.site_id == body.site_id, TrafficCount.camera == body.camera,
        TrafficCount.started_at == started))
    if row is None:  # sending the same interval again replaces it
        row = TrafficCount(authority_id=a.authority.id, site_id=body.site_id, camera=body.camera,
                           started_at=started)
        a.db.add(row)
    row.minutes, row.counts, row.method = body.minutes, dict(body.counts), body.method
    a.db.commit()
    return {"id": row.id}


@router.get("/counts")
def list_counts(a: Viewer, site_id: str, size: Limit = 100) -> list[dict]:
    own_site(a, site_id)
    return [row_dict(c, "camera", "started_at", "minutes", "counts", "method")
            for c in a.db.scalars(select(TrafficCount).where(TrafficCount.site_id == site_id)
                                  .order_by(TrafficCount.started_at.desc()).limit(size))]


# ── Reports and exports ─────────────────────────────────────────────────────


@router.get("/report", response_class=HTMLResponse)
def report(a: Viewer, years: Years = 3) -> str:
    return render_report(a.db, a.authority, years)


def _safe_cell(value) -> str:
    """Stop spreadsheets from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "@", "\t", "\r") or (
        text[:1] == "-" and not text[1:].replace(".", "", 1).isdigit()) else text


@router.get("/export/crashes.csv")
def export_csv(a: Admin) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CRASH_FIELDS)
    for c in a.db.scalars(select(Crash).where(Crash.authority_id == a.authority.id)
                          .order_by(Crash.occurred_at)):
        values = row_dict(c, *CRASH_FIELDS)
        values["occurred_at"] = c.occurred_at.astimezone(UTC).isoformat()
        values["road_users"] = "|".join(c.road_users)
        writer.writerow([_safe_cell(v) for v in values.values()])
    audit.record(a.db, a.authority.id, a.actor, "crash.export")
    a.db.commit()
    return Response(buffer.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{a.authority.slug}-crashes.csv"'})


@router.get("/export/screening.geojson")
def export_geojson(a: Viewer, years: Years = 3) -> dict:
    """Opens directly in QGIS and ArcGIS."""
    result = insight.screening(a.db, a.authority, years, insight.INJURY)
    drop = ("lat", "lon")
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]},
         "properties": {k: v for k, v in s.items() if k not in drop}} for s in result["sites"]]}


# ── Administration ──────────────────────────────────────────────────────────


@router.patch("/portal")
def update_portal(a: Admin, body: PortalUpdate) -> dict:
    a.authority.publish_screening = body.publish_screening
    audit.record(a.db, a.authority.id, a.actor, "portal.updated", **body.model_dump())
    a.db.commit()
    return body.model_dump()


@router.get("/keys")
def list_keys(a: Admin) -> list[dict]:
    return [row_dict(k, "id", "label", "role", "created_at", "expires_at", "revoked_at")
            for k in a.db.scalars(select(ApiKey).where(ApiKey.authority_id == a.authority.id,
                                                       ApiKey.user_id.is_(None)))]


@router.post("/keys", status_code=201)
def add_key(a: Admin, body: KeyIn) -> dict:
    expires = crash_service.as_utc(body.expires_at, a.authority) if body.expires_at else None
    row, plain = issue_key(a.db, authority_id=a.authority.id, label=body.label, role=body.role,
                           expires_at=expires)
    audit.record(a.db, a.authority.id, a.actor, "key.issued", id=row.id, role=row.role)
    a.db.commit()
    return {"id": row.id, "key": plain, "note": "Shown once. Store it safely."}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(a: Admin, key_id: str) -> None:
    row = a.db.get(ApiKey, key_id)
    if row is None or row.authority_id != a.authority.id or row.user_id:
        raise HTTPException(404, "No such key.")
    row.revoked_at = row.revoked_at or utcnow()
    audit.record(a.db, a.authority.id, a.actor, "key.revoked", id=row.id)
    a.db.commit()


@router.get("/audit")
def get_audit(a: Admin, size: Limit = 100) -> dict:
    events = a.db.scalars(select(AuditEvent).where(AuditEvent.authority_id == a.authority.id)
                          .order_by(AuditEvent.seq.desc()).limit(size))
    labels = audit.key_labels(a.db, a.authority.id)
    return {"chain": audit.verify(a.db, a.authority.id),
            "events": [{**row_dict(e, "seq", "at", "actor", "action", "detail", "hash"),
                        "who": labels.get(e.actor, "Operator" if e.actor.startswith("platform") else e.actor)}
                       for e in events]}


@router.get("/audit/check")
def check_fingerprint(a: Viewer, number: Annotated[int, Query(ge=1)],
                      fingerprint: Annotated[str, Query(min_length=20, max_length=100)]) -> dict:
    """Compare the fingerprint printed on an old report with today's trail."""
    return {"matches": audit.matches(a.db, a.authority.id, number, fingerprint)}

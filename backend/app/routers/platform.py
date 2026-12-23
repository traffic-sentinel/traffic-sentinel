"""Operator endpoints: add councils and hand over their first admin key."""

from __future__ import annotations

from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .. import audit
from ..models import Authority
from ..schemas import AuthorityIn, AuthorityUpdate, KeyIn
from ..security import Db, Platform, issue_key

router = APIRouter(prefix="/platform", tags=["platform"])


@router.post("/authorities", status_code=201)
def add_authority(body: AuthorityIn, db: Db, _key: Platform) -> dict:
    if body.timezone not in available_timezones():
        raise HTTPException(422, "Unknown timezone.")
    if db.scalar(select(Authority.id).where(Authority.slug == body.slug)):
        raise HTTPException(409, "That slug is taken.")
    row = Authority(**body.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, row.id, "platform", "authority.added", slug=row.slug)
    db.commit()
    return {"slug": row.slug}


def _find(db: Db, slug: str) -> Authority:
    row = db.scalar(select(Authority).where(Authority.slug == slug))
    if row is None:
        raise HTTPException(404, "No such authority.")
    return row


@router.patch("/authorities/{slug}")
def enrol(slug: str, body: AuthorityUpdate, db: Db, _key: Platform) -> dict:
    row = _find(db, slug)
    row.enrolled = body.enrolled
    audit.record(db, row.id, "platform", "authority.enrolled" if body.enrolled else "authority.left")
    db.commit()
    return {"slug": row.slug, "enrolled": row.enrolled}


@router.post("/authorities/{slug}/keys", status_code=201)
def first_key(slug: str, body: KeyIn, db: Db, _key: Platform) -> dict:
    row = _find(db, slug)
    if body.expires_at and body.expires_at.tzinfo is None:
        raise HTTPException(422, "expires_at needs a timezone.")
    key, plain = issue_key(db, authority_id=row.id, label=body.label, role=body.role,
                           expires_at=body.expires_at)
    audit.record(db, row.id, "platform", "key.issued", id=key.id, role=key.role)
    db.commit()
    return {"id": key.id, "key": plain, "note": "Shown once. Store it safely."}

"""Hash-chained audit trail, one chain per authority."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import utcnow
from .models import ApiKey, AuditEvent, Authority, User

GENESIS = "0" * 64
FINGERPRINT = 20  # characters printed on reports: 80 bits, too many to forge


def _digest(seq: int, at: datetime, actor: str, action: str, detail: dict, previous: str) -> str:
    body = json.dumps([seq, at.isoformat(), actor, action, detail, previous],
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(body.encode()).hexdigest()


def record(db: Session, authority_id: str, actor: str, action: str, **detail) -> None:
    """Add an event to the caller's transaction: the change and its record commit together."""
    # Lock the parent row so two writers cannot take the same sequence number.
    db.execute(select(Authority.id).where(Authority.id == authority_id).with_for_update())
    last = db.scalar(select(AuditEvent).where(AuditEvent.authority_id == authority_id)
                     .order_by(AuditEvent.seq.desc()).limit(1))
    seq, previous = (last.seq + 1, last.hash) if last else (1, GENESIS)
    at = utcnow()
    db.add(AuditEvent(authority_id=authority_id, seq=seq, at=at, actor=actor, action=action,
                      detail=detail, previous_hash=previous,
                      hash=_digest(seq, at, actor, action, detail, previous)))
    db.flush()


def verify(db: Session, authority_id: str) -> dict:
    """Recompute the chain. Cutting off the newest rows is only visible against a noted head."""
    previous, expected = GENESIS, 1
    for e in db.scalars(select(AuditEvent).where(AuditEvent.authority_id == authority_id)
                        .order_by(AuditEvent.seq)):
        if (e.seq != expected or e.previous_hash != previous
                or e.hash != _digest(e.seq, e.at, e.actor, e.action, e.detail, previous)):
            return {"intact": False, "broken_at": expected, "head": previous}
        previous, expected = e.hash, expected + 1
    return {"intact": True, "events": expected - 1, "head": previous}


def newest(db: Session, authority_id: str) -> tuple[int, str] | None:
    """The number and fingerprint of the last event, to print outside the system."""
    last = db.scalar(select(AuditEvent).where(AuditEvent.authority_id == authority_id)
                     .order_by(AuditEvent.seq.desc()).limit(1))
    return (last.seq, last.hash[:FINGERPRINT]) if last else None


def matches(db: Session, authority_id: str, seq: int, fingerprint: str) -> bool:
    """Is a fingerprint noted earlier still part of today's intact trail?"""
    event = db.scalar(select(AuditEvent).where(AuditEvent.authority_id == authority_id,
                                               AuditEvent.seq == seq))
    noted = "".join(fingerprint.split()).lower()
    return (event is not None and len(noted) >= FINGERPRINT and event.hash.startswith(noted)
            and verify(db, authority_id)["intact"])


def key_labels(db: Session, authority_id: str) -> dict[str, str]:
    """Actor as stored in the trail -> the person's username, or the label of a machine's key."""
    keys = db.scalars(select(ApiKey).where(ApiKey.authority_id == authority_id, ApiKey.user_id.is_(None)))
    people = db.scalars(select(User).where(User.authority_id == authority_id))
    return {f"{k.role}:{k.id[:8]}": k.label for k in keys} | {u.actor: u.username for u in people}

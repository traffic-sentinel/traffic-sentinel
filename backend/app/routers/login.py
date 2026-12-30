"""Personal logins: a one-time code from the admin, then a password only that person knows.

A login gives a key that lasts one working day, so every other route works the
same for a person as for a machine.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..database import utcnow
from ..models import ApiKey, Authority, User
from ..passwords import hash_password, password_matches
from ..schemas import ActivateIn, LoginIn, UserIn, UserUpdate
from ..security import Admin, Db, Viewer, hash_key, issue_key, limit, limiter, new_code

router = APIRouter(prefix="/authorities/{slug}", tags=["login"])
SESSION = timedelta(hours=12)
CODE_LIFE = timedelta(days=7)
WRONG = "The council, username or password is wrong."


def _find(db: Session, slug: str, username: str) -> User | None:
    return db.scalar(select(User).join(Authority, Authority.id == User.authority_id)
                     .where(Authority.slug == slug, User.username == username, User.disabled_at.is_(None))
                     .with_for_update(of=User))


def _slow_guessing(request: Request, slug: str, username: str) -> None:
    """Per address, and per account from anywhere."""
    limit(request, "login", 30, 300)
    if not limiter.allow("login-account", f"{slug}/{username}", 10, 900):
        raise HTTPException(429, "Too many tries. Wait 15 minutes.", {"Retry-After": "900"})


def _end_sessions(db: Session, user: User) -> None:
    db.execute(update(ApiKey).where(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
               .values(revoked_at=utcnow()))


def _session(db: Session, user: User) -> dict:
    # The trail names the person, not the session, so old sessions can go.
    db.execute(delete(ApiKey).where(ApiKey.user_id == user.id, ApiKey.expires_at < utcnow()))
    row, plain = issue_key(db, authority_id=user.authority_id, label=user.username, role=user.role,
                           expires_at=utcnow() + SESSION, user_id=user.id)
    return {"key": plain, "expires_at": row.expires_at, "role": user.role}


@router.post("/login")
def login(slug: str, body: LoginIn, db: Db, request: Request) -> dict:
    _slow_guessing(request, slug, body.username)
    user = _find(db, slug, body.username)
    if not password_matches(body.password, user.password_hash if user else None):
        raise HTTPException(401, WRONG)
    limiter.forget("login-account", f"{slug}/{body.username}")
    audit.record(db, user.authority_id, user.actor, "login")
    out = _session(db, user)
    db.commit()
    return out


@router.post("/login/activate")
def activate(slug: str, body: ActivateIn, db: Db, request: Request) -> dict:
    """Use the one-time code to choose a password. The code then stops working."""
    _slow_guessing(request, slug, body.username)
    if body.username in body.password.lower():
        raise HTTPException(422, "The password must not contain the username.")
    user = _find(db, slug, body.username)
    if (user is None or user.code_hash is None or user.code_hash != hash_key(body.code)
            or user.code_expires_at <= utcnow()):
        raise HTTPException(401, "The code is wrong, used or out of date. Ask your admin for a new one.")
    user.password_hash, user.code_hash, user.code_expires_at = hash_password(body.password), None, None
    audit.record(db, user.authority_id, user.actor, "login.password_set")
    out = _session(db, user)
    db.commit()
    return out


@router.delete("/session", status_code=204)
def sign_out(a: Viewer) -> None:
    """End this login. A machine's key is not a login and stays valid."""
    if a.key.user_id:
        a.key.revoked_at = utcnow()
        a.db.commit()


# ── For the council's admin ─────────────────────────────────────────────────


def _new_code(user: User) -> str:
    plain = new_code()
    user.code_hash, user.code_expires_at = hash_key(plain), utcnow() + CODE_LIFE
    return plain


def _own_user(a: Admin, user_id: str) -> User:
    user = a.db.get(User, user_id)
    if user is None or user.authority_id != a.authority.id:
        raise HTTPException(404, "No such person.")
    return user


@router.get("/users")
def list_users(a: Admin) -> list[dict]:
    return [{"id": u.id, "username": u.username, "role": u.role,
             "state": "stopped" if u.disabled_at else "active" if u.password_hash else "waiting"}
            for u in a.db.scalars(select(User).where(User.authority_id == a.authority.id).order_by(User.username))]


@router.post("/users", status_code=201)
def add_user(a: Admin, body: UserIn) -> dict:
    user = User(authority_id=a.authority.id, username=body.username, role=body.role)
    code = _new_code(user)
    a.db.add(user)
    try:
        a.db.flush()
    except IntegrityError:
        a.db.rollback()
        raise HTTPException(409, "That username is taken.") from None
    audit.record(a.db, a.authority.id, a.actor, "user.added", id=user.id, role=user.role)
    a.db.commit()
    return {"id": user.id, "username": user.username, "code": code, "note": "Shown once. Works for 7 days."}


@router.post("/users/{user_id}/reset")
def reset_user(a: Admin, user_id: str) -> dict:
    """A new code for someone who forgot their password. The old one stops at once."""
    user = _own_user(a, user_id)
    if user.disabled_at:
        raise HTTPException(409, "Give this person access again first.")
    user.password_hash, code = None, _new_code(user)
    _end_sessions(a.db, user)
    audit.record(a.db, a.authority.id, a.actor, "user.reset", id=user.id)
    a.db.commit()
    return {"username": user.username, "code": code, "note": "Shown once. Works for 7 days."}


@router.patch("/users/{user_id}")
def update_user(a: Admin, user_id: str, body: UserUpdate) -> dict:
    user = _own_user(a, user_id)
    if a.key.user_id == user.id:
        raise HTTPException(409, "You cannot change your own access. Ask another admin.")
    if body.role is not None:
        user.role = body.role
    if body.active is not None:
        user.disabled_at = None if body.active else user.disabled_at or utcnow()
        if not body.active:
            # A stopped person comes back with a new code, never the old password.
            user.password_hash = user.code_hash = user.code_expires_at = None
    # The role is fixed when a login starts, so any change ends the open ones.
    _end_sessions(a.db, user)
    audit.record(a.db, a.authority.id, a.actor, "user.updated", id=user.id, **body.model_dump(exclude_none=True))
    a.db.commit()
    return {"id": user.id, "role": user.role, "active": user.disabled_at is None}

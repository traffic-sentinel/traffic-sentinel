"""API keys, roles, tenant isolation, rate limits and response headers."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Path, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db, utcnow
from .models import ApiKey, Authority

RANK = {"viewer": 1, "editor": 2, "admin": 3, "platform": 4}
bearer = HTTPBearer(auto_error=False, description="API key issued by your council's admin")
Db = Annotated[Session, Depends(get_db)]


def hash_key(key: str) -> str:
    # Keys carry 256 random bits, so a fast hash is enough: there is nothing to guess.
    return hashlib.sha256(key.encode()).hexdigest()


def new_code() -> str:
    """A one-time code: 100 random bits, in groups that can be read over the phone."""
    raw = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(20))
    return "-".join(raw[i:i + 5] for i in range(0, 20, 5))


def issue_key(db: Session, *, authority_id: str | None, label: str, role: str,
              expires_at: datetime | None = None, user_id: str | None = None) -> tuple[ApiKey, str]:
    """Create a key. The plain value is returned once and never stored."""
    if role not in RANK or (role == "platform") != (authority_id is None):
        raise ValueError("platform keys have no authority; every other key needs one")
    plain = "ts_" + secrets.token_urlsafe(32)
    row = ApiKey(authority_id=authority_id, label=label, role=role,
                 key_hash=hash_key(plain), expires_at=expires_at, user_id=user_id)
    db.add(row)
    db.flush()
    return row, plain


def current_key(db: Db, request: Request,
                credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                ) -> ApiKey:
    row = None
    if credentials:
        row = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(credentials.credentials)))
    if row is None or row.revoked_at or (row.expires_at and row.expires_at <= utcnow()):
        limit(request, "bad-key", 20, 300)
        raise HTTPException(401, "A valid API key is required.", {"WWW-Authenticate": "Bearer"})
    return row


Key = Annotated[ApiKey, Depends(current_key)]


@dataclass(frozen=True)
class Access:
    authority: Authority
    key: ApiKey
    db: Session

    @property
    def actor(self) -> str:
        return f"user:{self.key.user_id[:12]}" if self.key.user_id else f"{self.key.role}:{self.key.id[:8]}"


def access(minimum: str):
    """Dependency: the caller holds a key for THIS authority with at least this role."""

    def check(slug: Annotated[str, Path(max_length=60)], key: Key, db: Db) -> Access:
        authority = db.scalar(select(Authority).where(Authority.slug == slug))
        # Same answer for "does not exist" and "not yours", so keys cannot probe for tenants.
        if authority is None or (key.role != "platform" and key.authority_id != authority.id):
            raise HTTPException(404, "No such authority for this key.")
        if RANK[key.role] < RANK[minimum]:
            raise HTTPException(403, f"This needs the '{minimum}' role.")
        return Access(authority, key, db)

    return check


Viewer = Annotated[Access, Depends(access("viewer"))]
Editor = Annotated[Access, Depends(access("editor"))]
Admin = Annotated[Access, Depends(access("admin"))]


def platform_key(key: Key) -> ApiKey:
    if key.role != "platform":
        raise HTTPException(403, "This needs the platform key.")
    return key


Platform = Annotated[ApiKey, Depends(platform_key)]


# ── Rate limiting ───────────────────────────────────────────────────────────


def client_ip(request: Request) -> str:
    """The caller's address, trusting only as many proxy hops as configured."""
    hops = get_settings().trusted_proxies
    if hops:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Sliding window in memory. Correct for one process; see SECURITY.md for more."""

    def __init__(self, max_buckets: int = 20_000):
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._max = max_buckets

    def allow(self, bucket: str, who: str, limit: int, window: float) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= self._max:
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - 3600}
                if len(self._hits) >= self._max:
                    self._hits.clear()
            hits = self._hits.setdefault((bucket, who), deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def forget(self, bucket: str, who: str) -> None:
        with self._lock:
            self._hits.pop((bucket, who), None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def limit(request: Request, bucket: str, count: int, window: float) -> None:
    if not limiter.allow(bucket, client_ip(request), count, window):
        raise HTTPException(429, "Too many requests. Try again later.",
                            {"Retry-After": str(int(window))})


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
}

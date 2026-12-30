"""Database tables.

Rule: no names, phone numbers, number plates or ID numbers anywhere. A crash is
described by place, time, severity and road-user type only.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base, UTCDateTime, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


class Authority(Base):
    """A council, city or road agency. Each one sees only its own records."""

    __tablename__ = "authorities"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(2), index=True)
    lat: Mapped[float]
    lon: Mapped[float]
    timezone: Mapped[str] = mapped_column(String(50))
    # False: a city we show open data for. True: a council that has signed up.
    enrolled: Mapped[bool] = mapped_column(default=False)
    # An enrolled council decides whether the public sees its screening results.
    publish_screening: Mapped[bool] = mapped_column(default=False)


class User(Base):
    """A person's login. The username is a staff number or initials, never a name."""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("authority_id", "username"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"))
    username: Mapped[str] = mapped_column(String(30))
    role: Mapped[str] = mapped_column(String(10))  # viewer | editor | admin
    password_hash: Mapped[str | None] = mapped_column(String(100))  # None until they choose one
    code_hash: Mapped[str | None] = mapped_column(String(64))
    code_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    @property
    def actor(self) -> str:
        return f"user:{self.id[:12]}"


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str | None] = mapped_column(ForeignKey("authorities.id"), index=True)
    # Set when the key is a person's login; empty for a machine or the operator.
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(10))  # viewer | editor | admin | platform
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("authority_id", "name"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    # Sites are only ever compared with others in the same reference group.
    reference_group: Mapped[str] = mapped_column(String(40))
    lat: Mapped[float]
    lon: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Crash(Base):
    __tablename__ = "crashes"
    __table_args__ = (
        UniqueConstraint("authority_id", "external_ref"),
        Index("ix_crashes_authority_time", "authority_id", "occurred_at"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"))
    site_id: Mapped[str | None] = mapped_column(ForeignKey("sites.id"), index=True)
    external_ref: Mapped[str] = mapped_column(String(80))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    severity: Mapped[str] = mapped_column(String(12))
    lat: Mapped[float]
    lon: Mapped[float]
    deaths: Mapped[int] = mapped_column(Integer, default=0)
    serious_injuries: Mapped[int] = mapped_column(Integer, default=0)
    slight_injuries: Mapped[int] = mapped_column(Integer, default=0)
    road_users: Mapped[list] = mapped_column(JSON, default=list)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Hazard(Base):
    """A problem reported by the public. No contact details are asked for or kept."""

    __tablename__ = "hazards"
    __table_args__ = (Index("ix_hazards_authority_time", "authority_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(12), unique=True)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"))
    category: Mapped[str] = mapped_column(String(30))
    channel: Mapped[str] = mapped_column(String(8))  # web | ussd
    lat: Mapped[float | None]
    lon: Mapped[float | None]
    place: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(12), default="new")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Intervention(Base):
    __tablename__ = "interventions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    kind: Mapped[str] = mapped_column(String(80))
    works_started: Mapped[date]
    works_finished: Mapped[date]
    cost: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TrafficCount(Base):
    """Vehicles crossing a line in one interval. Counts only, never images."""

    __tablename__ = "traffic_counts"
    __table_args__ = (UniqueConstraint("site_id", "camera", "started_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    camera: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    minutes: Mapped[float]
    counts: Mapped[dict] = mapped_column(JSON)
    method: Mapped[str] = mapped_column(String(80))


class AuditEvent(Base):
    """Append-only, hash-chained per authority: an edited or deleted row is detectable."""

    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("authority_id", "seq"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"))
    seq: Mapped[int]
    at: Mapped[datetime] = mapped_column(UTCDateTime)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON)
    previous_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


# ── Open data, refreshed by backend/app/sync ────────────────────────────────


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (Index("ix_sync_runs_source_time", "source", "scope", "finished_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(30))
    scope: Mapped[str] = mapped_column(String(60))  # "all", a country code or an authority slug
    finished_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ok: Mapped[bool]
    rows: Mapped[int] = mapped_column(Integer, default=0)
    newest: Mapped[datetime | None] = mapped_column(UTCDateTime)  # newest observation held
    error: Mapped[str] = mapped_column(String(200), default="")


class Weather(Base):
    """Latest road-weather reading per city (one row, replaced on every sync)."""

    __tablename__ = "weather"
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    rain_mm: Mapped[float | None]
    visibility_m: Mapped[float | None]
    gust_kmh: Mapped[float | None]
    is_day: Mapped[bool | None]
    peak_rain_6h_mm: Mapped[float | None]
    min_visibility_6h_m: Mapped[float | None]


class Indicator(Base):
    __tablename__ = "indicators"
    __table_args__ = (UniqueConstraint("source", "country", "metric", "year"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(30))
    country: Mapped[str] = mapped_column(String(2), index=True)
    metric: Mapped[str] = mapped_column(String(40))
    year: Mapped[int]
    value: Mapped[float]
    low: Mapped[float | None]
    high: Mapped[float | None]


class RoadFeature(Base):
    __tablename__ = "road_features"
    __table_args__ = (UniqueConstraint("authority_id", "osm_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    authority_id: Mapped[str] = mapped_column(ForeignKey("authorities.id"), index=True)
    osm_id: Mapped[str] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(160), default="")
    lat: Mapped[float]
    lon: Mapped[float]


class NewsItem(Base):
    """Headline and link only; the article stays with its publisher."""

    __tablename__ = "news_items"
    __table_args__ = (UniqueConstraint("country", "url"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    country: Mapped[str] = mapped_column(String(2), index=True)
    url: Mapped[str] = mapped_column(String(600))
    title: Mapped[str] = mapped_column(String(300))
    domain: Mapped[str] = mapped_column(String(120))
    language: Mapped[str] = mapped_column(String(40), default="")
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime)

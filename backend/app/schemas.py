"""Request bodies. Unknown fields are rejected, so personal data cannot slip in."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lon = Annotated[float, Field(ge=-180, le=180)]
Count = Annotated[int, Field(ge=0, le=500)]
Severity = Literal["fatal", "serious", "slight", "damage_only"]
SEVERITIES: tuple[str, ...] = ("fatal", "serious", "slight", "damage_only")
ROAD_USERS = ("pedestrian", "motorcycle", "bicycle", "car", "minibus", "bus", "truck", "other")
HazardCategory = Literal["pothole", "signal_fault", "no_crossing", "poor_lighting",
                         "blocked_drain", "missing_sign", "dangerous_driving_spot", "other"]
HAZARDS: tuple[str, ...] = HazardCategory.__args__


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SiteIn(Body):
    name: Text
    reference_group: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{2,40}$")] = Field(
        description="Similar sites share a group, e.g. signal, roundabout, priority_junction")
    lat: Lat
    lon: Lon


class CrashIn(Body):
    external_ref: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    occurred_at: datetime
    severity: Severity
    lat: Lat
    lon: Lon
    deaths: Count = 0
    serious_injuries: Count = 0
    slight_injuries: Count = 0
    road_users: list[Literal["pedestrian", "motorcycle", "bicycle", "car", "minibus", "bus",
                             "truck", "other"]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _consistent(self):
        worst = ("fatal" if self.deaths else "serious" if self.serious_injuries
                 else "slight" if self.slight_injuries else "damage_only")
        if SEVERITIES.index(worst) < SEVERITIES.index(self.severity) or (
                self.severity == "fatal" and not self.deaths):
            raise ValueError(f"severity is '{self.severity}' but the casualty numbers say '{worst}'")
        return self


class HazardIn(Body):
    category: HazardCategory
    lat: Lat
    lon: Lon


class HazardUpdate(Body):
    status: Literal["acknowledged", "resolved", "rejected"]


class InterventionIn(Body):
    site_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
    kind: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    works_started: date
    works_finished: date
    cost: Annotated[float, Field(gt=0, le=1e15)] | None = None

    @model_validator(mode="after")
    def _order(self):
        if self.works_finished < self.works_started:
            raise ValueError("works_finished is before works_started")
        return self


class CountIn(Body):
    site_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
    camera: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
    started_at: datetime
    minutes: Annotated[float, Field(gt=0, le=1440)]
    counts: dict[Literal["pedestrian", "motorcycle", "bicycle", "car", "minibus", "bus", "truck",
                         "other"], Annotated[int, Field(ge=0, le=1_000_000)]]
    method: Text


class EconomicsIn(Body):
    crashes_per_year: Annotated[float, Field(ge=0, le=10_000)]
    crash_factor: Annotated[float, Field(ge=0, le=5)]
    cost_per_crash: Annotated[float, Field(gt=0, le=1e15)]
    build_cost: Annotated[float, Field(gt=0, le=1e15)]
    yearly_upkeep: Annotated[float, Field(ge=0, le=1e15)] = 0
    years: Annotated[int, Field(ge=1, le=50)]
    discount_rate: Annotated[float, Field(ge=0, le=1)]


class AuthorityIn(Body):
    slug: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,58}$")]
    name: Text
    country: Literal["UG", "KE", "TZ", "RW", "ET", "CD"]
    lat: Lat
    lon: Lon
    timezone: str


class AuthorityUpdate(Body):
    enrolled: bool


class PortalUpdate(Body):
    publish_screening: bool


class KeyIn(Body):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    role: Literal["viewer", "editor", "admin"]
    expires_at: datetime | None = None


# ── Personal logins ─────────────────────────────────────────────────────────

# No "@" or spaces: an email address or a full name is personal data.
Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9._-]{2,30}$")]
Role = Literal["viewer", "editor", "admin"]


class LoginIn(Body):
    username: Username
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ActivateIn(Body):
    username: Username
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=40)]
    # Length matters more than symbols, so that is all we ask for.
    password: Annotated[str, StringConstraints(min_length=12, max_length=200)]


class UserIn(Body):
    username: Username
    role: Role


class UserUpdate(Body):
    role: Role | None = None
    active: bool | None = None

"""Hazard reports from any phone, no internet needed (Africa's Talking format).

The provider posts the whole key history on every step, so nothing is stored
between steps. The caller's number is never read, stored or logged.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Path
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from ..config import get_settings
from ..models import Authority, Hazard
from ..schemas import HAZARDS
from ..security import Db, limiter
from .public import new_reference

router = APIRouter(tags=["ussd"])
LABELS = {"pothole": "Pothole", "signal_fault": "Traffic light fault", "no_crossing": "No safe crossing",
          "poor_lighting": "Poor lighting", "blocked_drain": "Blocked drain",
          "missing_sign": "Missing sign", "dangerous_driving_spot": "Dangerous driving spot",
          "other": "Other"}


def _menu(title: str, options: list[str]) -> str:
    return "CON " + title + "\n" + "\n".join(f"{i}. {o}" for i, o in enumerate(options, 1))


def _pick(value: str, size: int) -> int | None:
    return int(value) - 1 if value.isascii() and value.isdigit() and 1 <= int(value) <= size else None


def step(db: Db, answers: list[str]) -> str:
    areas = list(db.scalars(select(Authority).where(Authority.enrolled).order_by(Authority.name).limit(9)))
    if not areas:
        return "END No council is taking reports yet."
    if not answers:
        return _menu("Report a road danger. Your number is not kept.", [a.name for a in areas])
    area = _pick(answers[0], len(areas))
    if area is None:
        return "END That choice is not on the list. Please dial again."
    if len(answers) == 1:
        return _menu("What is the danger?", [LABELS[h] for h in HAZARDS])
    kind = _pick(answers[1], len(HAZARDS))
    if kind is None:
        return "END That choice is not on the list. Please dial again."
    if len(answers) == 2:
        return "CON Where is it? Type the road and nearest landmark. Do not type names of people."
    place = " ".join("*".join(answers[2:]).split())[:160]
    if len(place) < 4:
        return "END The place was too short. Please dial again."
    row = Hazard(reference=new_reference(), authority_id=areas[area].id, category=HAZARDS[kind],
                 channel="ussd", place=place)
    db.add(row)
    db.commit()
    return f"END Thank you. Your report number is {row.reference}."


@router.post("/ussd/{token}", response_class=PlainTextResponse)
def ussd(token: Annotated[str, Path(max_length=200)], db: Db,
         sessionId: Annotated[str, Form(max_length=120)],
         text: Annotated[str, Form(max_length=400)] = "") -> str:
    secret = get_settings().ussd_token
    if not secret or not hmac.compare_digest(token.encode(), secret.encode()):
        raise HTTPException(404, "Not found")
    # All calls come from the provider's servers, so limit the service as a whole.
    if not limiter.allow("ussd", "all", 600, 60) or not limiter.allow("ussd-session", sessionId, 12, 600):
        return "END The service is busy. Please try again later."
    return step(db, text.split("*") if text else [])

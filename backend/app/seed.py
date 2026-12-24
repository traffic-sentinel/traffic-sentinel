"""Add the configured cities. Safe to run on every start; never overwrites a council."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from .config import countries
from .models import Authority


def seed_areas(sessions: sessionmaker) -> int:
    with sessions() as db:
        known = set(db.scalars(select(Authority.slug)))
        new = [Authority(slug=a["slug"], name=a["name"], country=code, lat=a["lat"], lon=a["lon"],
                         timezone=a["timezone"])
               for code, c in countries().items() for a in c["areas"] if a["slug"] not in known]
        db.add_all(new)
        try:
            db.commit()
        except IntegrityError:  # another process seeded at the same moment
            db.rollback()
            return 0
        return len(new)

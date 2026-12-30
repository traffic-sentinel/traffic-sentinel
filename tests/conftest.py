import os

os.environ.update(TS_DATABASE_URL="sqlite://", TS_BACKGROUND_SYNC="false", TS_USSD_TOKEN="test-ussd-token",
                  TS_ENVIRONMENT="development", TS_TRUSTED_PROXIES="0")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app import database, passwords, security
from backend.app.database import Base, get_db
from backend.app.main import create_app
from backend.app.models import Authority
from backend.app.security import issue_key
from backend.app.seed import seed_areas


@pytest.fixture(autouse=True)
def quick_passwords(request, monkeypatch):
    """The real cost is far too slow for every test. test_password_hashing keeps it."""
    if request.node.name != "test_password_hashing":
        monkeypatch.setattr(passwords, "N", 2)


@pytest.fixture
def sessions(tmp_path):
    # TS_TEST_DATABASE_URL lets CI run the same tests on PostgreSQL.
    engine = database.make_engine(os.environ.get("TS_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    seed_areas(factory)
    yield factory
    engine.dispose()


@pytest.fixture
def client(sessions):
    def override():
        with sessions() as db:
            yield db

    security.limiter.reset()
    app = create_app()
    app.dependency_overrides[get_db] = override
    return TestClient(app)  # no lifespan: tests build their own database


@pytest.fixture
def keys(sessions):
    """Two enrolled councils, a key for each role in Kampala, and the operator's key."""
    with sessions() as db:
        found = {a.slug: a for a in db.scalars(select(Authority))}
        found["kampala"].enrolled = found["nairobi"].enrolled = True
        out = {role: issue_key(db, authority_id=found["kampala"].id, label=role, role=role)[1]
               for role in ("viewer", "editor", "admin")}
        out["nairobi"] = issue_key(db, authority_id=found["nairobi"].id, label="n", role="admin")[1]
        out["platform"] = issue_key(db, authority_id=None, label="op", role="platform")[1]
        db.commit()
    return {name: {"Authorization": f"Bearer {key}"} for name, key in out.items()}

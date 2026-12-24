import random
import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from backend.app.config import get_settings
from backend.app.main import create_app
from backend.app.models import AuditEvent, Crash

K = "/api/v1/authorities/kampala"
HEAD = "external_ref,occurred_at,severity,lat,lon,deaths,serious_injuries,slight_injuries,road_users\n"


def upload(client, key, text, dry_run=False):
    return client.post(f"{K}/crashes/import?dry_run={str(dry_run).lower()}", headers=key,
                       files={"file": ("c.csv", text if isinstance(text, bytes) else text.encode(), "text/csv")})


def crash(ref, when="2026-01-05T08:00:00", severity="serious", lat=0.31, lon=32.58, casualties="0,1,0", users="car"):
    return f"{ref},{when},{severity},{lat},{lon},{casualties},{users}\n"


# ── Access ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["", "/crashes", "/sites", "/screening", "/clusters", "/patterns",
                                  "/interventions", "/hazards", "/report", "/export/crashes.csv",
                                  "/export/screening.geojson", "/keys", "/audit",
                                  "/audit/check?number=1&fingerprint=00000000000000000000"])
def test_every_council_route_needs_the_right_key(client, keys, path):
    assert client.get(K + path).status_code == 401
    assert client.get(K + path, headers={"Authorization": "Bearer ts_wrong"}).status_code == 401
    assert client.get(K + path, headers=keys["nairobi"]).status_code == 404  # other tenant
    assert client.get(K + path, headers=keys["admin"]).status_code == 200


def test_roles_are_enforced(client, keys):
    site = [{"name": "A", "reference_group": "signal", "lat": 0.31, "lon": 32.58}]
    assert client.post(f"{K}/sites", headers=keys["viewer"], json=site).status_code == 403
    assert client.post(f"{K}/sites", headers=keys["editor"], json=site).status_code == 201
    assert client.get(f"{K}/export/crashes.csv", headers=keys["editor"]).status_code == 403
    assert client.post(f"{K}/keys", headers=keys["editor"], json={"label": "x1", "role": "admin"}).status_code == 403
    assert client.post("/api/v1/platform/authorities/kampala/keys", headers=keys["admin"],
                       json={"label": "x1", "role": "admin"}).status_code == 403


def test_a_council_cannot_touch_another_councils_rows(client, keys):
    mine = client.post(f"{K}/sites", headers=keys["admin"],
                       json=[{"name": "A", "reference_group": "signal", "lat": 0.31, "lon": 32.58}]).json()["ids"][0]
    other = "/api/v1/authorities/nairobi"
    works = {"site_id": mine, "kind": "Crossing", "works_started": "2025-01-01", "works_finished": "2025-02-01"}
    assert client.post(f"{other}/interventions", headers=keys["nairobi"], json=works).status_code == 404
    assert client.get(f"{other}/counts?site_id={mine}", headers=keys["nairobi"]).status_code == 404
    key_id = client.get(f"{K}/keys", headers=keys["admin"]).json()[0]["id"]
    assert client.delete(f"{other}/keys/{key_id}", headers=keys["nairobi"]).status_code == 404


def test_keys_can_be_revoked_and_expire(client, keys):
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    old = client.post(f"{K}/keys", headers=keys["admin"], json={"label": "old", "role": "viewer", "expires_at": past})
    new = client.post(f"{K}/keys", headers=keys["admin"], json={"label": "new", "role": "viewer"}).json()
    assert client.get(K, headers={"Authorization": f"Bearer {old.json()['key']}"}).status_code == 401
    auth = {"Authorization": f"Bearer {new['key']}"}
    assert client.get(K, headers=auth).status_code == 200
    assert client.delete(f"{K}/keys/{new['id']}", headers=keys["admin"]).status_code == 204
    assert client.get(K, headers=auth).status_code == 401
    assert new["key"] not in client.get(f"{K}/keys", headers=keys["admin"]).text


def test_guessing_keys_is_rate_limited(client, keys):
    codes = [client.get(K, headers={"Authorization": f"Bearer ts_{i}"}).status_code for i in range(25)]
    assert codes[0] == 401 and codes[-1] == 429
    assert client.get(K, headers=keys["viewer"]).status_code == 200  # good keys still work


# ── Crash import ────────────────────────────────────────────────────────────


def test_import_is_checked_first_and_repeatable(client, keys):
    text = HEAD + crash("A1") + crash("A2", severity="fatal", casualties="2,0,1", users="motorcycle|truck")
    assert upload(client, keys["editor"], text, dry_run=True).json() == {"dry_run": True, "valid_rows": 2}
    assert client.get(K, headers=keys["viewer"]).json()["crashes"] == 0
    assert upload(client, keys["editor"], text).json() == {"added": 2, "updated": 0}
    assert upload(client, keys["editor"], text).json() == {"added": 0, "updated": 2}
    rows = {r["external_ref"]: r for r in client.get(f"{K}/crashes", headers=keys["viewer"]).json()}
    assert rows["A1"]["occurred_at"].startswith("2026-01-05T05:00:00")  # local time stored as UTC
    assert rows["A2"]["road_users"] == ["motorcycle", "truck"]


@pytest.mark.parametrize("text,expect", [
    ("driver_name," + HEAD + "x," + crash("A1"), "personal data"),
    ("Number Plate," + HEAD + "x," + crash("A1"), "personal data"),
    ("extra," + HEAD + "x," + crash("A1"), "unknown columns"),
    ("external_ref,severity\nA1,fatal\n", "missing columns"),
    (HEAD, "no rows"),
    (b"\xff\xfe\x00", "UTF-8"),
])
def test_import_refuses_bad_files(client, keys, text, expect):
    r = upload(client, keys["editor"], text)
    assert r.status_code == 422 and expect in r.json()["detail"]["message"]


@pytest.mark.parametrize("row,expect", [
    (crash("B", when="2099-01-01T00:00:00"), "future"),
    (crash("B", lat=32.58, lon=0.31), "swapped"),
    (crash("B", severity="fatal", casualties="0,1,0"), "severity"),
    (crash("B", severity="slight", casualties="1,0,0"), "severity"),
    (crash("B", severity="terrible"), "severity"),
    (crash("B", lat="nan"), "lat"),
    (crash("B", casualties="-1,1,0"), "deaths"),
    (crash("B", users="spaceship"), "road_users"),
    ("B,2026-01-01\n", "columns"),
    (crash("GOOD"), "twice"),
])
def test_one_bad_row_saves_nothing(client, keys, row, expect):
    r = upload(client, keys["editor"], HEAD + crash("GOOD") + row)
    assert r.status_code == 422
    assert expect in str(r.json()["detail"]["errors"])
    assert client.get(K, headers=keys["viewer"]).json()["crashes"] == 0


def test_good_rows_are_saved_only_on_request_and_the_rest_are_counted(client, keys):
    text = HEAD + crash("GOOD") + crash("NOWHERE", lat="") + crash("SWAPPED", lat=32.58, lon=0.31)
    refused = upload(client, keys["editor"], text).json()["detail"]
    assert refused["valid_rows"] == 1 and len(refused["errors"]) == 2
    url = f"{K}/crashes/import?dry_run=false&skip_bad_rows=true"
    r = client.post(url, headers=keys["editor"], files={"file": ("c.csv", text, "text/csv")})
    assert r.json() == {"added": 1, "updated": 0, "skipped": 2}
    event = client.get(f"{K}/audit", headers=keys["admin"]).json()["events"][0]
    assert event["detail"]["skipped"] == 2
    for bad in (HEAD + crash("A", lat=""), "driver_name," + HEAD + "x," + crash("A")):
        assert client.post(url, headers=keys["editor"], files={"file": ("c.csv", bad, "text/csv")}).status_code == 422


def test_export_defuses_spreadsheet_formulas(client, keys):
    upload(client, keys["editor"], HEAD + crash("=cmd()") + crash("-2+3"))
    text = client.get(f"{K}/export/crashes.csv", headers=keys["admin"]).text
    assert "'=cmd()" in text and "'-2+3" in text


# ── Analysis, end to end ────────────────────────────────────────────────────


@pytest.fixture
def busy_council(client, keys):
    """Eight signals over four years. Site 0 is bad until works at the start of 2025."""
    rng = random.Random(7)
    sites = [{"name": f"Junction {i} <b>", "reference_group": "signal", "lat": 0.30 + i / 100, "lon": 32.58}
             for i in range(8)]
    ids = client.post(f"{K}/sites", headers=keys["editor"], json=sites).json()["ids"]
    rows, n = "", 0
    for i in range(8):
        for year in (2023, 2024, 2025, 2026):
            for _ in range(24 if i == 0 and year < 2025 else 5 + i % 3):
                when = datetime(year, 1, 20) + timedelta(days=rng.uniform(0, 330))
                rows += crash(f"C{n}", when.isoformat(timespec="seconds"), lat=0.30 + i / 100)
                n += 1
    for j in range(4):  # a cluster nowhere near a site
        rows += crash(f"X{j}", "2026-05-01T10:00:00", lat=0.3505, lon=32.62)
    assert upload(client, keys["editor"], HEAD + rows).status_code == 200
    return ids


def test_screening_clusters_patterns_and_report(client, keys, busy_council):
    top = client.get(f"{K}/screening?years=4", headers=keys["viewer"]).json()["sites"][0]
    assert top["site_id"] == busy_council[0] and top["status"] == "PRIORITY"
    assert top["expected_per_year"] < top["observed_per_year"]
    found = client.get(f"{K}/clusters", headers=keys["viewer"]).json()
    assert [(c["lat"], c["crashes"]) for c in found] == [(0.3505, 4)]
    pattern = client.get(f"{K}/patterns?years=5", headers=keys["viewer"]).json()
    assert sum(pattern["by_hour"]) == sum(pattern["by_day"].values()) == pattern["crashes"]
    page = client.get(f"{K}/report", headers=keys["viewer"]).text
    assert "Junction 0 &lt;b&gt;" in page and "<b>" not in page
    geo = client.get(f"{K}/export/screening.geojson", headers=keys["viewer"]).json()
    assert geo["features"][0]["geometry"]["coordinates"] == [32.58, 0.30]


def test_intervention_is_judged_against_similar_sites(client, keys, busy_council):
    works = {"site_id": busy_council[0], "kind": "Signal and crossing", "works_started": "2025-01-01",
             "works_finished": "2025-01-10", "cost": 1000}
    assert client.post(f"{K}/interventions", headers=keys["editor"], json=works).status_code == 201
    result = client.get(f"{K}/interventions", headers=keys["viewer"]).json()[0]["evaluation"]
    assert result["verdict"] == "REDUCED" and result["high"] < 1
    assert result["comparison_sites"] == 7


def test_empty_council_gets_no_invented_answers(client, keys):
    assert client.get(f"{K}/screening", headers=keys["viewer"]).json()["status"] == "NOT_ENOUGH_DATA"
    assert client.get(f"{K}/clusters", headers=keys["viewer"]).json() == []
    assert client.get(f"{K}/report", headers=keys["viewer"]).status_code == 200


# ── Hazards, web and USSD ───────────────────────────────────────────────────


def test_hazard_from_report_to_resolution(client, keys):
    spot = {"category": "pothole", "lat": 0.315, "lon": 32.58}
    ref = client.post("/api/v1/public/areas/kampala/hazards", json=spot).json()["reference"]
    url = f"/api/v1/public/hazards/{ref}"
    assert client.get(url).json()["status"] == "new"
    assert client.patch(f"{K}/hazards/{ref}", headers=keys["viewer"], json={"status": "resolved"}).status_code == 403
    client.patch(f"{K}/hazards/{ref}", headers=keys["editor"], json={"status": "acknowledged"})
    client.patch(f"{K}/hazards/{ref}", headers=keys["editor"], json={"status": "resolved"})
    done = client.get(url).json()
    assert done["status"] == "resolved" and done["closed"] and "lat" not in done
    again = client.patch(f"{K}/hazards/{ref}", headers=keys["editor"], json={"status": "acknowledged"})
    assert again.status_code == 409


def test_hazard_limits(client, keys):
    url, spot = "/api/v1/public/areas/kampala/hazards", {"category": "other", "lat": 0.315, "lon": 32.58}
    assert client.post(url, json={**spot, "phone": "0700000000"}).status_code == 422
    assert client.post(url, json={**spot, "lat": 40}).status_code == 422
    codes = [client.post(url, json=spot).status_code for _ in range(6)]
    assert 201 in codes and codes[-1] == 429
    assert client.post("/api/v1/public/areas/kigali/hazards", json=spot).status_code in (409, 429)


def test_ussd_report(client, keys):
    def dial(text, session="s1", token="test-ussd-token"):
        return client.post(f"/api/v1/ussd/{token}", data={"sessionId": session, "text": text,
                                                          "phoneNumber": "+256700000001"})
    assert dial("", token="wrong").status_code == 404
    assert "1. Kampala" in dial("").text
    assert dial("1").text.startswith("CON What is the danger?")
    assert dial("9").text.startswith("END")
    assert dial("1*1").text.startswith("CON Where")
    done = dial("1*1*Jinja Road near the market").text
    assert done.startswith("END Thank you")
    listing = client.get(f"{K}/hazards", headers=keys["viewer"])
    assert listing.json()[0]["place"] == "Jinja Road near the market"
    assert "256700000001" not in listing.text


# ── Audit trail ─────────────────────────────────────────────────────────────


def test_tampering_with_the_audit_trail_is_detected(client, keys, sessions):
    for i in range(3):
        upload(client, keys["editor"], HEAD + crash(f"A{i}"))
    assert client.get(f"{K}/audit", headers=keys["admin"]).json()["chain"]["intact"]
    with sessions() as db:
        db.execute(update(AuditEvent).where(AuditEvent.seq == 2).values(actor="someone-else"))
        db.commit()
    chain = client.get(f"{K}/audit", headers=keys["admin"]).json()["chain"]
    assert chain == {"intact": False, "broken_at": 2, "head": chain["head"]}


def test_deleting_a_crash_is_recorded(client, keys, sessions):
    upload(client, keys["editor"], HEAD + crash("A1"))
    assert client.delete(f"{K}/crashes/A1", headers=keys["editor"]).status_code == 403
    assert client.delete(f"{K}/crashes/A1", headers=keys["admin"]).status_code == 204
    with sessions() as db:
        assert db.scalar(select(Crash)) is None
    assert client.get(f"{K}/audit", headers=keys["admin"]).json()["events"][0]["action"] == "crash.deleted"


# ── Counts, platform, portal, hardening ─────────────────────────────────────


def test_counts_replace_on_resend(client, keys):
    site = client.post(f"{K}/sites", headers=keys["editor"],
                       json=[{"name": "A", "reference_group": "signal", "lat": 0.31, "lon": 32.58}]).json()["ids"][0]
    body = {"site_id": site, "camera": "cam1", "started_at": "2026-01-05T08:00:00", "minutes": 15,
            "counts": {"motorcycle": 40}, "method": "manual"}
    client.post(f"{K}/counts", headers=keys["editor"], json=body)
    client.post(f"{K}/counts", headers=keys["editor"], json={**body, "counts": {"motorcycle": 42}})
    rows = client.get(f"{K}/counts?site_id={site}", headers=keys["viewer"]).json()
    assert [r["counts"] for r in rows] == [{"motorcycle": 42}]


def test_platform_enrols_a_council(client, keys):
    p = "/api/v1/platform/authorities"
    body = {"slug": "mbarara-city", "name": "Mbarara City", "country": "UG", "lat": -0.6, "lon": 30.65,
            "timezone": "Africa/Kampala"}
    assert client.post(p, headers=keys["platform"], json=body).status_code == 201
    assert client.post(p, headers=keys["platform"], json=body).status_code == 409
    assert client.post(p, headers=keys["platform"], json={**body, "slug": "x1", "timezone": "Mars"}).status_code == 422
    client.patch(f"{p}/mbarara-city", headers=keys["platform"], json={"enrolled": True})
    key = client.post(f"{p}/mbarara-city/keys", headers=keys["platform"], json={"label": "clerk", "role": "admin"})
    mine = client.get("/api/v1/authorities/mbarara-city", headers={"Authorization": f"Bearer {key.json()['key']}"})
    assert mine.json()["enrolled"] is True


def test_priorities_are_private_until_the_council_publishes(client, keys, busy_council):
    url = "/api/v1/public/areas/kampala/priorities"
    assert client.get(url).json() == {"published": False, "sites": []}
    client.patch(f"{K}/portal", headers=keys["admin"], json={"publish_screening": True})
    shown = client.get(url).json()
    assert shown["sites"][0]["status"] == "PRIORITY" and "crashes" not in shown["sites"][0]


def test_hardening(client, monkeypatch):
    r = client.get("/api/v1/health")
    assert r.json()["status"] == "ok"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert client.post("/api/v1/public/areas/kampala/hazards", content=b"x" * 6_000_000).status_code == 413
    evil = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in evil.headers
    monkeypatch.setattr(get_settings(), "environment", "production")
    from fastapi.testclient import TestClient
    live = TestClient(create_app())
    assert live.get("/openapi.json").status_code == 404 and live.get("/docs").status_code == 404


def test_crash_rate_appears_only_when_the_whole_day_is_counted(client, keys, busy_council):
    def send(site, hours, camera="a"):
        for h in range(hours):
            body = {"site_id": site, "camera": camera, "started_at": f"2026-06-01T{h:02}:00:00", "minutes": 60,
                    "counts": {"motorcycle": 60, "car": 40, "pedestrian": 500}, "method": "manual"}
            assert client.post(f"{K}/counts", headers=keys["editor"], json=body).status_code == 201

    send(busy_council[0], 24)
    send(busy_council[1], 23)
    sites = {s["site_id"]: s for s in
             client.get(f"{K}/screening?years=3", headers=keys["viewer"]).json()["sites"]}
    full = sites[busy_council[0]]
    assert full["vehicles_per_day"] == pytest.approx(2400)
    assert full["crashes_per_million_vehicles"] == pytest.approx(
        full["crashes"] * 1e6 / (2400 * 365.25 * 3), rel=0.01)
    assert sites[busy_council[1]]["vehicles_per_day"] is None
    assert "Crashes per million vehicles" in client.get(f"{K}/report", headers=keys["viewer"]).text
    send(busy_council[0], 5, camera="b")  # a second line not yet covering the day: no figure
    again = client.get(f"{K}/screening?years=3", headers=keys["viewer"]).json()["sites"]
    assert all(s["vehicles_per_day"] is None for s in again)


def test_report_fingerprint_exposes_a_rewritten_trail(client, keys, sessions):
    from backend.app import audit

    for ref in ("A", "B"):
        upload(client, keys["editor"], HEAD + crash(ref))
    page = client.get(f"{K}/report", headers=keys["viewer"]).text
    number, code = re.search(r"Audit record (\d+), fingerprint <strong>([0-9a-f ]+)</strong>", page).groups()
    url = f"{K}/audit/check?number={number}&fingerprint={code}"
    upload(client, keys["editor"], HEAD + crash("C"))
    assert client.get(url, headers=keys["viewer"]).json() == {"matches": True}
    assert client.get(url.replace(f"number={number}", "number=1"), headers=keys["viewer"]).json() == {"matches": False}
    with sessions() as db:  # someone with the whole database rebuilds a chain that looks intact
        previous = audit.GENESIS
        for e in db.scalars(select(AuditEvent).order_by(AuditEvent.seq)):
            e.detail, e.previous_hash = {**e.detail, "added": 9}, previous
            previous = e.hash = audit._digest(e.seq, e.at, e.actor, e.action, e.detail, previous)
        db.commit()
    trail = client.get(f"{K}/audit", headers=keys["admin"]).json()
    assert trail["chain"]["intact"] and trail["events"][0]["who"] == "editor"
    assert client.get(url, headers=keys["viewer"]).json() == {"matches": False}

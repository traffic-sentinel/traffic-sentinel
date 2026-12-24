"""Sync behaviour with recorded-shape replies; no network."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from backend.app.database import utcnow
from backend.app.models import Indicator, NewsItem, RoadFeature, SyncRun, Weather
from backend.app.services.public_data import advisories
from backend.app.sync import runner
from backend.app.sync.sources import SOURCES, SourceError


def fake(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def weather_reply(request):
    n = len(request.url.params["latitude"].split(","))
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")
    return httpx.Response(200, json=[{"current": {"time": now, "precipitation": 9.0, "visibility": 400,
                                                  "wind_gusts_10m": 20, "is_day": 0},
                                      "hourly": {"precipitation": [1, None, 3], "visibility": [None, 900]}}] * n)


def test_weather_sync_and_freshness(sessions):
    runner.run_due(sessions, only=["weather"], client=fake(weather_reply))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Weather)) == 26
        state = {f["source"]: f for f in runner.freshness(db)}
        assert state["weather"]["status"] == "LIVE" and state["roads"]["status"] == "NO_DATA"
        kinds = [(a["kind"], a["when"]) for a in advisories(db.scalars(select(Weather)).first())]
    assert kinds == [("heavy_rain", "now"), ("low_visibility", "now"), ("rain", "next"), ("low_visibility", "next")]
    assert runner.run_due(sessions, only=["weather"], client=fake(weather_reply)) == {}  # not due yet


def test_failure_keeps_old_data_and_says_so(sessions):
    runner.run_due(sessions, only=["weather"], client=fake(weather_reply))
    runner.run_due(sessions, only=["weather"], force=True, client=fake(lambda r: httpx.Response(500)))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Weather)) == 26
        state = runner.freshness(db)[0]
        assert state["failing"][0]["error"] == "HTTP 500"
        for run in db.scalars(select(SyncRun)):
            run.finished_at = utcnow() - timedelta(hours=5)
        db.commit()
        assert runner.freshness(db)[0]["status"] == "STALE"


def test_too_many_requests_stops_the_whole_source(sessions):
    calls = []

    def busy(request):
        calls.append(request.url.host)
        return httpx.Response(429)

    runner.run_due(sessions, only=["roads"], client=fake(busy))
    assert calls == ["overpass-api.de"]  # one city, one server, then it stops
    runner.run_due(sessions, only=["roads"], client=fake(busy))
    assert len(calls) == 1


def overpass(count, remark=None):
    body = {"osm3s": {"timestamp_osm_base": "2026-12-23T10:00:00Z"},
            "elements": [{"type": "node", "id": i, "lat": 0.3, "lon": 32.5, "tags": {"highway": "crossing"}}
                         for i in range(count)]}
    return httpx.Response(200, json=body | ({"remark": remark} if remark else {}))


def test_roads_use_the_mirror_and_reject_partial_answers(sessions):
    source = SOURCES["roads"]

    def total():
        with sessions() as db:
            return db.scalar(select(func.count()).select_from(RoadFeature))

    def main_is_down(request):
        return httpx.Response(502) if request.url.host == "overpass-api.de" else overpass(10)

    assert runner.run_one(sessions, fake(main_is_down), source, "kampala") and total() == 10
    assert not runner.run_one(sessions, fake(lambda r: overpass(3)), source, "kampala")
    assert not runner.run_one(sessions, fake(lambda r: overpass(10, "runtime error: timed out")), source, "kampala")
    assert total() == 10


def test_news_drops_unsafe_links_and_treats_empty_as_failure(sessions):
    def article(url, country="Uganda"):
        return {"url": url, "title": "Crash  on\nroad", "domain": "x.ug", "language": "English",
                "sourcecountry": country, "seendate": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")}
    items = [article("https://x.ug/1"), article("https://x.ug/1"), article("javascript:alert(1)"),
             article("https://x.fr/1", "France")]
    news = SOURCES["news"]
    assert runner.run_one(sessions, fake(lambda r: httpx.Response(200, json={"articles": items})), news, "all")
    with sessions() as db:
        assert [(n.url, n.title) for n in db.scalars(select(NewsItem))] == [("https://x.ug/1", "Crash on road")]
    assert not runner.run_one(sessions, fake(lambda r: httpx.Response(200, json={})), news, "all")
    assert not runner.run_one(sessions, fake(lambda r: httpx.Response(200, text="Please limit")), news, "all")


def test_who_keeps_only_the_total_for_both_sexes(sessions):
    def reply(request):
        base = {"SpatialDim": "UGA", "TimeDim": 2021, "Low": 1, "High": 3}
        return httpx.Response(200, json={"value": [{**base, "Dim1": "SEX_BTSX", "NumericValue": 2},
                                                   {**base, "Dim1": "SEX_MLE", "NumericValue": 9}]})
    assert runner.run_one(sessions, fake(reply), SOURCES["who"], "all")
    with sessions() as db:
        assert {i.value for i in db.scalars(select(Indicator))} == {2}


@pytest.mark.parametrize("exc", [httpx.ConnectTimeout("https://host/?secret=1"), KeyError("current")])
def test_errors_are_short_and_leak_nothing(sessions, exc):
    def broken(request):
        raise exc
    runner.run_one(sessions, fake(broken), SOURCES["weather"], "all")
    with sessions() as db:
        assert db.scalar(select(SyncRun.error)) == type(exc).__name__


def test_snapshot_is_complete(client, sessions):
    runner.run_due(sessions, only=["weather"], client=fake(weather_reply))
    data = client.get("/api/v1/public/snapshot").json()
    assert [c["code"] for c in data["countries"]] == ["UG", "KE", "TZ", "RW", "ET", "CD"]
    assert len(data["survey_hotspots"]["places"]) == 234
    assert data["countries"][0]["areas"][0]["weather"]["advisories"]


def test_met_norway_weather(sessions):
    from backend.app.sync.sources import sync_weather_met

    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    def reply(request):
        assert request.url.host == "api.met.no"
        rain = [99, 0.2, 0, 8.5, 0, 0, 0, 50]  # one hour ago, then now .. +6 h
        steps = [{"time": (base + timedelta(hours=i - 1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "data": {
            "next_1_hours": {"summary": {"symbol_code": "rain_night"}, "details": {"precipitation_amount": mm}}}}
            for i, mm in enumerate(rain)]
        return httpx.Response(200, json={"properties": {"timeseries": steps}})

    with sessions() as db:
        assert sync_weather_met(db, fake(reply), "all") == (26, base)
        db.commit()
        row = db.scalars(select(Weather)).first()
        assert (row.rain_mm, row.peak_rain_6h_mm, row.is_day, row.visibility_m) == (0.2, 8.5, False, None)
        with pytest.raises(SourceError):
            sync_weather_met(db, fake(lambda r: httpx.Response(200, json={"properties": {"timeseries": []}})), "all")


def test_static_site_has_live_data_and_no_staff_pages(sessions, tmp_path, monkeypatch):
    from scripts import build_site

    monkeypatch.setattr(build_site, "session_factory", lambda: sessions)
    site = tmp_path / "site"
    assert build_site.build(site)["countries"]
    names = {p.name for p in site.iterdir()}
    assert {"index.html", "app.js", "live.json", "vendor"} <= names
    assert not names & {"console.html", "console.js", "record.html", "record.js", "sw.js"}
    assert "console.html" not in (site / "index.html").read_text(encoding="utf-8")


def test_a_slow_source_runs_last_and_stops_in_time(sessions, monkeypatch):
    assert list(SOURCES)[-1] == "roads"
    clock, asked = [0.0], []
    monkeypatch.setattr(runner.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(runner.time, "sleep", lambda _s: None)

    def slow(sessions, client, source, scope):
        clock[0] += 150
        asked.append(scope)
        with sessions() as db, db.begin():
            db.add(SyncRun(source=source.name, scope=scope, ok=False, error="ReadTimeout",
                           finished_at=utcnow() - timedelta(hours=1)))
        return False

    monkeypatch.setattr(runner, "run_one", slow)
    assert runner.run_due(sessions, only=["roads"], seconds=600) == {"roads": [0, 4]}
    first = list(asked)
    runner.run_due(sessions, only=["roads"], seconds=600)
    assert len(asked) == 8 and not set(first) & set(asked[4:])  # the next run moves on to other cities

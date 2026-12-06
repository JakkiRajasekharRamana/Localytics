"""The FastAPI service (api.main) through fastapi.testclient. No test reaches the network: the
data.gov.in client is replaced, and the advisor's chat is covered in test_advisor.py."""

import csv
import gzip
import io
import json
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import air_client
import data_store
import school_profiles as sp
from api import main


def reading(value="87", station="Test station", lat="28.6", lon="77.2", pollutant="PM2.5"):
    return {
        "station": station,
        "city": "Delhi",
        "state": "Delhi",
        "latitude": lat,
        "longitude": lon,
        "pollutant_id": pollutant,
        "avg_value": value,
        "min_value": "10",
        "max_value": "200",
        "last_update": "16-10-2026 14:00:00",
    }


@pytest.fixture
def client():
    main.get_engine().reload_air()  # the shared engine sees this test's air cache
    return TestClient(main.app, base_url="http://localhost")


@pytest.fixture
def cell_id():
    return main.get_engine().cells[0]["id"]


def cache(state, city, rows, stamp="2026-12-01T00:00:00+00:00"):
    with sqlite3.connect(data_store.DB) as db:
        db.execute(
            "INSERT OR REPLACE INTO air_cache VALUES (?,?,?)",
            (json.dumps([state.casefold(), city.casefold()]), stamp, json.dumps(rows)),
        )


# ---------- health ----------
def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["cells"] == 2744  # 1487 Delhi + 1257 Gurugram
    assert body["data_built_at"]
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_missing_database_is_503(monkeypatch, tmp_path):
    monkeypatch.setattr(data_store, "DB", tmp_path / "missing.sqlite")
    response = TestClient(main.app, base_url="http://localhost").get("/api/health")
    assert response.status_code == 503
    assert "areas.sqlite" in response.json()["detail"]


# ---------- the map's endpoints (/api/localytics) ----------
def test_grid(client):
    body = client.get("/api/localytics/grid").json()
    assert set(body) == {"factors", "grid", "groups"}
    features = body["grid"]["features"]
    assert len(features) == 2744 and features[0]["id"] == 0
    assert set(features[0]["properties"]) == {"area"}
    assert len(body["groups"]) == 1487  # the clustering report covers Delhi only


def test_rank(client):
    body = client.get("/api/localytics/rank").json()
    assert set(body) == {"areas", "air_fetched"}
    assert set(body["areas"][0]) == {"id", "label", "score", "pm"}
    scores = [a["score"] for a in body["areas"] if a["score"] is not None]
    assert scores == sorted(scores, reverse=True)
    for query in ["w_park=nan", "radius=3", "w_workplace=3", "must_school=10", "cap=7"]:
        response = client.get("/api/localytics/rank?" + query)
        assert response.status_code == 400 and "error" in response.json()


def test_blank_values_are_ignored_like_before(client):
    assert client.get("/api/localytics/rank?radius=&work_lat=&work_lon=").status_code == 200


def test_area(client, cell_id):
    body = client.get(f"/api/localytics/area?id={cell_id}").json()
    assert body["id"] == cell_id and "school" in body["features"]
    assert client.get("/api/localytics/area?id=nope").json() == {"error": "Area unavailable."}
    assert client.get("/api/localytics/area?id=nope").status_code == 404
    assert client.get(f"/api/localytics/area?id={cell_id}&radius=3").status_code == 400


def test_snapshot_air_scores_old_readings_and_drops_stale_ones(client):
    engine = main.get_engine()
    cell = engine.cells[0]
    old = dict(reading("50", lat=str(cell["lat"]), lon=str(cell["lon"])), last_update="01-11-2026 10:00:00")
    cache("Delhi", "", [old])
    cache("Haryana", "Gurugram", [])
    cache("Delhi", "Openaq", [])
    cache("Delhi", "Delhi", [])
    cache("Haryana", "", [])
    engine.reload_air()
    # A reading weeks old still scores: the map's air layer is a snapshot.
    body = client.get(f"/api/localytics/area?id={cell['id']}&w_air=5").json()
    assert body["air"]["scoring_value"] == 50
    assert body["air"]["age_hours"] > 6
    # ...but not next to a reading from days later: only the newest snapshot counts.
    newer = dict(reading("90", station="Elsewhere", lat="28.9", lon="77.0"), last_update="10-11-2026 10:00:00")
    cache("Haryana", "", [newer])
    engine.reload_air()
    assert [s["name"] for s in engine.stations] == ["Elsewhere"]


def test_school_lookup(client):
    body = client.get("/api/localytics/schools?lat=28.6315&lon=77.2167").json()
    assert set(body) == {"profile", "nearby", "source"}
    assert body["profile"]["status"] == "ok" and body["profile"]["pincode"] == "110001"
    assert body["profile"]["min_schools_for_range"] == 5
    assert client.get("/api/localytics/schools?lat=19.07&lon=72.88").json()["profile"] == {
        "status": "outside"
    }
    for query in ["", "?lat=28.6", "?lat=abc&lon=77.2", "?lat=nan&lon=77.2", "?lat=95&lon=77.2"]:
        response = client.get("/api/localytics/schools" + query)
        assert response.status_code == 400
        assert response.json() == {"error": "Send lat and lon."}


def test_school_lookup_no_schools_and_missing_data(client, monkeypatch):
    boundaries, profiles = sp.load_boundaries(), sp.load_profiles()
    pincode = boundaries[0]["pincode"]
    trimmed = dict(profiles, pincodes=[p for p in profiles["pincodes"] if p["pincode"] != pincode])
    monkeypatch.setattr(sp, "load_profiles", lambda: trimmed)
    west, south, east, north = boundaries[0]["bbox"]
    inside = next(
        (la, lo)
        for la in (south + (north - south) * f / 10 for f in range(1, 10))
        for lo in (west + (east - west) * g / 10 for g in range(1, 10))
        if sp.pincode_at(boundaries, la, lo) == pincode
    )
    body = client.get("/api/localytics/schools?lat=%s&lon=%s" % inside).json()
    assert body["profile"] == {"status": "no_schools", "pincode": pincode}
    monkeypatch.setattr(sp, "load_boundaries", lambda: None)
    body = client.get("/api/localytics/schools?lat=28.63&lon=77.21").json()
    assert body["profile"] == {"status": "missing"}


def test_advisor_endpoints(client, monkeypatch):
    class FakeAdvisor:
        def status(self):
            return dict(llm=False, provider=None, model=None)

        def chat(self, session, text):
            from api.advisor_chat import ChatError

            raise ChatError("no_key", "The chat needs an API key.")

        def reset(self, session):
            self.reset_called = session

    fake = FakeAdvisor()
    monkeypatch.setattr(main, "get_advisor", lambda: fake)
    assert client.get("/api/localytics/advisor/status").json() == {
        "llm": False, "provider": None, "model": None,
    }
    response = client.post("/api/localytics/advisor/chat", json={"session": "s", "text": "hi"})
    assert response.status_code == 503
    assert response.json() == {"error": "no_key", "message": "The chat needs an API key."}
    assert client.post("/api/localytics/advisor/reset", json={"session": "s"}).json() == {"ok": True}
    assert fake.reset_called == "s"
    search = client.post(
        "/api/localytics/advisor/search", json={"brief": {"mode": "rent", "bhk": [2], "city": "delhi"}}
    ).json()
    assert search["search"]["counts"]["matched"] > 0
    bad = client.post("/api/localytics/advisor/search", json={"brief": {"mode": "rent"}})
    assert bad.status_code == 400 and bad.json()["error"] == "brief"
    for body in [b"[1]", b"not json"]:
        response = client.post(
            "/api/localytics/advisor/search", content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 400 and response.json() == {"error": "Send a JSON object."}
    huge = client.post(
        "/api/localytics/advisor/search", content=b" " * 20001, headers={"Content-Type": "application/json"}
    )
    assert huge.status_code == 413 and huge.json() == {"error": "Request too large."}


def test_advisor_bug_is_a_500_with_a_message(client, monkeypatch):
    def broken(brief):
        raise RuntimeError("bug")

    monkeypatch.setattr(main.advisor_engine, "search", broken)
    response = client.post("/api/localytics/advisor/search", json={"brief": {}})
    assert response.status_code == 500 and response.json()["error"] == "error"


# ---------- areas ----------
def test_area_detail(client, cell_id):
    body = client.get("/api/areas/" + cell_id).json()
    assert body["id"] == cell_id and "school" in body["features"]
    assert body == client.get("/api/localytics/area?id=" + cell_id).json()
    assert client.get("/api/areas/unknown").status_code == 404
    assert client.get("/api/areas/unknown").json() == {"detail": "Area unavailable."}
    for query in ["w_park=nan", "radius=3", "w_workplace=3", "must_school=10"]:
        response = client.get(f"/api/areas/{cell_id}?{query}")
        assert response.status_code == 400 and response.json()["detail"]


def test_area_detail_air_weight_contributes(client):
    engine = main.get_engine()
    cell = engine.cells[0]
    stamp = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d-%m-%Y %H:%M:%S")
    record = dict(reading("50", lat=str(cell["lat"]), lon=str(cell["lon"])), last_update=stamp)
    cache("Delhi", "", [record], stamp="2099-01-01T00:00:00+00:00")
    engine.reload_air()
    r = client.get(f"/api/areas/{cell['id']}?w_air=5").json()
    assert r["scores"]["air"] == 0.8
    assert r["contributions"]["air"] > 0
    assert r["air"]["scoring_value"] == 50
    assert "not official AQI" in r["air"]["status"]
    assert client.get(f"/api/areas/{cell['id']}?w_air=0").json()["score"] != r["score"]


def test_export_csv(client):
    response = client.get("/api/areas/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "localytics_areas.csv" in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][:6] == [
        "area_id", "nearby_locality", "latitude", "longitude", "suitability_score", "missing_factors",
    ]
    assert rows[0][-1] == "pm25" and "air_score" in rows[0]
    assert len(rows) == 2745
    ranked = client.get("/api/localytics/rank?w_park=5&radius=5").json()["areas"]
    exported = list(csv.reader(io.StringIO(client.get("/api/areas/export.csv?w_park=5&radius=5").text)))
    assert [r[0] for r in exported[1:]] == [a["id"] for a in ranked]
    assert client.get("/api/areas/export.csv?radius=3").status_code == 400


def test_export_neutralises_spreadsheet_formulas(client, monkeypatch):
    engine = main.get_engine()
    cell = dict(engine.cells[0], label="=HYPERLINK(1)")
    monkeypatch.setattr(engine, "cells", [cell])
    rows = list(csv.reader(io.StringIO(client.get("/api/areas/export.csv").text)))
    assert rows[1][1] == "'=HYPERLINK(1)"


# ---------- air quality ----------
def test_air_searches(client):
    cache("Maharashtra", "Pune", [reading()] * 3, stamp="2099-01-01T00:00:00+00:00")
    searches = client.get("/api/air/searches").json()["searches"]
    assert searches[0] == {
        "state": "maharashtra", "city": "pune", "fetched_at": "2099-01-01T00:00:00+00:00", "records": 3,
    }
    stamps = [s["fetched_at"] for s in searches]
    assert stamps == sorted(stamps, reverse=True)


def test_air_stations(client):
    rows = [reading(), reading("NA", pollutant="CO"), dict(reading(), latitude="nan"),
            reading("NA", station="Grey station", lat="28.7")]
    cache("Delhi", "Delhi", rows)
    body = client.get("/api/air/stations?state=DELHI&city=delhi").json()
    assert (body["state"], body["city"]) == ("delhi", "delhi")
    assert body["counts"] == {"records": 4, "stations": 2, "skipped": 1}
    by_name = {s["name"]: s for s in body["stations"]}
    test = by_name["Test station"]
    assert test["pm25"] == 87.0 and test["band"] == {"label": "Moderate", "color": "#ffff00"}
    assert test["updated"] == "2026-10-16T14:00:00+05:30"
    assert {r["pollutant_id"] for r in test["readings"]} == {"PM2.5", "CO"}
    assert set(test["readings"][0]) == {"pollutant_id", "avg_value", "min_value", "max_value", "last_update"}
    grey = by_name["Grey station"]
    assert grey["pm25"] is None and grey["band"] == {"label": "No PM2.5 data", "color": "#808080"}


def test_air_stations_errors(client):
    assert client.get("/api/air/stations").status_code == 400
    assert client.get("/api/air/stations?state=" + "x" * 101).status_code == 400
    response = client.get("/api/air/stations?state=Goa&city=Panaji")
    assert response.status_code == 404 and "POST /api/air/refresh" in response.json()["detail"]


def test_air_refresh(client, monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    calls = []

    def fetch(state, city):
        calls.append((state, city))
        return [reading(), reading("NA", pollutant="CO"), dict(reading(), latitude="nan")]

    monkeypatch.setattr(air_client, "fetch_records", fetch)
    response = client.post("/api/air/refresh", json={"state": "  Uttar   Pradesh ", "city": "Agra"})
    assert response.status_code == 200
    body = response.json()
    assert calls == [("Uttar Pradesh", "Agra")]
    assert body["cached"] is True and (body["state"], body["city"]) == ("uttar pradesh", "agra")
    assert body["counts"] == {"records": 3, "stations": 1, "skipped": 1}
    assert body["stations"][0]["band"]["label"] == "Moderate"
    # the refresh is cached: the same shape comes back from /api/air/stations
    cached = client.get("/api/air/stations?state=Uttar Pradesh&city=Agra").json()
    assert cached == {k: v for k, v in body.items() if k != "cached"}


def test_air_refresh_of_delhi_updates_the_map(client, monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    stamp = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d-%m-%Y %H:%M:%S")
    row = dict(reading("12", station="Fresh monitor"), last_update=stamp)
    monkeypatch.setattr(air_client, "fetch_records", lambda state, city: [row])
    assert client.post("/api/air/refresh", json={"state": "Delhi"}).status_code == 200
    assert [s["name"] for s in main.get_engine().stations] == ["Fresh monitor"]


def test_air_refresh_no_results(client, monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    monkeypatch.setattr(air_client, "fetch_records", lambda *a: [])
    before = data_store.air_searches()
    body = client.post("/api/air/refresh", json={"state": "Delhi"}).json()
    assert body["counts"] == {"records": 0, "stations": 0, "skipped": 0} and body["stations"] == []
    assert body["cached"] is False and data_store.air_searches() == before


def test_air_refresh_errors(client, monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    for body in [{}, {"state": " "}, {"state": "x" * 101}, {"state": "Delhi", "city": "y" * 101}]:
        response = client.post("/api/air/refresh", json=body)
        assert response.status_code == 400 and "Enter a state" in response.json()["detail"]
    for raw in [b"[]", b"{bad"]:
        assert client.post("/api/air/refresh", content=raw, headers={"Content-Type": "application/json"}).status_code == 400
    before = data_store.air_searches()

    def failing(*args):
        raise air_client.FetchError("The air-quality API could not be reached.")

    monkeypatch.setattr(air_client, "_fetch_records", failing)
    response = client.post("/api/air/refresh", json={"state": "Delhi"})
    assert response.status_code == 502
    assert response.json() == {"detail": "The air-quality API could not be reached."}
    assert data_store.air_searches() == before  # a failed refresh keeps the cache


@pytest.mark.parametrize("key", [None, "", "YOUR_API_KEY_HERE"])
def test_air_refresh_without_key(client, monkeypatch, key):
    if key is None:
        monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    else:
        monkeypatch.setenv("DATA_GOV_API_KEY", key)
    monkeypatch.setattr(air_client, "fetch_records", lambda *a: pytest.fail("must not fetch"))
    response = client.post("/api/air/refresh", json={"state": "Delhi"})
    assert response.status_code == 503 and "DATA_GOV_API_KEY" in response.json()["detail"]


# ---------- transport ----------
def test_transport_categories(client):
    assert client.get("/api/transport/categories").json() == {
        "categories": [
            {"id": "bus_stop", "label": "Bus stops", "color": "#2878b5"},
            {"id": "metro_station", "label": "Metro stations", "color": "#8b46a5"},
            {"id": "airport_terminal", "label": "Airport terminals", "color": "#db7618"},
        ]
    }


def test_transport_search(client):
    body = client.get("/api/transport/search?lat=28.6139&lon=77.2090&radius_km=5&limit=5").json()
    assert (body["lat"], body["lon"], body["radius_km"], body["limit"]) == (28.6139, 77.209, 5.0, 5)
    assert body["covered"] is True
    assert set(body["results"]) == {"bus_stop", "metro_station", "airport_terminal"}
    for places in body["results"].values():
        distances = [p["distance_km"] for p in places]
        assert distances == sorted(distances) and len(places) <= 5 and all(d <= 5 for d in distances)
    assert body["results"]["bus_stop"] and body["results"]["metro_station"]
    place = body["results"]["metro_station"][0]
    assert set(place) == {
        "name", "category", "lat", "lon", "distance_km", "approximate", "coordinate_method",
        "operator", "network", "osm_type", "osm_id",
    }
    defaults = client.get("/api/transport/search?lat=28.6139&lon=77.2090").json()
    assert (defaults["radius_km"], defaults["limit"]) == (5.0, 5)


def test_transport_search_outside_the_extract_is_not_covered(client):
    body = client.get("/api/transport/search?lat=12.97&lon=77.59&radius_km=1&limit=1").json()
    assert body["covered"] is False


def test_transport_search_invalid_input(client):
    for query in [
        "lat=bad&lon=77.2", "lat=nan&lon=77.2", "lat=91&lon=77.2", "lon=77.2",
        "lat=28.6&lon=77.2&radius_km=0.05", "lat=28.6&lon=77.2&radius_km=101",
        "lat=28.6&lon=77.2&radius_km=inf", "lat=28.6&lon=77.2&limit=0",
        "lat=28.6&lon=77.2&limit=21", "lat=28.6&lon=77.2&limit=2.5",
    ]:
        response = client.get("/api/transport/search?" + query)
        assert response.status_code == 400, query
        assert "Enter valid coordinates" in response.json()["detail"]


def test_transport_data_missing(client, monkeypatch):
    import transport

    def missing():
        raise FileNotFoundError("transport_locations.csv")

    monkeypatch.setattr(transport, "load_transport", missing)
    response = client.get("/api/transport/search?lat=28.6&lon=77.2")
    assert response.status_code == 503 and "connectivity folder" in response.json()["detail"]


def test_transport_with_invalid_metadata_is_not_covered(client, monkeypatch):
    monkeypatch.setattr(main, "source_bounds", lambda: [])
    body = client.get("/api/transport/search?lat=28.6139&lon=77.2090").json()
    assert body["covered"] is False and body["results"]["bus_stop"]


# ---------- school profiles ----------
def test_school_pincodes(client):
    body = client.get("/api/schools/pincodes").json()
    assert set(body) == {"metadata", "delhi", "pincodes"}
    meta = body["metadata"]
    assert meta["min_schools_for_range"] == 5 and meta["schools_total"] == 5556 and meta["rules"]
    assert body["delhi"]["schools"] == 5556
    assert len(body["pincodes"]) == meta["pincode_count"] == 93
    row = next(p for p in body["pincodes"] if p["pincode"] == "110094")
    assert set(row) == {
        "pincode", "has_boundary", "schools", "students", "teachers", "private_pct", "management",
        "indicators",
    }
    assert set(row["indicators"]) == {
        "pupil_teacher_ratio", "students_per_classroom", "pct_postgraduate_teachers",
        "pct_computer_trained_teachers",
    }
    assert sum(m["count"] for m in row["management"]) == row["schools"]
    # fewer than 5 schools: ranges are hidden
    for p in body["pincodes"]:
        for stats in p["indicators"].values():
            hidden = p["schools"] < 5 or stats["n"] < 5
            assert stats["shown"] is not hidden
            if hidden:
                assert stats["median"] is stats["p10"] is stats["p90"] is None
            else:
                assert stats["p10"] <= stats["median"] <= stats["p90"]


def test_school_pincode_detail(client):
    body = client.get("/api/schools/pincodes/110094").json()
    assert body["pincode"] == "110094" and body["has_boundary"] is True
    assert [i["key"] for i in body["indicators"]] == [k for k, *_ in sp.INDICATORS]
    ptr = body["indicators"][0]
    assert ptr["label"] == "Pupil-teacher ratio" and ptr["here"]["shown"] and ptr["delhi"]["shown"]
    assert body["delhi"]["schools"] == 5556
    assert [s["key"] for s in body["shares"]] == ["has_smart_board", "has_special_educator"]
    for field in ("management", "stage", "board", "medium"):
        assert sum(m["count"] for m in body[field]) == body["schools"]
    assert body["metadata"]["min_schools_for_range"] == 5


def test_school_pincode_small_and_unmapped(client):
    small = client.get("/api/schools/pincodes/110004").json()  # one school
    assert small["schools"] < 5
    assert all(not i["here"]["shown"] and i["here"]["median"] is None for i in small["indicators"])
    boundaries = {b["pincode"] for b in sp.load_boundaries()}
    unmapped = next(p["pincode"] for p in sp.load_profiles()["pincodes"] if p["pincode"] not in boundaries)
    assert client.get("/api/schools/pincodes/" + unmapped).json()["has_boundary"] is False


def test_school_pincode_errors(client, monkeypatch):
    for bad in ["999999", "abc", "11009"]:
        response = client.get("/api/schools/pincodes/" + bad)
        assert response.status_code == 404 and "No school profile" in response.json()["detail"]
    monkeypatch.setattr(sp, "load_profiles", lambda: None)
    for path in ["/api/schools/pincodes", "/api/schools/pincodes/110094"]:
        response = client.get(path)
        assert response.status_code == 503 and "missing" in response.json()["detail"]


# ---------- the built web site ----------
@pytest.fixture
def site(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<h1>map</h1>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "assets" / "app.js.gz").write_bytes(gzip.compress(b"console.log(1)"))
    (tmp_path.parent / "secret.txt").write_text("no")
    return TestClient(main.create_app(static_roots=[tmp_path]), base_url="http://localhost")


def test_static_site(site):
    index = site.get("/")
    assert index.status_code == 200 and index.text == "<h1>map</h1>"
    assert index.headers["content-type"].startswith("text/html")
    assert index.headers["cache-control"] == "no-cache"
    script = site.get("/assets/app.js", headers={"Accept-Encoding": "gzip"})
    assert script.headers["content-encoding"] == "gzip" and script.text == "console.log(1)"
    assert script.headers["content-type"].startswith("text/javascript")
    assert "immutable" in script.headers["cache-control"]
    plain = site.get("/assets/app.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.text == "console.log(1)"
    head = site.head("/index.html")
    assert head.status_code == 200 and head.headers["content-length"] == "12" and head.content == b""
    assert site.get("/missing.js").status_code == 404
    assert site.get("/..%2Fsecret.txt").status_code == 404
    assert site.get("/api/nothing").status_code == 404
    assert site.get("/api/health").status_code == 200  # API routes win over the site


def test_no_site_when_not_built(tmp_path):
    response = TestClient(main.create_app(static_roots=[tmp_path / "dist"]), base_url="http://localhost").get("/")
    assert response.status_code == 404


def test_posts_must_be_json_so_other_sites_cannot_send_them(client, monkeypatch):
    # A text/plain POST needs no CORS preflight, so any web page could send one. Refuse it.
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    called = []
    monkeypatch.setattr(air_client, "fetch_records", lambda *a: called.append(a) or [])
    body = b'{"state": "Delhi"}'
    for path in ["/api/air/refresh", "/api/localytics/advisor/chat"]:
        response = client.post(path, content=body, headers={"Content-Type": "text/plain"})
        assert response.status_code == 415
    assert called == []


def test_requests_for_other_host_names_are_refused():
    # DNS rebinding: a page on evil.example resolving to 127.0.0.1 still sends Host: evil.example.
    response = TestClient(main.app, base_url="http://evil.example").get("/api/health")
    assert response.status_code == 400
    assert TestClient(main.app, base_url="http://127.0.0.1:8766").get("/api/health").status_code == 200


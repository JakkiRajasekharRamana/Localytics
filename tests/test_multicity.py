"""An air-quality refresh for a city outside Delhi goes through the API with the right filters."""

import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

import air_client as client
from api.main import app


def test_other_city_filters_and_stations(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "test-secret")
    monkeypatch.setattr(client.shutil, "which", lambda _: "/usr/bin/curl")
    row = dict(
        station="Pune monitor",
        latitude="18.52",
        longitude="73.85",
        city="Pune",
        state="Maharashtra",
        pollutant_id="PM2.5",
        avg_value="40",
    )

    def run(args, **kwargs):
        params = parse_qs(urlparse(json.loads(kwargs["input"].split(" = ", 1)[1])).query)
        assert params["filters[state]"] == ["Maharashtra"]
        assert params["filters[city]"] == ["Pune"]
        return SimpleNamespace(returncode=0, stdout=json.dumps({"total": 1, "records": [row]}))

    monkeypatch.setattr(client.subprocess, "run", run)
    api = TestClient(app, base_url="http://localhost")
    body = api.post("/api/air/refresh", json={"state": "Maharashtra", "city": "Pune"}).json()
    assert body["counts"] == {"records": 1, "stations": 1, "skipped": 0}
    station = body["stations"][0]
    assert (station["name"], station["lat"], station["lon"]) == ("Pune monitor", 18.52, 73.85)
    # the bundled transport extract does not reach Pune
    transport = api.get("/api/transport/search?lat=18.52&lon=73.85").json()
    assert transport["covered"] is False

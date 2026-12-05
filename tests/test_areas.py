import copy
from datetime import datetime, timedelta, timezone

import areas
import clustering
import data_store
from osm_data import classify


def test_extract_categories_and_access():
    assert classify({"amenity": "school"}) == "school"
    assert classify({"healthcare": "hospital"}) == "hospital"
    assert classify({"leisure": "park", "access": "private"}) is None
    assert classify({"amenity": "charging_station", "access": "customers"}) is None
    assert classify({"shop": "mall"}) == "mall"
    assert classify({"leisure": "fitness_centre"}) == "gym"


def test_grid_and_data_integrity():
    cells, meta = data_store.dataset()
    assert meta["cell_count"] == len(cells) > 100
    assert len({c["id"] for c in cells}) == len(cells)
    assert 1300 < meta["boundary_area_km2"] < 1700
    assert meta["overlap_removed"] > 0
    assert meta["counts"]["school"] > 0
    assert all("2" in c["features"] for c in cells)


def test_scoring_directions_and_missing():
    f = dict(coverage=True, nearest_km=0, count=10)
    assert areas.service_score(f, 2) == 1
    f["nearest_km"] = 1
    assert areas.service_score(f, 2) == 0.75
    f.update(nearest_km=3, count=0)
    assert areas.service_score(f, 2) == 0
    f["coverage"] = False
    assert areas.service_score(f, 2) is None


def test_weights_constraints_and_no_imputation():
    cell = copy.deepcopy(data_store.dataset()[0][0])
    cell["features"]["2"]["park"] = dict(coverage=True, count=10, nearest_km=0, nearby=[])
    cell["features"]["2"]["hospital"] = dict(coverage=True, count=0, nearest_km=5, nearby=[])
    r = areas.evaluate(cell, {"park": 3, "hospital": 1})
    assert r["score"] == 75
    assert sum(r["contributions"].values()) == 75
    # Disabled EV never penalises a user.
    cell["features"]["2"]["ev"]["coverage"] = False
    assert areas.evaluate(cell, {"park": 3, "hospital": 1})["score"] == 75
    assert areas.evaluate(cell, {"park": 3, "ev": 1})["score"] is None
    r = areas.evaluate(cell, {"park": 1}, must={"hospital": 1})
    assert r["score"] is None and r["checks"][0]["status"] == "fail"
    cell["features"]["2"]["hospital"]["coverage"] = False
    assert (
        areas.evaluate(cell, {"park": 1}, must={"hospital": 1})["checks"][0]["status"]
        == "unverified"
    )


def test_air_age_distance_and_indicator():
    now = datetime.now(timezone.utc)
    cell = {"lat": 28.6, "lon": 77.2}
    s = dict(name="monitor", lat=28.6, lon=77.2, readings=[], pm=50, stamp=now - timedelta(hours=1))
    assert areas.nearest_air(cell, [s], now)["score"] == 0.8
    s["stamp"] = now - timedelta(hours=7)
    assert areas.nearest_air(cell, [s], now)["score"] is None
    s.update(stamp=now, lat=29.6)
    assert areas.nearest_air(cell, [s], now)["score"] is None


def test_cache_and_no_cross_city_mix(tmp_path, monkeypatch):
    import sqlite3

    db = tmp_path / "areas.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE air_cache(query TEXT PRIMARY KEY,fetched_at TEXT,payload TEXT)")
    monkeypatch.setattr(data_store, "DB", db)
    data_store.cache_air("Maharashtra", "Pune", [{"city": "Pune"}])
    assert data_store.air_records() == ([], None)
    data_store.cache_air("Delhi", "", [{"city": "Delhi"}])
    assert data_store.air_records()[0] == [{"city": "Delhi"}]


def test_cluster_is_separate_from_ranking():
    cells, _ = data_store.dataset()
    before = areas.evaluate(cells[0], {"park": 1})
    model = clustering.clustering()
    assert model["available"]
    assert len(model["labels"]) == len(cells)
    assert len(model["trials"]) >= 2
    assert model["stability_repeats"] == 5
    assert -1 <= model["stability"] <= 1
    assert areas.evaluate(cells[0], {"park": 1}) == before


def test_boundary_reference_contains_delhi_not_other_cities():
    import json

    from shapely.geometry import Point, shape
    from shapely.ops import unary_union

    features = json.loads(data_store.DB.with_name("delhi_boundary.geojson").read_text())["features"]
    boundary = unary_union([shape(f["geometry"]) for f in features])
    assert boundary.covers(Point(77.209, 28.614))
    assert not boundary.covers(Point(73.85, 18.52))
    assert not boundary.covers(Point(77.59, 12.97))


def test_pm25_indicator_direction_and_cap():
    now = datetime.now(timezone.utc)
    cell = {"lat": 28.6, "lon": 77.2}
    station = dict(name="PM monitor", lat=28.6, lon=77.2, readings=[], pm=25, stamp=now)
    assert areas.nearest_air(cell, [station], now)["score"] == 0.9
    station["pm"] = 125
    assert areas.nearest_air(cell, [station], now)["score"] == 0.5
    station["pm"] = 300
    assert areas.nearest_air(cell, [station], now)["score"] == 0
    station["stamp"] = now + timedelta(hours=1)
    assert areas.nearest_air(cell, [station], now)["score"] is None

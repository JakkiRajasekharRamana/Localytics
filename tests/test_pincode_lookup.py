import json

import pytest

import school_profiles as sp
from scripts.build_pincode_boundaries import main as build_boundaries
from scripts.build_pincode_boundaries import parse

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
HOLE = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]

KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Placemark><ExtendedData><SchemaData>
<SimpleData name="PT_ID">1</SimpleData><SimpleData name="PINCODE">110001</SimpleData></SchemaData></ExtendedData>
<Polygon><outerBoundaryIs><LinearRing><coordinates>77.0,28.0,0 77.1,28.0,0 77.1,28.1,0 77.0,28.1,0 77.0,28.0,0</coordinates></LinearRing></outerBoundaryIs>
<innerBoundaryIs><LinearRing><coordinates>77.04,28.04,0 77.06,28.04,0 77.06,28.06,0 77.04,28.06,0 77.04,28.04,0</coordinates></LinearRing></innerBoundaryIs></Polygon></Placemark>
</Document></kml>"""


def boundary(pincode, rings, bbox):
    return dict(pincode=pincode, bbox=bbox, polygons=[rings])


def test_in_polygon_with_hole():
    assert sp.in_polygon([SQUARE], 5, 5)
    assert not sp.in_polygon([SQUARE], 11, 5)
    assert not sp.in_polygon([SQUARE, HOLE], 5, 5)
    assert sp.in_polygon([SQUARE, HOLE], 2, 2)


def test_pincode_at_prefers_smaller_overlap_and_handles_misses():
    big = boundary("110001", [SQUARE], [0, 0, 10, 10])
    small = boundary("110002", [[[1, 1], [3, 1], [3, 3], [1, 3], [1, 1]]], [1, 1, 3, 3])
    assert sp.pincode_at([big, small], lat=2, lon=2) == "110002"
    assert sp.pincode_at([big, small], lat=8, lon=8) == "110001"
    assert sp.pincode_at([big, small], lat=20, lon=20) is None


def test_build_boundaries(tmp_path):
    kml = tmp_path / "a.kml"
    kml.write_text(KML, encoding="utf-8")
    parsed = parse(kml)
    assert [p["pincode"] for p in parsed] == ["110001"]
    assert len(parsed[0]["polygons"][0]) == 2  # outer ring plus one hole
    assert parsed[0]["bbox"] == [77.0, 28.0, 77.1, 28.1]
    build_boundaries([str(kml), "--output", str(tmp_path / "out")])
    data = json.loads((tmp_path / "out" / "pincode_boundaries.json").read_text(encoding="utf-8"))
    assert data["metadata"]["pincode_count"] == 1 and "India Post" in data["metadata"]["credit"]
    assert sp.pincode_at(data["pincodes"], 28.02, 77.02) == "110001"
    assert sp.pincode_at(data["pincodes"], 28.05, 77.05) is None  # inside the hole


def test_build_boundaries_rejects_entities_and_bad_input(tmp_path):
    bad = tmp_path / "b.kml"
    bad.write_text('<!DOCTYPE x [<!ENTITY e "boom">]>' + KML, encoding="utf-8")
    with pytest.raises(ValueError, match="DTD"):
        parse(bad)
    bad.write_text(KML.replace("110001", "11000"), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid pincode"):
        parse(bad)
    bad.write_text(
        KML.replace(
            "77.0,28.0,0 77.1,28.0,0 77.1,28.1,0 77.0,28.1,0 77.0,28.0,0",
            "77.0,28.0,0 77.1,28.0,0 77.1,28.1,0",
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="not closed"):
        parse(bad)


@pytest.fixture
def bundled():
    boundaries, profiles = sp.load_boundaries(), sp.load_profiles()
    if boundaries is None or profiles is None:
        pytest.skip("schools/pincode_boundaries.json or pincode_profiles.json has not been built")
    return boundaries, profiles


def test_bundled_boundaries(bundled):
    boundaries, profiles = bundled
    assert len(boundaries) == 92
    assert len({b["pincode"] for b in boundaries}) == 92
    for b in boundaries:
        west, south, east, north = b["bbox"]
        assert 76.8 < west < east < 77.4 and 28.4 < south < north < 28.9
        assert all(rings[0][0] == rings[0][-1] for rings in b["polygons"])
    school_pins = {p["pincode"] for p in profiles["pincodes"]}
    assert len(school_pins & {b["pincode"] for b in boundaries}) >= 90
    # landmarks well inside their pincode areas
    assert sp.pincode_at(boundaries, 28.6315, 77.2167) == "110001"  # Connaught Place
    assert sp.pincode_at(boundaries, 28.6562, 77.2410) == "110006"  # Red Fort
    assert sp.pincode_at(boundaries, 19.07, 72.88) is None  # Mumbai

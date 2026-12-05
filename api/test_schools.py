"""Tests for the school lookup. Run from flat-finder-localytics:  <localytics python> -m pytest integration/test_schools.py -q

Needs the Localytics checkout next to this folder (the area database and the UDISE+ profile files).
"""

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
LOCALYTICS = HERE.parents[1] / "Localytics"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(LOCALYTICS))

import schools  # noqa: E402

DB = LOCALYTICS / "data" / "areas.sqlite"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="needs the Localytics area database")

SHAHDARA = (28.6615, 77.2930)  # pincode 110032
GURUGRAM = (28.4595, 77.0266)  # outside every Delhi pincode


def test_delhi_point_gets_its_pincode_profile():
    p = schools.profile(*SHAHDARA)
    assert p["status"] == "ok" and p["pincode"] == "110032"
    assert p["schools"] == 127 and p["students"] == 69128 and p["private_pct"] == 50
    assert [i["label"] for i in p["indicators"]] == ["Pupil-teacher ratio", "Students per classroom", "Teachers with a postgraduate degree"]
    assert p["indicators"][0]["here"]["median"] == "27.2" and p["indicators"][0]["delhi"] == "28.3"
    assert p["management"][0]["label"] == "Private unaided"  # largest group first
    assert p["delhi"]["schools"] == 5556


def test_gurugram_point_has_no_delhi_profile_but_still_lists_nearby_schools():
    result = schools.lookup(DB, *GURUGRAM)
    assert result["profile"]["status"] == "outside"
    assert result["nearby"], "OpenStreetMap schools near Gurugram should be listed"


def test_nearby_are_named_sorted_deduplicated_and_within_range():
    found = schools.nearby(DB, *SHAHDARA, radius_km=2.5, limit=5)
    assert 0 < len(found) <= 5
    assert all(f["name"] and f["name"].casefold() != "unnamed" and f["km"] <= 2.5 for f in found)
    assert [f["km"] for f in found] == sorted(f["km"] for f in found)
    assert len({f["name"].casefold() for f in found}) == len(found)


def test_a_point_in_the_middle_of_nowhere_has_nothing():
    result = schools.lookup(DB, 27.0, 75.0)
    assert result["profile"]["status"] == "outside" and result["nearby"] == []

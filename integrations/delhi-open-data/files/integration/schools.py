"""School context for one point on the map: the UDISE+ profile of its pincode (Delhi only) and the nearest named schools mapped in OpenStreetMap.

Used by the data service's /api/localytics/schools. The profile is a description of the schools in a postal area, never a score or a catchment:
the source data (UDISE+ 2024-25, Ministry of Education, via OpenCity) has no school names or locations, only pincodes. The nearby list comes
from the OpenStreetMap facilities already stored in the Localytics area database, so it works in Gurugram too.
"""

import math
import sqlite3
from pathlib import Path

EARTH_KM = 6371.0088
SOURCE = "UDISE+ 2024-25 (Ministry of Education), republished by OpenCity"


def _km(lat1, lon1, lat2, lon2):
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


def nearby(database, lat, lon, radius_km=2.5, limit=5):
    """The nearest named schools within radius_km: [{name, km}], closest first. A school mapped twice under one name counts once."""
    dlat = radius_km / 111.0
    dlon = dlat / max(math.cos(math.radians(lat)), 0.2)
    with sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT f.name, i.min_lat, i.min_lon FROM facilities f JOIN facility_index i ON i.id = f.id "
            "WHERE f.category = 'school' AND i.min_lat BETWEEN ? AND ? AND i.min_lon BETWEEN ? AND ?",
            (lat - dlat, lat + dlat, lon - dlon, lon + dlon),
        ).fetchall()
    best = {}
    for name, la, lo in rows:
        name = (name or "").strip()
        if not name or name.casefold() == "unnamed":
            continue
        km = _km(lat, lon, la, lo)
        if km <= radius_km and km < best.get(name.casefold(), (None, math.inf))[1]:
            best[name.casefold()] = (name, km)
    ordered = sorted(best.values(), key=lambda p: p[1])[:limit]
    return [dict(name=name, km=round(km, 2)) for name, km in ordered]


def profile(lat, lon):
    """The pincode's school profile: {status, pincode, ...}. status is ok, outside (not in a Delhi pincode), no_schools or missing."""
    try:
        import school_profiles as sp
    except ImportError:
        return dict(status="missing")
    boundaries, data = sp.load_boundaries(), sp.load_profiles()
    if boundaries is None or data is None:
        return dict(status="missing")
    pincode = sp.pincode_at(boundaries, lat, lon)
    if pincode is None:
        return dict(status="outside")
    row = sp.find_pincode(data, pincode)
    if row is None:
        return dict(status="no_schools", pincode=pincode)
    here, delhi = sp.view(row), sp.view(data["delhi"])

    def mix(items):
        return [dict(label=i["label"], pct=round(i["pct"]), count=i["count"]) for i in sorted(items, key=lambda i: -i["count"])]

    indicators = []
    for key, label, unit, _ in sp.INDICATORS[:3]:  # staffing and crowding: the three that read at a glance
        h, d = here["indicators"][key]["text"], delhi["indicators"][key]["text"]
        indicators.append(dict(label=label, unit=unit, here=h and dict(median=h["median"], range=h["range"]), delhi=d and d["median"]))
    return dict(
        status="ok",
        pincode=pincode,
        schools=here["schools"],
        students=here["students"],
        teachers=here["teachers"],
        private_pct=round(here["private_pct"]),
        management=mix(here["management"]),
        stage=mix(here["stage"]),
        medium=mix(here["medium"]),
        indicators=indicators,
        delhi=dict(schools=delhi["schools"], private_pct=round(delhi["private_pct"])),
        min_schools_for_range=data["metadata"]["min_schools_for_range"],
    )


def lookup(database, lat, lon):
    """Everything the map shows about schools at a point."""
    return dict(profile=profile(lat, lon), nearby=nearby(database, lat, lon), source=SOURCE)

"""Shape cached data.gov.in air-quality readings for the API (what the old Folium air map plotted)."""

import os

from observations import group_monitors, severity

MAX_FILTER_LENGTH = 100
READING_FIELDS = ("pollutant_id", "avg_value", "min_value", "max_value", "last_update")
PLACEHOLDER_KEYS = {"", "YOUR_API_KEY_HERE"}  # .env.example ships the placeholder


def clean(text):
    """Collapse whitespace, as air_client does before it queries the API."""
    return " ".join(str(text or "").split())


def validate(state, city):
    """(state, city) cleaned, or ValueError with the message the old /air-quality form showed."""
    state, city = clean(state), clean(city)
    if not state or len(state) > MAX_FILTER_LENGTH or len(city) > MAX_FILTER_LENGTH:
        raise ValueError("Enter a state, and keep each filter under 100 characters.")
    return state, city


def api_key_configured():
    return os.environ.get("DATA_GOV_API_KEY", "").strip() not in PLACEHOLDER_KEYS


def band(pm25):
    """Indicative display band (config.PM25_BANDS, not official AQI): {label, color}."""
    found = severity(pm25)
    return dict(label=found["label"], color=found["color"])


def stations_payload(state, city, fetched_at, records):
    """Readings grouped into monitoring stations with coordinates and a PM2.5 band."""
    grouped, skipped = group_monitors(records)
    stations = [
        dict(
            name=g["name"],
            lat=g["lat"],
            lon=g["lon"],
            pm25=g["pm"],
            updated=g["stamp"].isoformat() if g["stamp"] else None,
            band=band(g["pm"]),
            readings=[
                {k: (str(r[k]) if r.get(k) is not None else None) for k in READING_FIELDS}
                for r in g["readings"]
            ],
        )
        for g in grouped
    ]
    return dict(
        state=state,
        city=city,
        fetched_at=fetched_at,
        counts=dict(records=len(records), stations=len(stations), skipped=skipped),
        stations=stations,
    )

"""Local transport search over the bundled OpenStreetMap extract (connectivity/)."""

from config import TRANSPORT_CATEGORIES
from connectivity.nearest import nearest
from transport_data import load_transport


def search_transport(lat, lon, radius, limit):
    """Nearest bus stops, metro stations and airport terminals within radius km, closest first.

    Raises OSError when connectivity/transport_locations.csv is missing or unreadable."""
    rows = load_transport()
    return {
        category: nearest(lat, lon, category, limit=limit, radius_km=radius, rows=rows)
        for category in TRANSPORT_CATEGORIES
    }

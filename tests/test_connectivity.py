from connectivity.nearest import distance_km
from transport import search_transport


def test_distance():
    assert distance_km(28, 77, 28, 77) == 0
    assert 110 < distance_km(0, 0, 1, 0) < 112


def test_search_sorted_and_radius():
    results = search_transport(28.6139, 77.2090, 5, 5)
    for places in results.values():
        distances = [p["distance_km"] for p in places]
        assert distances == sorted(distances)
        assert len(places) <= 5
        assert all(d <= 5 for d in distances)
    assert results["bus_stop"]
    assert results["metro_station"]

"""Transport data is optional for everything but the transport search."""

import pytest

from transport_data import load_transport, source_bounds


def test_missing_transport_file(tmp_path):
    missing = tmp_path / "transport_locations.csv"
    assert load_transport(missing, optional=True) == []
    with pytest.raises(OSError):
        load_transport(missing)


def test_invalid_transport_metadata(tmp_path):
    metadata = tmp_path / "metadata.json"
    metadata.write_text("{invalid", encoding="utf-8")
    assert source_bounds(metadata) == []
    metadata.write_text('{"source_header_bounds": [{"bounds": [78, 28, 77, 29]}]}', encoding="utf-8")
    assert source_bounds(metadata) == []  # west must be less than east
    assert source_bounds(tmp_path / "absent.json") == []


def test_bundled_transport_data():
    assert len(load_transport()) > 1000
    assert source_bounds()

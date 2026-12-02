"""Reverse geocoding provider tests (network calls are fully mocked)."""

from __future__ import annotations

import io
from urllib.error import HTTPError, URLError

import pytest

from metaclean_gui import geocoding


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self, _limit=None):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _payload():
    return (
        b'{"display_name":"1 Example Street, Testville, Testland",'
        b'"address":{"house_number":"1","road":"Example Street","city":"Testville",'
        b'"state":"Test Region","country":"Testland","postcode":"12345"}}'
    )


@pytest.fixture(autouse=True)
def _reset_geocoder(monkeypatch):
    geocoding.clear_cache()
    monkeypatch.setattr(geocoding, "_last_request_at", 0.0)
    monkeypatch.setattr(geocoding, "_MIN_INTERVAL_SECONDS", 0.0)


def test_reverse_geocode_success(monkeypatch):
    monkeypatch.setattr(geocoding, "urlopen", lambda *a, **k: _FakeResponse(_payload()))
    result = geocoding.reverse_geocode(37.7749, -122.4194)
    assert "Testville" in result.display_name
    assert result.city == "Testville"
    assert result.region == "Test Region"
    assert result.country == "Testland"
    assert result.precision.startswith("Street-level")


def test_reverse_geocode_city_precision(monkeypatch):
    payload = b'{"display_name":"Testville, Testland","address":{"city":"Testville","country":"Testland"}}'
    monkeypatch.setattr(geocoding, "urlopen", lambda *a, **k: _FakeResponse(payload))
    result = geocoding.reverse_geocode(10.0, 20.0)
    assert result.precision.startswith("City / town")


def test_reverse_geocode_invalid_coordinates():
    with pytest.raises(geocoding.GeocodeError):
        geocoding.reverse_geocode(91.0, 0.0)
    with pytest.raises(geocoding.GeocodeError):
        geocoding.reverse_geocode(0.0, 181.0)
    with pytest.raises(geocoding.GeocodeError):
        geocoding.reverse_geocode(0.0, 0.0)


def test_reverse_geocode_no_internet(monkeypatch):
    def fail(*args, **kwargs):
        raise URLError("network is unreachable")

    monkeypatch.setattr(geocoding, "urlopen", fail)
    with pytest.raises(geocoding.GeocodeError, match="internet connection"):
        geocoding.reverse_geocode(1.0, 2.0)


def test_reverse_geocode_http_error(monkeypatch):
    def fail(*args, **kwargs):
        raise HTTPError("https://example.invalid", 429, "Too Many Requests", {}, io.BytesIO(b""))

    monkeypatch.setattr(geocoding, "urlopen", fail)
    with pytest.raises(geocoding.GeocodeError, match="HTTP 429"):
        geocoding.reverse_geocode(1.0, 2.0)


def test_reverse_geocode_unreadable_response(monkeypatch):
    monkeypatch.setattr(geocoding, "urlopen", lambda *a, **k: _FakeResponse(b"not-json"))
    with pytest.raises(geocoding.GeocodeError):
        geocoding.reverse_geocode(1.0, 2.0)


def test_reverse_geocode_cache(monkeypatch):
    calls = {"count": 0}

    def fake(*args, **kwargs):
        calls["count"] += 1
        return _FakeResponse(_payload())

    monkeypatch.setattr(geocoding, "urlopen", fake)
    first = geocoding.reverse_geocode(12.3456, 65.4321)
    second = geocoding.reverse_geocode(12.3456, 65.4321)
    assert first == second
    assert calls["count"] == 1

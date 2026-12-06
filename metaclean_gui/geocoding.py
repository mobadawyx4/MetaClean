"""Optional, explicitly user-initiated reverse geocoding.

MetaClean does not contact any network service automatically.  This module is
only called after the user has (a) enabled reverse geocoding in Settings and
(b) confirmed the individual lookup in the Scanner page.

Provider: OpenStreetMap Nominatim public reverse endpoint.
Policy notes:
- a descriptive User-Agent is sent;
- requests are serialised and throttled to at least one second apart;
- a short timeout is used;
- only latitude/longitude are sent.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import threading
import time
from typing import Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "MetaClean/2.0.4 (local metadata privacy application; reverse geocoding opt-in)"
REQUEST_TIMEOUT_SECONDS = 8.0
_MIN_INTERVAL_SECONDS = 1.1

_lock = threading.Lock()
_last_request_at = 0.0
_cache: Dict[tuple[int, int], "GeocodeResult"] = {}


class GeocodeError(RuntimeError):
    """A user-presentable reverse geocoding failure."""


@dataclass(frozen=True)
class GeocodeResult:
    display_name: str
    city: str
    region: str
    country: str
    postcode: str
    precision: str
    precision_detail: str


def _request_payload(lat: float, lon: float, timeout: Optional[float] = None) -> dict:
    params = urlencode(
        {
            "format": "jsonv2",
            "lat": f"{lat:.7f}",
            "lon": f"{lon:.7f}",
            "zoom": "18",
            "addressdetails": "1",
            "accept-language": "en",
        }
    )
    request = Request(
        f"{NOMINATIM_ENDPOINT}?{params}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urlopen(request, timeout=timeout or REQUEST_TIMEOUT_SECONDS) as response:
        raw = response.read(256 * 1024)
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise GeocodeError("The location service returned an unreadable response.") from exc


def _precision(address: dict) -> tuple[str, str]:
    if address.get("house_number") and address.get("road"):
        return (
            "Street-level (provider-reported)",
            "The provider reports a house number and street. Treat this as approximate; it may be wrong.",
        )
    if address.get("road") or address.get("neighbourhood") or address.get("suburb"):
        return (
            "Street / neighbourhood (approximate)",
            "The provider resolved a street or neighbourhood, not a verified exact address.",
        )
    if any(address.get(key) for key in ("city", "town", "village", "municipality")):
        return (
            "City / town (approximate)",
            "The provider resolved a city or town, not a precise address.",
        )
    if any(address.get(key) for key in ("county", "state", "region")):
        return (
            "Region (approximate)",
            "The provider resolved a region, not a precise address.",
        )
    if address.get("country"):
        return (
            "Country only (approximate)",
            "Only a country-level result was available.",
        )
    return ("Approximate result", "The provider did not return a precise address.")


def reverse_geocode(lat: float, lon: float, *, timeout: Optional[float] = None) -> GeocodeResult:
    """Resolve coordinates to a readable location.

    Raises :class:`GeocodeError` for invalid coordinates, no connection,
    provider errors, timeouts or unusable responses.
    """
    global _last_request_at
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError) as exc:
        raise GeocodeError("Coordinates are not valid numbers.") from exc
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        raise GeocodeError("Coordinates are outside the valid latitude/longitude range.")
    if lat_f == 0.0 and lon_f == 0.0:
        raise GeocodeError("0,0 is not a trustworthy location fix and was not looked up.")

    cache_key = (round(lat_f * 10000), round(lon_f * 10000))
    cached = _cache.get(cache_key)
    if cached is not None:
        return cached

    # Serialise requests and respect the provider's rate limit.  This runs in a
    # worker thread, never on the GUI thread.
    with _lock:
        wait = _MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        try:
            payload = _request_payload(lat_f, lon_f, timeout=timeout)
        except HTTPError as exc:
            raise GeocodeError(
                f"The location service returned HTTP {exc.code}. Try again later."
            ) from exc
        except URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise GeocodeError(
                f"Could not reach the location service ({reason}). Check your internet connection."
            ) from exc
        except TimeoutError as exc:
            raise GeocodeError("The location lookup timed out. Try again later.") from exc
        except OSError as exc:
            raise GeocodeError(f"The location lookup failed: {exc}.") from exc
        finally:
            _last_request_at = time.monotonic()

    if not isinstance(payload, dict):
        raise GeocodeError("The location service returned an unexpected response.")
    if payload.get("error"):
        raise GeocodeError(str(payload.get("error")))

    address = payload.get("address")
    if not isinstance(address, dict):
        address = {}
    display_name = str(payload.get("display_name") or "").strip()
    city = str(
        address.get("city")
        or address.get("town")
        or address.get("village")
        or address.get("municipality")
        or ""
    ).strip()
    region = str(
        address.get("state") or address.get("county") or address.get("region") or ""
    ).strip()
    country = str(address.get("country") or "").strip()
    postcode = str(address.get("postcode") or "").strip()

    if not display_name and not any((city, region, country)):
        raise GeocodeError("The location service did not return a readable place name.")

    precision, precision_detail = _precision(address)
    result = GeocodeResult(
        display_name=display_name,
        city=city,
        region=region,
        country=country,
        postcode=postcode,
        precision=precision,
        precision_detail=precision_detail,
    )
    if len(_cache) > 128:
        _cache.clear()
    _cache[cache_key] = result
    return result


def clear_cache() -> None:
    """Clear the in-memory lookup cache (used by tests)."""
    _cache.clear()

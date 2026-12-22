"""Single-call OSRM routing client with response caching."""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache

from routing.services.calls import record_call
from routing.services.geo import meters_to_miles
from routing.services.http import ExternalServiceError, get_json


class RoutingError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def fetch_route(start_lat: float, start_lon: float, finish_lat: float, finish_lon: float) -> dict:
    cache_key = (
        f"osrm:{start_lat:.5f}_{start_lon:.5f}_{finish_lat:.5f}_{finish_lon:.5f}"
    )
    cached = cache.get(cache_key)
    if cached:
        return cached

    record_call("routing")
    coords = f"{start_lon:.6f},{start_lat:.6f};{finish_lon:.6f},{finish_lat:.6f}"
    url = f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coords}"
    payload = get_json(
        url,
        {
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
        },
    )
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RoutingError(
            payload.get("message") or "OSRM could not find a driving route between those locations.",
            status_code=422,
        )

    route = payload["routes"][0]
    geometry = route.get("geometry") or {}
    coordinates = geometry.get("coordinates") or []
    if len(coordinates) < 2:
        raise RoutingError("OSRM returned an empty route geometry.", status_code=502)

    result = {
        "distance_miles": meters_to_miles(float(route["distance"])),
        "duration_seconds": float(route.get("duration") or 0.0),
        "geojson": {
            "type": "LineString",
            "coordinates": coordinates,
        },
        "coordinates_latlon": [(lat, lon) for lon, lat in coordinates],
    }
    cache.set(cache_key, result)
    return result

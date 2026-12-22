"""US location validation using a bundled state polygon GeoJSON file."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from django.conf import settings

from routing.services.geo import haversine_miles

STATE_NAME_TO_ABBR = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "district of columbia": "DC",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "puerto rico": "PR",
}

US_STATE_ABBRS = set(STATE_NAME_TO_ABBR.values())


def normalize_state(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    upper = raw.upper()
    if upper in US_STATE_ABBRS:
        return upper
    return STATE_NAME_TO_ABBR.get(raw.lower())


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-16) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _point_in_polygon(lon: float, lat: float, polygon: list[list[list[float]]]) -> bool:
    if not polygon:
        return False
    if not _point_in_ring(lon, lat, polygon[0]):
        return False
    for hole in polygon[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def _iter_polygons(geometry: dict[str, Any]):
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        yield coords
    elif gtype == "MultiPolygon":
        yield from coords


@lru_cache(maxsize=1)
def _state_polygons() -> list[tuple[str, list]]:
    payload = json.loads(settings.US_STATES_PATH.read_text(encoding="utf-8"))
    polygons = []
    for feature in payload.get("features", []):
        name = (feature.get("properties") or {}).get("name") or ""
        geometry = feature.get("geometry") or {}
        polygons.append((name, list(_iter_polygons(geometry))))
    return polygons


def _candidate_lons(lon: float, lat: float) -> list[float]:
    values = [lon]
    # Alaska GeoJSON stores some western longitudes unwrapped past -180.
    if lat >= 50 and lon > 0:
        values.append(lon - 360.0)
    if lon < -180:
        values.append(lon + 360.0)
    return values


def locate_us_state(lat: float, lon: float) -> str | None:
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        # Allow unwrapped Alaska longitudes such as -188.
        if not (50.0 <= lat <= 72.0 and -190.0 <= lon <= -129.0):
            return None
    for candidate_lon in _candidate_lons(lon, lat):
        for name, polygons in _state_polygons():
            for polygon in polygons:
                if _point_in_polygon(candidate_lon, lat, polygon):
                    return name
    # Simplified coastlines can exclude a few waterfront city points such as
    # downtown Honolulu. Accept points that sit just outside a state polygon.
    return _nearest_state_within(lat, lon, miles=8.0)


def _nearest_state_within(lat: float, lon: float, miles: float) -> str | None:
    best_name = None
    best_dist = miles
    for name, polygons in _state_polygons():
        for polygon in polygons:
            ring = polygon[0] if polygon else []
            for vertex_lon, vertex_lat in ring:
                dist = haversine_miles(lat, lon, vertex_lat, vertex_lon)
                if dist < best_dist:
                    best_dist = dist
                    best_name = name
    return best_name


def is_within_usa(lat: float, lon: float) -> bool:
    return locate_us_state(lat, lon) is not None

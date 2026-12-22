"""Geographic helpers used by routing, corridor search, and US validation."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def meters_to_miles(meters: float) -> float:
    return meters / 1609.344


def cumulative_miles(coords_latlon: Sequence[tuple[float, float]]) -> list[float]:
    miles = [0.0]
    for i in range(1, len(coords_latlon)):
        lat1, lon1 = coords_latlon[i - 1]
        lat2, lon2 = coords_latlon[i]
        miles.append(miles[-1] + haversine_miles(lat1, lon1, lat2, lon2))
    return miles


def _point_to_segment_miles(
    lat: float,
    lon: float,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> tuple[float, float]:
    """Return (distance_miles, fraction_along_segment) using local equirectangular projection."""
    lat_mid = math.radians((lat1 + lat2 + lat) / 3.0)
    kx = math.cos(lat_mid) * 69.172
    ky = 69.172
    x = (lon - lon1) * kx
    y = (lat - lat1) * ky
    dx = (lon2 - lon1) * kx
    dy = (lat2 - lat1) * ky
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-12:
        return math.hypot(x, y), 0.0
    t = max(0.0, min(1.0, (x * dx + y * dy) / length_sq))
    proj_x = t * dx
    proj_y = t * dy
    return math.hypot(x - proj_x, y - proj_y), t


def project_to_polyline(
    lat: float,
    lon: float,
    coords_latlon: Sequence[tuple[float, float]],
    cum_miles: Sequence[float],
    segment_hint: Iterable[int] | None = None,
) -> tuple[float, float]:
    """Return (distance_to_route_miles, mile_marker)."""
    best_dist = float("inf")
    best_mile = 0.0
    if len(coords_latlon) < 2:
        if coords_latlon:
            return haversine_miles(lat, lon, coords_latlon[0][0], coords_latlon[0][1]), 0.0
        return best_dist, best_mile

    indices = segment_hint if segment_hint is not None else range(len(coords_latlon) - 1)
    for i in indices:
        if i < 0 or i >= len(coords_latlon) - 1:
            continue
        lat1, lon1 = coords_latlon[i]
        lat2, lon2 = coords_latlon[i + 1]
        dist, t = _point_to_segment_miles(lat, lon, lat1, lon1, lat2, lon2)
        if dist < best_dist:
            best_dist = dist
            best_mile = cum_miles[i] + t * (cum_miles[i + 1] - cum_miles[i])
    return best_dist, best_mile


def bounding_box(
    coords_latlon: Sequence[tuple[float, float]], pad_miles: float
) -> tuple[float, float, float, float]:
    lats = [p[0] for p in coords_latlon]
    lons = [p[1] for p in coords_latlon]
    pad_lat = pad_miles / 69.0
    mid_lat = (min(lats) + max(lats)) / 2.0
    pad_lon = pad_miles / max(0.2, 69.0 * math.cos(math.radians(mid_lat)))
    return min(lats) - pad_lat, max(lats) + pad_lat, min(lons) - pad_lon, max(lons) + pad_lon

"""Resolve human-readable US locations with a local index and Nominatim fallback."""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from functools import lru_cache

from django.conf import settings
from django.core.cache import cache

from routing.services.calls import record_call
from routing.services.http import ExternalServiceError, get_json
from routing.services.usa import is_within_usa, normalize_state

PLACE_SUFFIX = re.compile(
    r"\s+(city and borough|city|town|village|borough|municipality|cdp)$",
    re.I,
)
COORD_PAIR = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*[, ]\s*([+-]?\d+(?:\.\d+)?)\s*$"
)


class LocationError(ValueError):
    pass


@dataclass(frozen=True)
class ResolvedLocation:
    query: str
    label: str
    lat: float
    lon: float
    source: str


def normalize_city(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.replace("&", " and ")
    s = s.replace(".", " ").replace("'", "").replace("'", "").replace("`", "")
    s = s.replace("-", " ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = PLACE_SUFFIX.sub("", s).strip()
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bsainte\b", "ste", s)
    s = re.sub(r"\bmc\s+", "mc", s)
    s = re.sub(r"\bmac\s+", "mac", s)
    s = re.sub(r"\s+", "", s)
    return s


@lru_cache(maxsize=1)
def _place_index() -> dict[str, dict]:
    with gzip.open(settings.US_PLACES_PATH, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def _parse_coordinate_payload(value) -> tuple[float, float] | None:
    if isinstance(value, dict):
        lat = value.get("lat", value.get("latitude"))
        lon = value.get("lon", value.get("lng", value.get("longitude")))
        if lat is None or lon is None:
            raise LocationError("Coordinate objects must include lat and lon.")
        try:
            return float(lat), float(lon)
        except (TypeError, ValueError) as exc:
            raise LocationError("Latitude and longitude must be numbers.") from exc
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise LocationError("Coordinate arrays must be [lat, lon].")
        try:
            return float(value[0]), float(value[1])
        except (TypeError, ValueError) as exc:
            raise LocationError("Latitude and longitude must be numbers.") from exc
    if isinstance(value, str):
        match = COORD_PAIR.match(value)
        if match:
            return float(match.group(1)), float(match.group(2))
    return None


def _lookup_local(query: str) -> ResolvedLocation | None:
    text = query.strip()
    if "," not in text:
        return None
    city_part, state_part = text.rsplit(",", 1)
    state = normalize_state(state_part)
    if not state:
        return None
    key = f"{normalize_city(city_part)}|{state}"
    place = _place_index().get(key)
    if not place:
        return None
    return ResolvedLocation(
        query=query,
        label=f"{place.get('name') or city_part.strip()}, {state}",
        lat=float(place["lat"]),
        lon=float(place["lon"]),
        source="local_index",
    )


def _nominatim(query: str) -> ResolvedLocation:
    cache_key = "nominatim:" + query.strip().lower().replace(" ", "_")
    cached = cache.get(cache_key)
    if cached:
        return ResolvedLocation(**cached)

    record_call("geocoding")
    results = get_json(
        f"{settings.NOMINATIM_BASE_URL.rstrip('/')}/search",
        {
            "q": query,
            "format": "json",
            "addressdetails": 1,
            "limit": 1,
            "countrycodes": "us",
        },
    )
    if not results:
        raise LocationError(f"Could not geocode location '{query}' inside the USA.")
    hit = results[0]
    country = ((hit.get("address") or {}).get("country_code") or "").lower()
    if country and country != "us":
        raise LocationError(f"Location '{query}' is outside the USA.")
    resolved = ResolvedLocation(
        query=query,
        label=hit.get("display_name") or query,
        lat=float(hit["lat"]),
        lon=float(hit["lon"]),
        source="nominatim",
    )
    cache.set(
        cache_key,
        {
            "query": resolved.query,
            "label": resolved.label,
            "lat": resolved.lat,
            "lon": resolved.lon,
            "source": resolved.source,
        },
    )
    return resolved


def resolve_location(value, field_name: str) -> ResolvedLocation:
    if value is None or value == "":
        raise LocationError(f"{field_name} is required.")

    coords = _parse_coordinate_payload(value)
    if coords is not None:
        lat, lon = coords
        if not is_within_usa(lat, lon):
            raise LocationError(
                f"{field_name} coordinates ({lat}, {lon}) are outside the USA."
            )
        return ResolvedLocation(
            query=str(value),
            label=f"{lat:.5f}, {lon:.5f}",
            lat=lat,
            lon=lon,
            source="coordinates",
        )

    if not isinstance(value, str):
        raise LocationError(
            f"{field_name} must be a US place name, [lat, lon], or {{lat, lon}}."
        )

    cache_key = "geocode:" + value.strip().lower().replace(" ", "_")
    cached = cache.get(cache_key)
    if cached:
        resolved = ResolvedLocation(**cached)
    else:
        resolved = _lookup_local(value)
        if resolved is None:
            try:
                resolved = _nominatim(value)
            except ExternalServiceError:
                raise
        cache.set(
            cache_key,
            {
                "query": resolved.query,
                "label": resolved.label,
                "lat": resolved.lat,
                "lon": resolved.lon,
                "source": resolved.source,
            },
        )

    if not is_within_usa(resolved.lat, resolved.lon):
        raise LocationError(f"{field_name} '{value}' is outside the USA.")
    return resolved

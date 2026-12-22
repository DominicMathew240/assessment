"""In-memory fuel station index loaded once from the offline geocoded dataset."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable

from django.conf import settings

from routing.services.geo import bounding_box, cumulative_miles, project_to_polyline

GRID_DEGREES = 0.25


@dataclass(frozen=True)
class Station:
    id: str
    name: str
    address: str
    city: str
    state: str
    rack_id: str
    price: float
    lat: float
    lon: float


class StationIndex:
    def __init__(self, stations: list[Station]):
        self.stations = stations
        self._grid: dict[tuple[int, int], list[int]] = {}
        for idx, station in enumerate(stations):
            key = self._cell(station.lat, station.lon)
            self._grid.setdefault(key, []).append(idx)

    @staticmethod
    def _cell(lat: float, lon: float) -> tuple[int, int]:
        return (math.floor(lat / GRID_DEGREES), math.floor(lon / GRID_DEGREES))

    def nearby_indices(self, min_lat: float, max_lat: float, min_lon: float, max_lon: float) -> Iterable[int]:
        lat_start = math.floor(min_lat / GRID_DEGREES)
        lat_end = math.floor(max_lat / GRID_DEGREES)
        lon_start = math.floor(min_lon / GRID_DEGREES)
        lon_end = math.floor(max_lon / GRID_DEGREES)
        seen: set[int] = set()
        for lat_i in range(lat_start, lat_end + 1):
            for lon_i in range(lon_start, lon_end + 1):
                for idx in self._grid.get((lat_i, lon_i), ()):
                    if idx not in seen:
                        seen.add(idx)
                        yield idx

    def stations_along_route(
        self,
        coords_latlon: list[tuple[float, float]],
        corridor_miles: float | None = None,
        route_distance_miles: float | None = None,
    ) -> list[dict]:
        if len(coords_latlon) < 2:
            return []
        corridor = corridor_miles if corridor_miles is not None else settings.ROUTE_CORRIDOR_MILES
        cum = cumulative_miles(coords_latlon)
        min_lat, max_lat, min_lon, max_lon = bounding_box(coords_latlon, corridor + 2.0)

        # Sample route vertices so each candidate only projects onto nearby segments.
        sample_step = max(1, len(coords_latlon) // 400)
        sampled = list(range(0, len(coords_latlon), sample_step))
        if sampled[-1] != len(coords_latlon) - 1:
            sampled.append(len(coords_latlon) - 1)

        geom_miles = cum[-1] or 1.0
        scale = (route_distance_miles / geom_miles) if route_distance_miles else 1.0
        dest_miles = route_distance_miles if route_distance_miles else geom_miles

        candidates: list[dict] = []
        for idx in self.nearby_indices(min_lat, max_lat, min_lon, max_lon):
            station = self.stations[idx]
            if not (min_lat <= station.lat <= max_lat and min_lon <= station.lon <= max_lon):
                continue
            nearest_sample = min(
                sampled,
                key=lambda i: (coords_latlon[i][0] - station.lat) ** 2
                + (coords_latlon[i][1] - station.lon) ** 2,
            )
            window_start = max(0, nearest_sample - sample_step - 2)
            window_end = min(len(coords_latlon) - 1, nearest_sample + sample_step + 2)
            dist, mile = project_to_polyline(
                station.lat,
                station.lon,
                coords_latlon,
                cum,
                segment_hint=range(window_start, window_end),
            )
            scaled_mile = mile * scale
            if dist <= corridor and 0.5 < scaled_mile < dest_miles - 0.5:
                candidates.append(
                    {
                        "id": station.id,
                        "name": station.name,
                        "address": station.address,
                        "city": station.city,
                        "state": station.state,
                        "lat": station.lat,
                        "lon": station.lon,
                        "price": station.price,
                        "mile_marker": round(scaled_mile, 2),
                        "distance_from_route_miles": round(dist, 2),
                    }
                )

        candidates.sort(key=lambda item: (item["mile_marker"], item["price"]))
        return _dedupe_nearby(candidates)


def _dedupe_nearby(stations: list[dict], mile_tol: float = 0.4) -> list[dict]:
    """Keep the cheapest station when several geocode to nearly the same mile marker."""
    kept: list[dict] = []
    for station in stations:
        if kept and abs(station["mile_marker"] - kept[-1]["mile_marker"]) <= mile_tol:
            if station["price"] < kept[-1]["price"]:
                kept[-1] = station
            continue
        kept.append(station)
    return kept


@lru_cache(maxsize=1)
def get_station_index() -> StationIndex:
    payload = json.loads(settings.STATIONS_PATH.read_text(encoding="utf-8"))
    stations = [
        Station(
            id=str(item["id"]),
            name=item["name"],
            address=item["address"],
            city=item["city"],
            state=item["state"],
            rack_id=str(item.get("rack_id") or ""),
            price=float(item["price"]),
            lat=float(item["lat"]),
            lon=float(item["lon"]),
        )
        for item in payload
    ]
    return StationIndex(stations)

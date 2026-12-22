"""End-to-end route planning: geocode, route once, then optimize fuel stops."""

from __future__ import annotations

from urllib.parse import urlencode

from django.conf import settings

from routing.services.calls import get_call_counter, reset_call_counter
from routing.services.geocode import LocationError, resolve_location
from routing.services.optimizer import InfeasibleRouteError, plan_fuel_stops
from routing.services.osrm import RoutingError, fetch_route
from routing.services.stations import get_station_index


class PlanningError(Exception):
    def __init__(self, message: str, status_code: int = 400, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details or {"detail": message}


def plan_route(start, finish, request=None) -> dict:
    reset_call_counter()
    try:
        start_loc = resolve_location(start, "start")
        finish_loc = resolve_location(finish, "finish")
    except LocationError as exc:
        raise PlanningError(str(exc), status_code=400, details={"detail": str(exc)}) from exc

    try:
        route = fetch_route(start_loc.lat, start_loc.lon, finish_loc.lat, finish_loc.lon)
    except RoutingError as exc:
        raise PlanningError(str(exc), status_code=exc.status_code) from exc

    coords = route["coordinates_latlon"]
    stations = get_station_index().stations_along_route(
        coords, route_distance_miles=route["distance_miles"]
    )
    try:
        plan = plan_fuel_stops(stations, route["distance_miles"])
    except InfeasibleRouteError as exc:
        raise PlanningError(str(exc), status_code=422) from exc

    query = {}
    if isinstance(start, str):
        query["start"] = start
    else:
        query["start"] = f"{start_loc.lat},{start_loc.lon}"
    if isinstance(finish, str):
        query["finish"] = finish
    else:
        query["finish"] = f"{finish_loc.lat},{finish_loc.lon}"
    map_path = f"/api/route/map/?{urlencode(query)}"
    map_url = request.build_absolute_uri(map_path) if request is not None else map_path

    calls = get_call_counter()
    return {
        "start": {
            "query": start_loc.query,
            "label": start_loc.label,
            "lat": start_loc.lat,
            "lon": start_loc.lon,
            "source": start_loc.source,
        },
        "finish": {
            "query": finish_loc.query,
            "label": finish_loc.label,
            "lat": finish_loc.lat,
            "lon": finish_loc.lon,
            "source": finish_loc.source,
        },
        "route": {
            "distance_miles": round(route["distance_miles"], 2),
            "duration_minutes": round(route["duration_seconds"] / 60.0, 1),
            "geometry": route["geojson"],
        },
        "fuel_stops": plan["stops"],
        "totals": {
            "distance_miles": plan["total_distance_miles"],
            "gallons_used": plan["total_gallons_used"],
            "money_spent": plan["total_money_spent"],
            "fuel_stops": len(plan["stops"]),
        },
        "vehicle": {
            "range_miles": settings.VEHICLE_RANGE_MILES,
            "mpg": settings.VEHICLE_MPG,
            "tank_gallons": settings.VEHICLE_TANK_GALLONS,
            "starting_tank_gallons": plan["starting_tank_gallons"],
            "starting_tank_assumption": plan["starting_tank_assumption"],
        },
        "map_url": map_url,
        "metadata": {
            "corridor_miles": settings.ROUTE_CORRIDOR_MILES,
            "candidate_stations": len(stations),
            "external_api_calls": calls,
            "station_index_size": len(get_station_index().stations),
        },
    }

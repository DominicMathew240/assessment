"""Cost-optimal fuel stop planning for a fixed route.

Vehicle assumptions
-------------------
* Tank capacity is 50 gallons / 500 miles.
* Efficiency is 10 miles per gallon.
* The vehicle starts with a full tank.

Algorithm
---------
The classic optimal refuelling policy is used once the vehicle is at a station:

* If a cheaper station is reachable on a full tank, buy only enough fuel to
  reach the nearest cheaper station.
* Otherwise fill the tank and drive to the cheapest station within range
  (or to the destination if it is reachable).

The origin is not a fuel station, so every station reachable on the initial
tank is evaluated as a candidate first stop. The cheapest feasible plan wins.
"""

from __future__ import annotations

from django.conf import settings


class InfeasibleRouteError(Exception):
    pass


def plan_fuel_stops(
    stations: list[dict],
    total_distance_miles: float,
    range_miles: float | None = None,
    mpg: float | None = None,
    start_fuel_miles: float | None = None,
) -> dict:
    tank = float(range_miles if range_miles is not None else settings.VEHICLE_RANGE_MILES)
    efficiency = float(mpg if mpg is not None else settings.VEHICLE_MPG)
    start_fuel = float(start_fuel_miles if start_fuel_miles is not None else tank)
    dest = float(total_distance_miles)

    ordered = sorted(
        [station for station in stations if 0.0 < station["mile_marker"] < dest],
        key=lambda item: item["mile_marker"],
    )

    if dest <= start_fuel + 1e-9:
        return _result([], dest, efficiency, start_fuel)

    first_leg = [idx for idx, station in enumerate(ordered) if station["mile_marker"] <= start_fuel + 1e-9]
    if not first_leg:
        raise InfeasibleRouteError(
            "No fuel station is reachable on the initial tank. "
            f"The vehicle can travel {start_fuel:.0f} miles before refuelling."
        )

    best_plan = None
    for first_idx in first_leg:
        arrival_fuel = start_fuel - ordered[first_idx]["mile_marker"]
        try:
            stops, cost = _greedy_from_station(
                ordered, first_idx, arrival_fuel, dest, tank, efficiency
            )
        except InfeasibleRouteError:
            continue
        if best_plan is None or cost < best_plan[1] - 1e-9:
            best_plan = (stops, cost)
        elif abs(cost - best_plan[1]) <= 1e-9 and len(stops) < len(best_plan[0]):
            best_plan = (stops, cost)

    if best_plan is None:
        raise InfeasibleRouteError(
            "No feasible fuel plan exists: the gap between reachable stations "
            f"exceeds the {tank:.0f}-mile vehicle range."
        )

    stops = best_plan[0]
    for order, stop in enumerate(stops, start=1):
        stop["stop_number"] = order
    return _result(stops, dest, efficiency, start_fuel)


def _result(stops: list[dict], dest: float, mpg: float, start_fuel: float) -> dict:
    return {
        "stops": stops,
        "total_distance_miles": round(dest, 2),
        "total_gallons_used": round(dest / mpg, 3),
        "total_money_spent": round(sum(stop["stop_cost"] for stop in stops), 2),
        "starting_tank_gallons": round(start_fuel / mpg, 3),
        "starting_tank_assumption": settings.STARTING_TANK_ASSUMPTION,
    }


def _greedy_from_station(
    stations: list[dict],
    index: int,
    fuel: float,
    dest: float,
    tank: float,
    mpg: float,
) -> tuple[list[dict], float]:
    stops: list[dict] = []
    total_cost = 0.0
    current = index
    remaining = fuel

    while True:
        station = stations[current]
        pos = station["mile_marker"]
        price = float(station["price"])

        if pos + remaining >= dest - 1e-9:
            return stops, total_cost

        reachable = []
        reachable_now = []
        for nxt in range(current + 1, len(stations)):
            dist = stations[nxt]["mile_marker"] - pos
            if dist > tank + 1e-9:
                break
            reachable.append(nxt)
            if dist <= remaining + 1e-9:
                reachable_now.append(nxt)

        dest_reachable = dest - pos <= tank + 1e-9
        cheaper_now = [
            nxt for nxt in reachable_now if float(stations[nxt]["price"]) < price - 1e-12
        ]
        if cheaper_now:
            # Current fuel is enough to reach a cheaper station, so skip this stop.
            target = cheaper_now[0]
            remaining -= stations[target]["mile_marker"] - pos
            current = target
            continue

        cheaper = [nxt for nxt in reachable if float(stations[nxt]["price"]) < price - 1e-12]

        if cheaper:
            target = cheaper[0]
            need = stations[target]["mile_marker"] - pos
            remaining, total_cost = _buy_if_needed(
                stops, station, remaining, need, price, mpg, total_cost
            )
            remaining -= need
            current = target
            continue

        if dest_reachable:
            need = dest - pos
            remaining, total_cost = _buy_if_needed(
                stops, station, remaining, need, price, mpg, total_cost
            )
            return stops, total_cost

        if not reachable:
            raise InfeasibleRouteError(
                f"No station is reachable within {tank:.0f} miles of "
                f"{station['name']} ({station['city']}, {station['state']})."
            )

        remaining, total_cost = _buy_if_needed(
            stops, station, remaining, tank, price, mpg, total_cost
        )
        target = min(
            reachable,
            key=lambda nxt: (float(stations[nxt]["price"]), -stations[nxt]["mile_marker"]),
        )
        remaining -= stations[target]["mile_marker"] - pos
        current = target


def _buy_if_needed(stops, station, remaining, need_miles, price, mpg, total_cost):
    if remaining + 1e-9 >= need_miles:
        return remaining, total_cost
    buy_miles = need_miles - remaining
    gallons = buy_miles / mpg
    cost = gallons * price
    stops.append(
        {
            "id": station["id"],
            "name": station["name"],
            "address": station["address"],
            "city": station["city"],
            "state": station["state"],
            "lat": station["lat"],
            "lon": station["lon"],
            "retail_price": round(price, 5),
            "mile_marker": round(float(station["mile_marker"]), 2),
            "gallons_purchased": round(gallons, 3),
            "stop_cost": round(cost, 2),
        }
    )
    return remaining + buy_miles, total_cost + cost


def brute_force_min_cost(
    stations: list[dict],
    total_distance_miles: float,
    range_miles: float = 500.0,
    mpg: float = 10.0,
    start_fuel_miles: float = 500.0,
) -> float:
    """Exact search used by tests to verify the greedy planner on small instances."""
    dest = float(total_distance_miles)
    tank = float(range_miles)
    ordered = sorted(stations, key=lambda item: item["mile_marker"])
    nodes = (
        [{"mile_marker": 0.0, "price": 0.0, "kind": "start"}]
        + [{**station, "kind": "station"} for station in ordered]
        + [{"mile_marker": dest, "price": 0.0, "kind": "finish"}]
    )
    memo: dict[tuple[int, int], float] = {}

    def fuel_key(fuel: float) -> int:
        return int(round(fuel * 1000))

    def search(index: int, fuel: float) -> float:
        if nodes[index]["kind"] == "finish":
            return 0.0
        key = (index, fuel_key(fuel))
        if key in memo:
            return memo[key]
        node = nodes[index]
        can_buy = node["kind"] == "station"
        price = float(node["price"])
        max_depart = tank if can_buy else fuel
        options = {round(fuel, 6), round(max_depart, 6)}
        for nxt in range(index + 1, len(nodes)):
            need = nodes[nxt]["mile_marker"] - node["mile_marker"]
            if fuel - 1e-9 <= need <= max_depart + 1e-9:
                options.add(round(need, 6))
        best = float("inf")
        for depart in options:
            if depart + 1e-9 < fuel or depart - 1e-9 > max_depart:
                continue
            buy_cost = max(0.0, depart - fuel) / mpg * price
            for nxt in range(index + 1, len(nodes)):
                travel = nodes[nxt]["mile_marker"] - node["mile_marker"]
                if travel <= depart + 1e-9:
                    best = min(best, buy_cost + search(nxt, depart - travel))
        memo[key] = best
        return best

    answer = search(0, min(start_fuel_miles, tank))
    if answer == float("inf"):
        raise InfeasibleRouteError("infeasible")
    return answer

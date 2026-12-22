# Fuel-Optimal US Route API

Django REST API that takes a US start and finish, fetches one driving route from OSRM, and returns the cost-optimal fuel stops for a vehicle with a 500-mile range and 10 mpg efficiency.

## What it does

- Accepts `start` and `finish` as `"City, ST"`, `[lat, lon]`, or `{"lat": ..., "lon": ...}`.
- Rejects locations outside the USA with HTTP 400.
- Calls OSRM once per request for route geometry and distance.
- Looks up fuel stations from an in-memory, pre-geocoded index. Station lookup makes **zero** external calls at request time.
- Returns optimal stops, gallons, spend, GeoJSON, and a Leaflet map URL.

### Starting-tank assumption

The vehicle starts with a **full 50-gallon tank** (500 miles of range). `totals.money_spent` is the money spent at recommended stops along the route. It does not include the initial fill-up. A trip of 500 miles or less therefore returns no fuel stops and `$0` spend. `totals.gallons_used` is always `distance_miles / 10`.

## Stack

- Python 3.12+
- Django 6.1.4
- Django REST Framework 3.18.3
- OSRM public router (`https://router.project-osrm.org`)
- OpenStreetMap + Leaflet for the interactive map
- Nominatim only as a fallback geocoder for uncached free-text addresses

No paid API keys are required.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py test
python manage.py runserver
```

The repo already contains the offline station index, so the server starts without downloading gazetteers.

To rebuild the index from the CSV and public gazetteers:

```bash
python scripts/build_offline_data.py /path/to/2024_Gaz_place_national.txt /path/to/US.txt
# or
python manage.py build_station_index --census /path/to/places.txt --geonames /path/to/US.txt
```

## API

### Plan a route

`GET /api/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA`

`POST /api/route/`

```json
{
  "start": "New York, NY",
  "finish": "Los Angeles, CA"
}
```

Coordinate examples:

```json
{
  "start": [40.7128, -74.0060],
  "finish": {"lat": 34.0522, "lon": -118.2437}
}
```

Successful responses include:

- `fuel_stops`: station name, address, city, state, coordinates, retail price, mile marker, gallons purchased, stop cost
- `totals.distance_miles`, `totals.gallons_used`, `totals.money_spent`
- `route.geometry`: GeoJSON LineString
- `map_url`: Leaflet map for the same trip
- `vehicle.starting_tank_assumption`
- `metadata.external_api_calls`

### Map

Open `/api/route/map/?start=New%20York,%20NY&finish=Chicago,%20IL` to see the route line, start/finish markers, and numbered fuel-stop popups.

### Health

`GET /api/health/`

## Architecture and speed

1. **Offline station prep.** The CSV has no coordinates and duplicate OPIS IDs. The build script keeps the lowest retail price per station, drops Canadian rows, and geocodes each city/state against a bundled Census + GeoNames index. The result is `data/stations.json`.
2. **Startup load.** `RoutingConfig.ready()` loads stations into a lat/lon grid. Request handling never geocodes stations.
3. **Local city lookup.** `"New York, NY"` resolves from `data/us_places.json.gz`. Nominatim is used only when a free-text string is not in that index.
4. **One OSRM call.** Routing is a single `/route/v1/driving` request. Geocode and route results are cached in process memory.
5. **Corridor search.** Candidate stations are taken from the grid around the route bounding box, then projected onto the polyline. Stations more than 10 miles off the route are dropped.
6. **Optimal refuel policy.** At each stop the planner buys only enough fuel to reach the next cheaper station within 500 miles, or fills the tank if no cheaper station is reachable. Because the origin is not a station, every station reachable on the initial tank is evaluated as a candidate first stop.

External call budget:

| Inputs | External calls |
| --- | --- |
| Coordinates or cached locations | 1 (OSRM) |
| Two uncached free-text addresses | 3 (2 Nominatim + 1 OSRM) |
| Fuel stations | 0 |

## Tests

```bash
python manage.py test
```

The suite covers short routes, multi-stop trips, optimizer agreement with an exact search, US-only validation, the external-call budget, and map rendering. Routing and Nominatim are mocked so tests do not depend on the public demo servers.

## Postman demo

1. Start the server: `python manage.py runserver`
2. Import `postman_collection.json`
3. Run the short, medium, and cross-country requests
4. Open the returned `map_url` in a browser

The public OSRM demo server is rate-limited and intended for light testing. For a 5-minute demo, the three collection requests are enough.

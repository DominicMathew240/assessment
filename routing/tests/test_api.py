from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from routing.tests.helpers import LA, NYC, TORONTO, straight_route


def fake_get_json(url, params=None):
    if "nominatim" in url or (params and params.get("format") == "json" and "countrycodes" in (params or {})):
        query = (params or {}).get("q", "")
        if "Madison" in query:
            return [{
                "lat": "40.7128",
                "lon": "-74.0060",
                "display_name": "Madison Square Garden",
                "address": {"country_code": "us"},
            }]
        return [{
            "lat": "39.9526",
            "lon": "-75.1652",
            "display_name": "Independence Hall",
            "address": {"country_code": "us"},
        }]

    # OSRM URL ends with /driving/{lon},{lat};{lon},{lat}
    coord_part = url.rstrip("/").split("/")[-1]
    start_raw, finish_raw = coord_part.split(";")
    start_lon, start_lat = [float(x) for x in start_raw.split(",")]
    finish_lon, finish_lat = [float(x) for x in finish_raw.split(",")]
    route = straight_route((start_lat, start_lon), (finish_lat, finish_lon), points=80)
    distance_miles = route["distance_miles"] * 1.18
    return {
        "code": "Ok",
        "routes": [
            {
                "distance": distance_miles * 1609.344,
                "duration": distance_miles * 60,
                "geometry": route["geojson"],
            }
        ],
    }


class RouteApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_health_reports_loaded_stations(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.data["stations_loaded"], 1000)

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_short_route_under_500_miles(self, _mock_route):
        response = self.client.post(
            "/api/route/",
            {"start": "New York, NY", "finish": "Philadelphia, PA"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertLess(response.data["totals"]["distance_miles"], 500)
        self.assertEqual(response.data["fuel_stops"], [])
        self.assertEqual(response.data["totals"]["money_spent"], 0)
        self.assertEqual(response.data["metadata"]["external_api_calls"]["routing"], 1)
        self.assertEqual(response.data["metadata"]["external_api_calls"]["geocoding"], 0)
        self.assertLessEqual(response.data["metadata"]["external_api_calls"]["total"], 3)
        self.assertIn("full 50-gallon tank", response.data["vehicle"]["starting_tank_assumption"])
        self.assertEqual(response.data["route"]["geometry"]["type"], "LineString")
        self.assertIn("/api/route/map/", response.data["map_url"])

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_medium_route_can_require_a_stop(self, _mock_route):
        response = self.client.get(
            "/api/route/",
            {"start": "New York, NY", "finish": "Chicago, IL"},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertGreater(response.data["totals"]["distance_miles"], 500)
        self.assertGreaterEqual(len(response.data["fuel_stops"]), 1)
        stop = response.data["fuel_stops"][0]
        for field in (
            "name",
            "address",
            "city",
            "state",
            "lat",
            "lon",
            "retail_price",
            "mile_marker",
            "gallons_purchased",
            "stop_cost",
        ):
            self.assertIn(field, stop)
        self.assertEqual(response.data["metadata"]["external_api_calls"]["routing"], 1)

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_cross_country_route_has_multiple_stops(self, _mock_route):
        response = self.client.post(
            "/api/route/",
            {"start": [NYC[0], NYC[1]], "finish": {"lat": LA[0], "lon": LA[1]}},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertGreater(response.data["totals"]["distance_miles"], 2500)
        self.assertGreaterEqual(len(response.data["fuel_stops"]), 2)
        self.assertGreater(response.data["totals"]["money_spent"], 0)
        self.assertEqual(response.data["metadata"]["external_api_calls"]["routing"], 1)
        self.assertEqual(response.data["metadata"]["external_api_calls"]["total"], 1)
        miles = [stop["mile_marker"] for stop in response.data["fuel_stops"]]
        self.assertEqual(miles, sorted(miles))

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_rejects_locations_outside_usa(self, mock_route):
        response = self.client.post(
            "/api/route/",
            {"start": "New York, NY", "finish": {"lat": TORONTO[0], "lon": TORONTO[1]}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("outside the USA", response.data["detail"])
        mock_route.assert_not_called()

        response = self.client.post(
            "/api/route/",
            {"start": [51.5074, -0.1278], "finish": "Chicago, IL"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("outside the USA", response.data["detail"])

    def test_missing_fields_return_400(self):
        response = self.client.post("/api/route/", {"start": "New York, NY"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("finish", response.data)

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_cached_string_locations_do_not_repeat_geocoding(self, _mock_route):
        first = self.client.get("/api/route/", {"start": "Austin, TX", "finish": "Dallas, TX"})
        second = self.client.get("/api/route/", {"start": "Austin, TX", "finish": "Dallas, TX"})
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data["metadata"]["external_api_calls"]["total"], 0)

    @patch("routing.services.geocode.get_json", side_effect=fake_get_json)
    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_uncached_street_addresses_use_at_most_three_external_calls(self, _mock_route, _mock_geo):
        response = self.client.post(
            "/api/route/",
            {
                "start": "Madison Square Garden, New York",
                "finish": "Independence Hall, Philadelphia",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        calls = response.data["metadata"]["external_api_calls"]
        self.assertEqual(calls["geocoding"], 2)
        self.assertEqual(calls["routing"], 1)
        self.assertEqual(calls["total"], 3)
        self.assertLessEqual(calls["total"], 3)

    @patch("routing.services.osrm.get_json", side_effect=fake_get_json)
    def test_map_endpoint_renders_leaflet_page(self, _mock_route):
        response = self.client.get(
            "/api/route/map/",
            {"start": "New York, NY", "finish": "Chicago, IL"},
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn("leaflet", content.lower())
        self.assertIn("openstreetmap", content.lower())
        self.assertIn("Fuel-optimal route map", content)
        self.assertIn("fuel_stops", content)

    def test_map_form_renders_without_query(self):
        response = self.client.get("/api/route/map/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Plan route", response.content.decode("utf-8"))

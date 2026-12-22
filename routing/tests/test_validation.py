from django.test import SimpleTestCase

from routing.services.geocode import LocationError, resolve_location
from routing.services.usa import is_within_usa


class UsaValidationTests(SimpleTestCase):
    def test_major_us_cities_are_inside(self):
        self.assertTrue(is_within_usa(40.7128, -74.0060))
        self.assertTrue(is_within_usa(34.0522, -118.2437))
        self.assertTrue(is_within_usa(61.2181, -149.9003))  # Anchorage
        self.assertTrue(is_within_usa(21.3069, -157.8583))  # Honolulu

    def test_foreign_coordinates_are_rejected(self):
        self.assertFalse(is_within_usa(43.6532, -79.3832))  # Toronto
        self.assertFalse(is_within_usa(19.4326, -99.1332))  # Mexico City
        self.assertFalse(is_within_usa(51.5074, -0.1278))  # London

    def test_resolve_location_accepts_city_state_and_coordinates(self):
        city = resolve_location("New York, NY", "start")
        self.assertEqual(city.source, "local_index")
        coords = resolve_location([41.8781, -87.6298], "finish")
        self.assertEqual(coords.source, "coordinates")
        obj = resolve_location({"lat": 34.0522, "lon": -118.2437}, "finish")
        self.assertAlmostEqual(obj.lat, 34.0522)

    def test_resolve_location_rejects_canada_string_coordinates(self):
        with self.assertRaises(LocationError):
            resolve_location([43.6532, -79.3832], "finish")

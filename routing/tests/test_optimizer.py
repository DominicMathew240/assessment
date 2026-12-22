from django.test import SimpleTestCase

from routing.services.optimizer import brute_force_min_cost, plan_fuel_stops


def station(mile, price, name=None):
    return {
        "id": str(mile),
        "name": name or f"Station {mile}",
        "address": "I-00",
        "city": "Testville",
        "state": "TX",
        "lat": 31.0,
        "lon": -99.0,
        "price": price,
        "mile_marker": mile,
    }


class OptimizerTests(SimpleTestCase):
    def test_short_route_needs_no_purchase_when_starting_full(self):
        plan = plan_fuel_stops([station(120, 3.1)], total_distance_miles=320)
        self.assertEqual(plan["stops"], [])
        self.assertEqual(plan["total_money_spent"], 0)
        self.assertAlmostEqual(plan["total_gallons_used"], 32.0)
        self.assertIn("full 50-gallon tank", plan["starting_tank_assumption"])

    def test_buys_only_enough_to_reach_cheaper_station(self):
        stations = [
            station(300, 4.00, "Expensive"),
            station(480, 3.00, "Cheap"),
            station(700, 3.50, "Later"),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=900)
        names = [stop["name"] for stop in plan["stops"]]
        self.assertIn("Cheap", names)
        cheap = next(stop for stop in plan["stops"] if stop["name"] == "Cheap")
        self.assertGreater(cheap["gallons_purchased"], 0)
        expensive = [stop for stop in plan["stops"] if stop["name"] == "Expensive"]
        if expensive:
            # If the expensive stop is used, it should only buy enough to reach Cheap.
            self.assertLessEqual(expensive[0]["gallons_purchased"], 20.0)

    def test_matches_brute_force_on_small_instances(self):
        cases = [
            (
                [station(200, 3.8), station(420, 3.1), station(610, 3.4), station(860, 2.9)],
                1000,
            ),
            (
                [station(150, 3.2), station(340, 3.9), station(520, 3.0), station(780, 3.6), station(910, 3.1)],
                1100,
            ),
            (
                [station(490, 2.8), station(700, 3.5), station(980, 3.2)],
                1200,
            ),
        ]
        for stations, distance in cases:
            greedy = plan_fuel_stops(stations, distance)
            exact = brute_force_min_cost(stations, distance)
            self.assertAlmostEqual(
                greedy["total_money_spent"],
                round(exact, 2),
                places=1,
                msg=f"greedy {greedy['total_money_spent']} vs exact {exact} for {distance}",
            )

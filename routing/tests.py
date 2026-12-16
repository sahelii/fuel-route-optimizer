from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from routing.services.fuel import (
    FuelPlanningError,
    RouteStation,
    plan_fuel_stops,
)


def _station(mile: float, price: str, station_id: int = 1) -> RouteStation:
    return RouteStation(
        station_id=station_id,
        opis_id=station_id,
        name=f"Stop {station_id}",
        address="",
        city="Test",
        state="TX",
        retail_price=Decimal(price),
        latitude=0.0,
        longitude=0.0,
        distance_along_route_miles=mile,
        detour_miles=1.0,
    )


class FuelPlannerTests(SimpleTestCase):
    def test_short_trip_uses_cheapest_on_route(self):
        stations = [
            _station(50, "3.50", 1),
            _station(100, "2.90", 2),
            _station(200, "3.10", 3),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=300, max_range_miles=500, mpg=10)

        self.assertEqual(len(plan.stops), 1)
        self.assertEqual(plan.stops[0].opis_id, 2)
        self.assertAlmostEqual(plan.total_gallons, 30.0)
        self.assertAlmostEqual(plan.total_cost_usd, 30.0 * 2.90, places=2)

    def test_long_trip_requires_multiple_stops(self):
        stations = [
            _station(400, "3.00", 1),
            _station(800, "2.80", 2),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=1200, max_range_miles=500, mpg=10)

        self.assertGreaterEqual(len(plan.stops), 2)
        self.assertAlmostEqual(plan.total_gallons, 120.0, places=1)
        self.assertGreater(plan.total_cost_usd, 0)

    def test_prefers_cheaper_reachable_station(self):
        stations = [
            _station(200, "4.00", 1),
            _station(350, "2.50", 2),
            _station(700, "3.00", 3),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=900, max_range_miles=500, mpg=10)

        self.assertEqual(plan.stops[0].opis_id, 2)

    def test_impossible_route_raises(self):
        stations = [_station(600, "3.00", 1)]
        with self.assertRaises(FuelPlanningError):
            plan_fuel_stops(stations, total_distance_miles=900, max_range_miles=500, mpg=10)


class HealthEndpointTests(TestCase):
    def test_health(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_route_requires_params(self):
        response = self.client.get("/api/route/")
        self.assertEqual(response.status_code, 400)

    def test_map_requires_params(self):
        response = self.client.get("/api/route/map/")
        self.assertEqual(response.status_code, 400)

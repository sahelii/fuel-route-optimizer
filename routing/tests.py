import math
import random
from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from routing.services.fuel import (
    FuelPlanningError,
    RouteStation,
    _stations_in_mile_window,
    can_reach_destination,
    plan_fuel_stops,
    precompute_stations_reaching_destination,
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
    def test_short_trip_actual_spend_is_zero(self):
        stations = [
            _station(50, "3.50", 1),
            _station(100, "2.90", 2),
            _station(200, "3.10", 3),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=300, max_range_miles=500, mpg=10)

        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost_usd, 0.0)
        self.assertEqual(plan.gallons_purchased, 0.0)
        self.assertAlmostEqual(plan.gallons_consumed, 30.0)
        self.assertIsNotNone(plan.recommended_station)
        self.assertEqual(plan.recommended_station.opis_id, 2)
        self.assertAlmostEqual(plan.estimated_trip_fuel_cost_usd, 30.0 * 2.90, places=2)
        self.assertEqual(plan.assumptions["required_stops"], 0)

    def test_long_trip_purchase_excludes_final_leg(self):
        """
        1200 miles, stops at 400 and 800.
        Purchases = 40 + 40 = 80 gal (start→400, 400→800).
        Final 400 miles are NOT an extra purchase.
        Consumed = 120 gal.
        """
        stations = [
            _station(400, "3.00", 1),
            _station(800, "2.80", 2),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=1200, max_range_miles=500, mpg=10)

        self.assertEqual(len(plan.stops), 2)
        self.assertAlmostEqual(plan.gallons_consumed, 120.0, places=1)
        self.assertAlmostEqual(plan.gallons_purchased, 80.0, places=1)
        self.assertLess(plan.gallons_purchased, plan.gallons_consumed)
        self.assertAlmostEqual(plan.stops[0].gallons_purchased, 40.0, places=1)
        self.assertAlmostEqual(plan.stops[1].gallons_purchased, 40.0, places=1)
        expected_cost = 40.0 * 3.00 + 40.0 * 2.80
        self.assertAlmostEqual(plan.total_cost_usd, expected_cost, places=1)

    def test_purchase_never_exceeds_tank_capacity(self):
        stations = [_station(500, "3.00", 1), _station(1000, "3.00", 2)]
        plan = plan_fuel_stops(stations, total_distance_miles=1200, max_range_miles=500, mpg=10)
        capacity = 50.0
        for stop in plan.stops:
            self.assertLessEqual(stop.gallons_purchased, capacity + 1e-9)
        self.assertEqual(plan.tank_capacity_gallons, capacity)

    def test_prefers_cheaper_reachable_station(self):
        stations = [
            _station(200, "4.00", 1),
            _station(350, "2.50", 2),
            _station(700, "3.00", 3),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=900, max_range_miles=500, mpg=10)
        self.assertEqual(plan.stops[0].opis_id, 2)

    def test_equal_price_prefers_farthest_station(self):
        stations = [
            _station(200, "3.00", 1),
            _station(400, "3.00", 2),
            _station(700, "3.00", 3),
        ]
        plan = plan_fuel_stops(stations, total_distance_miles=900, max_range_miles=500, mpg=10)
        self.assertEqual(plan.stops[0].opis_id, 2)

    def test_skips_tiny_hop_when_farther_feasible_stop_exists(self):
        stations = [
            _station(400, "2.50", 1),
            _station(415, "2.90", 2),
            _station(700, "3.00", 3),
        ]
        plan = plan_fuel_stops(
            stations, total_distance_miles=1100, max_range_miles=500, mpg=10
        )
        self.assertEqual([stop.opis_id for stop in plan.stops], [1, 3])
        self.assertGreaterEqual(
            plan.stops[1].distance_along_route_miles
            - plan.stops[0].distance_along_route_miles,
            100,
        )

    def test_keeps_close_stop_when_it_is_the_only_feasible_option(self):
        stations = [
            _station(400, "2.90", 1),
            _station(450, "3.10", 2),
        ]
        plan = plan_fuel_stops(
            stations, total_distance_miles=940, max_range_miles=500, mpg=10
        )
        self.assertEqual([stop.opis_id for stop in plan.stops], [1, 2])

    def test_impossible_route_raises(self):
        stations = [_station(600, "3.00", 1)]
        with self.assertRaises(FuelPlanningError):
            plan_fuel_stops(stations, total_distance_miles=900, max_range_miles=500, mpg=10)

    def test_no_feasible_station_on_long_trip_raises(self):
        with self.assertRaises(FuelPlanningError) as ctx:
            plan_fuel_stops([], total_distance_miles=900, max_range_miles=500, mpg=10)
        message = str(ctx.exception).lower()
        self.assertTrue("feasible" in message or "no fuel station" in message)

    def test_exact_max_range_trip_needs_no_stop(self):
        stations = [_station(250, "2.80", 1), _station(500, "3.10", 2)]
        plan = plan_fuel_stops(
            stations, total_distance_miles=500, max_range_miles=500, mpg=10
        )
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost_usd, 0.0)
        self.assertAlmostEqual(plan.gallons_consumed, 50.0)
        self.assertEqual(plan.gallons_purchased, 0.0)

    def test_station_exactly_at_destination_is_not_required_stop(self):
        """Destination is reachable on the starting tank; a pin at the finish is optional."""
        stations = [_station(500, "2.50", 1)]
        plan = plan_fuel_stops(
            stations, total_distance_miles=500, max_range_miles=500, mpg=10
        )
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost_usd, 0.0)
        self.assertIsNotNone(plan.recommended_station)
        self.assertEqual(plan.recommended_station.opis_id, 1)

    def test_station_at_destination_never_required_if_reachable(self):
        """
        If a station sits exactly at the finish and is reachable, the trip is
        already completable — that pin is never a required pump stop.
        """
        stations = [_station(400, "3.00", 1), _station(900, "2.70", 2)]
        plan = plan_fuel_stops(
            stations, total_distance_miles=900, max_range_miles=500, mpg=10
        )
        self.assertEqual([s.opis_id for s in plan.stops], [1])
        self.assertTrue(
            all(s.distance_along_route_miles < 900.0 for s in plan.stops)
        )

    def test_reachable_but_not_future_feasible_raises(self):
        """
        Stations are reachable with the current tank, but none can still reach
        the destination afterward — must error, not fall back to an unsafe stop.
        """
        stations = [
            _station(100, "1.00", 1),
            _station(400, "2.00", 2),
            # Gap after 400: 400+500=900 < 1000, and no bridging station.
        ]
        with self.assertRaises(FuelPlanningError) as ctx:
            plan_fuel_stops(stations, total_distance_miles=1000, max_range_miles=500, mpg=10)
        message = str(ctx.exception).lower()
        self.assertTrue("feasible" in message or "no fuel" in message or "range" in message)

    def test_can_reach_destination_is_linear_jump_game(self):
        miles = [100.0, 400.0, 700.0]
        self.assertTrue(can_reach_destination(0.0, miles, 900.0, 500.0))
        self.assertFalse(can_reach_destination(0.0, [600.0], 900.0, 500.0))
        self.assertTrue(can_reach_destination(0.0, [], 400.0, 500.0))

    def test_mile_window_uses_sorted_slice(self):
        stations = [
            _station(100, "3.00", 1),
            _station(250, "3.00", 2),
            _station(400, "3.00", 3),
            _station(600, "3.00", 4),
        ]
        miles = [s.distance_along_route_miles for s in stations]
        window = _stations_in_mile_window(
            stations, miles, lo_exclusive=100.0, hi_inclusive=500.0
        )
        self.assertEqual([s.opis_id for s in window], [2, 3])

    def test_mile_window_excludes_exact_lower_bound(self):
        stations = [
            _station(100, "3.00", 1),
            _station(200, "3.00", 2),
            _station(300, "3.00", 3),
        ]
        miles = [s.distance_along_route_miles for s in stations]
        window = _stations_in_mile_window(
            stations, miles, lo_exclusive=100.0, hi_inclusive=300.0
        )
        self.assertEqual([s.opis_id for s in window], [2, 3])

    def test_mile_window_includes_exact_upper_bound(self):
        stations = [
            _station(100, "3.00", 1),
            _station(250, "3.00", 2),
            _station(500, "3.00", 3),
        ]
        miles = [s.distance_along_route_miles for s in stations]
        window = _stations_in_mile_window(
            stations, miles, lo_exclusive=0.0, hi_inclusive=500.0
        )
        self.assertEqual([s.opis_id for s in window], [1, 2, 3])

    def test_mile_window_empty_range(self):
        stations = [
            _station(100, "3.00", 1),
            _station(200, "3.00", 2),
        ]
        miles = [s.distance_along_route_miles for s in stations]
        window = _stations_in_mile_window(
            stations, miles, lo_exclusive=150.0, hi_inclusive=150.0
        )
        self.assertEqual(window, [])

    def test_assumptions_disclose_limits(self):
        plan = plan_fuel_stops(
            [_station(100, "2.50", 1)],
            total_distance_miles=200,
            max_range_miles=500,
            mpg=10,
        )
        self.assertEqual(plan.assumptions["station_geocode_precision"], "city")
        self.assertTrue(plan.assumptions["starts_with_full_tank"])
        self.assertFalse(plan.assumptions["globally_optimal"])

    def test_rejects_non_positive_mpg_and_range(self):
        stations = [_station(100, "2.50", 1)]
        with self.assertRaises(ValueError):
            plan_fuel_stops(stations, total_distance_miles=200, max_range_miles=500, mpg=0)
        with self.assertRaises(ValueError):
            plan_fuel_stops(stations, total_distance_miles=200, max_range_miles=500, mpg=-5)
        with self.assertRaises(ValueError):
            plan_fuel_stops(stations, total_distance_miles=200, max_range_miles=0, mpg=10)
        with self.assertRaises(ValueError):
            plan_fuel_stops(stations, total_distance_miles=-1, max_range_miles=500, mpg=10)

    def test_rejects_non_numeric_range_and_mpg(self):
        stations = [_station(100, "2.50", 1)]
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles="oops", mpg=10
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles=500, mpg=object()
            )

    def test_rejects_non_finite_distance_range_and_mpg(self):
        stations = [_station(100, "2.50", 1)]
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=math.nan, max_range_miles=500, mpg=10
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=math.inf, max_range_miles=500, mpg=10
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles=math.nan, mpg=10
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles=math.inf, mpg=10
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles=500, mpg=math.nan
            )
        with self.assertRaises(ValueError):
            plan_fuel_stops(
                stations, total_distance_miles=200, max_range_miles=500, mpg=math.inf
            )

    def test_recommend_falls_back_when_no_station_in_initial_range(self):
        # Short trip, but the only corridor station is beyond the first tank.
        stations = [_station(600, "2.10", 1), _station(700, "3.50", 2)]
        plan = plan_fuel_stops(
            stations, total_distance_miles=200, max_range_miles=500, mpg=10
        )
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost_usd, 0.0)
        self.assertIsNotNone(plan.recommended_station)
        self.assertEqual(plan.recommended_station.opis_id, 1)
        self.assertTrue(plan.assumptions["recommended_used_beyond_range_fallback"])
        self.assertAlmostEqual(plan.estimated_trip_fuel_cost_usd, 20.0 * 2.10, places=2)

    def test_recommend_none_when_no_stations(self):
        plan = plan_fuel_stops([], total_distance_miles=200, max_range_miles=500, mpg=10)
        self.assertIsNone(plan.recommended_station)
        self.assertIsNone(plan.estimated_trip_fuel_cost_usd)
        self.assertFalse(plan.assumptions["recommended_used_beyond_range_fallback"])

    def test_precompute_matches_can_reach_reference(self):
        rng = random.Random(42)
        for _ in range(40):
            n = rng.randint(0, 35)
            miles = sorted(
                {round(rng.uniform(5.0, 1800.0), 2) for _ in range(n)}
            )
            stations = [_station(m, "3.00", i + 1) for i, m in enumerate(miles)]
            dest = round(rng.uniform(50.0, 2200.0), 2)
            max_range = round(rng.uniform(40.0, 550.0), 2)
            pre = precompute_stations_reaching_destination(stations, dest, max_range)
            for station in stations:
                expected = can_reach_destination(
                    station.distance_along_route_miles,
                    miles,
                    dest,
                    max_range,
                )
                actual = station.station_id in pre
                self.assertEqual(
                    actual,
                    expected,
                    msg=(
                        f"mismatch at mile={station.distance_along_route_miles} "
                        f"dest={dest} range={max_range} miles={miles}"
                    ),
                )


class HealthEndpointTests(TestCase):
    def test_health(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_route_requires_params(self):
        response = self.client.get("/api/route/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        self.assertTrue(response.json()["error"])

    def test_route_rejects_empty_start(self):
        response = self.client.get(
            "/api/route/", {"start": "  ", "finish": "Dallas, TX"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_route_rejects_invalid_location_format(self):
        response = self.client.get(
            "/api/route/", {"start": "Chicago", "finish": "Dallas, TX"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("City, ST", response.json()["error"])

    def test_route_rejects_unknown_city(self):
        response = self.client.get(
            "/api/route/",
            {"start": "NotARealCity, IL", "finish": "Dallas, TX"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Unknown", response.json()["error"])

    def test_route_rejects_non_us_location(self):
        response = self.client.get(
            "/api/route/",
            {"start": "Toronto, ON", "finish": "Dallas, TX"},
        )
        self.assertEqual(response.status_code, 400)

    def test_route_same_start_and_finish(self):
        response = self.client.get(
            "/api/route/",
            {"start": "Chicago, IL", "finish": "Chicago, IL"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["route"]["distance_miles"], 0.0)
        self.assertEqual(body["fuel"]["stops"], [])
        self.assertEqual(body["fuel"]["total_cost_usd"], 0.0)

    def test_route_post_not_allowed(self):
        response = self.client.post(
            "/api/route/",
            {"start": "Chicago, IL", "finish": "Dallas, TX"},
        )
        self.assertEqual(response.status_code, 405)

    def test_map_requires_params(self):
        response = self.client.get("/api/route/map/")
        self.assertEqual(response.status_code, 400)

    def test_cached_route_skips_planner_on_repeat(self):
        from unittest.mock import MagicMock, patch

        from django.core.cache import cache

        cache.clear()
        trip = MagicMock()
        trip.to_dict.return_value = {
            "start": {"label": "Chicago, IL", "latitude": 41.0, "longitude": -87.0},
            "finish": {"label": "Dallas, TX", "latitude": 32.0, "longitude": -96.0},
            "route": {
                "distance_miles": 900.0,
                "duration_hours": 14.0,
                "map_url": "https://example.com/osm",
                "geometry": {"type": "LineString", "coordinates": []},
            },
            "fuel": {
                "mpg": 10,
                "max_range_miles": 500,
                "gallons_consumed": 90.0,
                "gallons_purchased": 80.0,
                "total_gallons": 90.0,
                "total_cost_usd": 200.0,
                "estimated_trip_fuel_cost_usd": 250.0,
                "recommended_station": None,
                "stops": [],
                "assumptions": {"starts_with_full_tank": True, "globally_optimal": False},
            },
            "external_api_calls": {"osrm_route": 1, "geocoding": 0},
        }
        trip.route.map_url = "https://example.com/osm"

        with patch("routing.views.plan_trip", return_value=trip) as mocked:
            first = self.client.get(
                "/api/route/",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
            )
            second = self.client.get(
                "/api/route/",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(first.json()["meta"]["cache_hit"])
        self.assertTrue(second.json()["meta"]["cache_hit"])
        self.assertEqual(mocked.call_count, 1)

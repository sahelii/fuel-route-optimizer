import math
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from routing.services.osrm import RoutingError, get_driving_route


def _mock_response(payload):
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = lambda: None
    response.json = lambda: payload
    return response


class OsrmClientTests(SimpleTestCase):
    @patch("routing.services.osrm.requests.get")
    def test_valid_route(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1609.344,
                        "duration": 120.0,
                        "geometry": {
                            "coordinates": [[-87.0, 41.0], [-87.1, 41.1]],
                        },
                    }
                ],
            }
        )
        route = get_driving_route(41.0, -87.0, 41.1, -87.1)
        self.assertAlmostEqual(route.distance_miles, 1.0, places=2)
        self.assertEqual(route.duration_seconds, 120.0)
        self.assertEqual(len(route.geometry_coordinates), 2)

    @patch("routing.services.osrm.requests.get")
    def test_invalid_json(self, mock_get):
        response = MagicMock()
        response.raise_for_status = lambda: None
        response.json.side_effect = ValueError("no json")
        mock_get.return_value = response
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("json", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_json_null_payload(self, mock_get):
        mock_get.return_value = _mock_response(None)
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("non-object", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_json_list_payload(self, mock_get):
        mock_get.return_value = _mock_response([])
        with self.assertRaises(RoutingError):
            get_driving_route(41.0, -87.0, 32.0, -96.0)

    @patch("routing.services.osrm.requests.get")
    def test_empty_routes(self, mock_get):
        mock_get.return_value = _mock_response({"code": "Ok", "routes": []})
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("route", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_routes_not_a_list(self, mock_get):
        mock_get.return_value = _mock_response({"code": "Ok", "routes": {"bad": True}})
        with self.assertRaises(RoutingError):
            get_driving_route(41.0, -87.0, 32.0, -96.0)

    @patch("routing.services.osrm.requests.get")
    def test_missing_distance(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("distance", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_missing_duration(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("duration", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_null_duration(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": None,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("duration", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_invalid_coordinates(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], ["bad"]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError):
            get_driving_route(41.0, -87.0, 32.0, -96.0)

    @patch("routing.services.osrm.requests.get")
    def test_out_of_range_coordinates(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], [200.0, 41.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("bounds", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_negative_distance(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": -10,
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("negative", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_nan_distance(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": math.nan,
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("non-finite", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_infinite_duration(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": math.inf,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            }
        )
        with self.assertRaises(RoutingError):
            get_driving_route(41.0, -87.0, 32.0, -96.0)

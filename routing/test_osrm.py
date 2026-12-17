from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from routing.services.osrm import RoutingError, get_driving_route


class OsrmClientTests(SimpleTestCase):
    @patch("routing.services.osrm.requests.get")
    def test_malformed_route_missing_distance(self, mock_get):
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "code": "Ok",
                "routes": [
                    {
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], [-96.0, 32.0]]},
                    }
                ],
            },
        )
        mock_get.return_value.raise_for_status = lambda: None

        with self.assertRaises(RoutingError) as ctx:
            get_driving_route(41.0, -87.0, 32.0, -96.0)
        self.assertIn("distance", str(ctx.exception).lower())

    @patch("routing.services.osrm.requests.get")
    def test_malformed_geometry_point(self, mock_get):
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": 100,
                        "geometry": {"coordinates": [[-87.0, 41.0], ["bad"]]},
                    }
                ],
            },
        )
        mock_get.return_value.raise_for_status = lambda: None

        with self.assertRaises(RoutingError):
            get_driving_route(41.0, -87.0, 32.0, -96.0)

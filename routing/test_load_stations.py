"""CSV import skips bad prices and duplicate OPIS IDs."""

from __future__ import annotations

from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from routing.models import FuelStation


class LoadFuelStationsTests(TestCase):
    def test_skips_invalid_prices_and_duplicate_opis_ids(self):
        csv_path = Path(self._temp_csv())
        call_command("load_fuel_stations", csv=str(csv_path), clear=True)

        stations = list(FuelStation.objects.order_by("opis_id"))
        self.assertEqual(len(stations), 1)
        self.assertEqual(stations[0].opis_id, 101)
        self.assertEqual(str(stations[0].retail_price), "2.99900")

    def _temp_csv(self) -> Path:
        path = Path(self._test_tmpdir()) / "stations.csv"
        path.write_text(
            "\n".join(
                [
                    "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price",
                    "101,Good Stop,1 Main,Chicago,IL,1,2.999",
                    "101,Duplicate Keep First,2 Main,Chicago,IL,1,1.111",
                    "102,Missing Price,3 Main,Chicago,IL,1,",
                    "103,Bad Price,4 Main,Chicago,IL,1,not-a-number",
                    "104,Zero Price,5 Main,Chicago,IL,1,0",
                    "105,Negative Price,6 Main,Chicago,IL,1,-1.5",
                    "106,NaN Price,8 Main,Chicago,IL,1,NaN",
                    "107,Inf Price,9 Main,Chicago,IL,1,Infinity",
                    ",No Id,7 Main,Chicago,IL,1,2.5",
                ]
            ),
            encoding="utf-8",
        )
        return path

    def _test_tmpdir(self) -> Path:
        from tempfile import mkdtemp

        return Path(mkdtemp())

"""Import truck-stop fuel prices from data/fuel-prices.csv into FuelStation."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.geocoding import geocode_city_state, load_city_index
from routing.models import FuelStation

DEFAULT_CSV = Path(settings.BASE_DIR) / "data" / "fuel-prices.csv"
BATCH_SIZE = 500


class Command(BaseCommand):
    help = "Load fuel stations from the assessment CSV and geocode by city/state."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            type=str,
            default=str(DEFAULT_CSV),
            help="Path to the fuel prices CSV (default: data/fuel-prices.csv).",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete existing FuelStation rows before importing.",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["csv"])
        if not csv_path.exists():
            raise CommandError(f"CSV not found: {csv_path}")

        # Warm the city index once up front (and fail fast if missing).
        city_count = len(load_city_index())
        self.stdout.write(f"Loaded {city_count:,} US city coordinates.")

        if options["clear"]:
            deleted, _ = FuelStation.objects.all().delete()
            self.stdout.write(f"Cleared {deleted:,} existing stations.")

        created = 0
        skipped = 0
        duplicates = 0
        ungeocoded = 0
        batch: list[FuelStation] = []
        seen_opis_ids: set[int] = set()

        with csv_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            required = {
                "OPIS Truckstop ID",
                "Truckstop Name",
                "City",
                "State",
                "Retail Price",
            }
            if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
                raise CommandError(
                    f"Unexpected CSV headers. Expected at least: {sorted(required)}"
                )

            with transaction.atomic():
                for row in reader:
                    station = self._row_to_station(row)
                    if station is None:
                        skipped += 1
                        continue
                    if station.opis_id in seen_opis_ids:
                        duplicates += 1
                        skipped += 1
                        continue
                    seen_opis_ids.add(station.opis_id)
                    if not station.has_coordinates:
                        ungeocoded += 1
                    batch.append(station)
                    if len(batch) >= BATCH_SIZE:
                        FuelStation.objects.bulk_create(batch)
                        created += len(batch)
                        batch.clear()

                if batch:
                    FuelStation.objects.bulk_create(batch)
                    created += len(batch)

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {created:,} stations "
                f"({ungeocoded:,} without coordinates, {skipped:,} skipped"
                f", {duplicates:,} duplicate OPIS IDs)."
            )
        )

    def _row_to_station(self, row: dict) -> FuelStation | None:
        try:
            opis_id = int(str(row.get("OPIS Truckstop ID", "")).strip())
            price = Decimal(str(row.get("Retail Price", "")).strip())
        except (InvalidOperation, TypeError, ValueError):
            return None

        if not price.is_finite() or price <= 0:
            return None

        city = (row.get("City") or "").strip()
        state = (row.get("State") or "").strip().upper()
        # Assessment CSV includes some Canadian provinces; keep US-ish 2-letter codes.
        if len(state) != 2 or not city:
            return None

        coords = geocode_city_state(city, state)
        latitude = coords[0] if coords else None
        longitude = coords[1] if coords else None

        rack_raw = (row.get("Rack ID") or "").strip()
        rack_id = int(rack_raw) if rack_raw.isdigit() else None

        return FuelStation(
            opis_id=opis_id,
            name=(row.get("Truckstop Name") or "").strip() or f"Station {opis_id}",
            address=(row.get("Address") or "").strip(),
            city=city,
            state=state,
            rack_id=rack_id,
            retail_price=price,
            latitude=latitude,
            longitude=longitude,
        )

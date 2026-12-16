"""Offline geocoding via a local US cities CSV (no external API calls)."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from django.conf import settings

US_CITIES_PATH = Path(settings.BASE_DIR) / "data" / "us_cities.csv"


def _normalize_city(name: str) -> str:
    return " ".join(name.strip().lower().replace(".", "").split())


@lru_cache(maxsize=1)
def load_city_index() -> dict[tuple[str, str], tuple[float, float]]:
    """
    Map (state_code_lower, city_normalized) -> (lat, lon).

    If a city appears more than once in a state, the first row wins.
    """
    index: dict[tuple[str, str], tuple[float, float]] = {}
    if not US_CITIES_PATH.exists():
        raise FileNotFoundError(
            f"US cities file not found at {US_CITIES_PATH}. "
            "Place us_cities.csv under data/ before loading stations."
        )

    with US_CITIES_PATH.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            state = (row.get("STATE_CODE") or "").strip().lower()
            city = _normalize_city(row.get("CITY") or "")
            if not state or not city:
                continue
            key = (state, city)
            if key in index:
                continue
            try:
                lat = float(row["LATITUDE"])
                lon = float(row["LONGITUDE"])
            except (KeyError, TypeError, ValueError):
                continue
            index[key] = (lat, lon)

    return index


def geocode_city_state(city: str, state: str) -> tuple[float, float] | None:
    """Return (latitude, longitude) for a US city/state, or None if unknown."""
    key = ((state or "").strip().lower(), _normalize_city(city or ""))
    if not key[0] or not key[1]:
        return None
    return load_city_index().get(key)

"""Driving directions via the public OSRM demo server (one HTTP call per route)."""

from __future__ import annotations

from dataclasses import dataclass

import requests
from django.conf import settings

METERS_PER_MILE = 1609.344
OSRM_BASE_URL = getattr(
    settings,
    "OSRM_BASE_URL",
    "https://router.project-osrm.org",
)


class RoutingError(Exception):
    """Raised when a driving route cannot be computed."""


@dataclass(frozen=True)
class RouteResult:
    distance_miles: float
    duration_seconds: float
    # GeoJSON-style [lon, lat] coordinates from OSRM.
    geometry_coordinates: list[list[float]]
    map_url: str

    @property
    def distance_meters(self) -> float:
        return self.distance_miles * METERS_PER_MILE


def get_driving_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    *,
    timeout: float = 30.0,
) -> RouteResult:
    """
    Fetch a single driving route between two points.

    Uses one OSRM /route request with full GeoJSON geometry.
    """
    coordinates = f"{start_lon},{start_lat};{end_lon},{end_lat}"
    url = f"{OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coordinates}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
    }

    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise RoutingError(
            "Routing service is unreachable. Try again in a moment."
        ) from exc
    except ValueError as exc:
        raise RoutingError("Routing service returned invalid JSON.") from exc

    if payload.get("code") != "Ok" or not payload.get("routes"):
        message = payload.get("message") or payload.get("code") or "NoRoute"
        raise RoutingError(f"Could not find a driving route ({message}).")

    route = payload["routes"][0]
    if not isinstance(route, dict):
        raise RoutingError("Routing service returned a malformed route object.")

    geometry = route.get("geometry") or {}
    if not isinstance(geometry, dict):
        raise RoutingError("Routing service returned malformed route geometry.")

    coords = geometry.get("coordinates") or []
    if not isinstance(coords, list) or not coords:
        raise RoutingError("Routing service returned a route without geometry.")

    cleaned_coords: list[list[float]] = []
    for point in coords:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise RoutingError("Routing service returned invalid geometry coordinates.")
        try:
            lon = float(point[0])
            lat = float(point[1])
        except (TypeError, ValueError) as exc:
            raise RoutingError(
                "Routing service returned non-numeric geometry coordinates."
            ) from exc
        cleaned_coords.append([lon, lat])

    try:
        distance_meters = float(route["distance"])
        duration_seconds = float(route.get("duration") or 0.0)
    except (KeyError, TypeError, ValueError) as exc:
        raise RoutingError(
            "Routing service returned a route without a valid distance/duration."
        ) from exc

    if distance_meters < 0 or duration_seconds < 0:
        raise RoutingError("Routing service returned negative distance or duration.")

    distance_miles = distance_meters / METERS_PER_MILE
    map_url = _build_map_url(start_lat, start_lon, end_lat, end_lon, cleaned_coords)

    return RouteResult(
        distance_miles=round(distance_miles, 2),
        duration_seconds=duration_seconds,
        geometry_coordinates=cleaned_coords,
        map_url=map_url,
    )


def _build_map_url(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    geometry_coordinates: list[list[float]],
) -> str:
    """OpenStreetMap link centered on the route with start/end markers."""
    lats = [start_lat, end_lat] + [c[1] for c in geometry_coordinates[:: max(len(geometry_coordinates) // 20, 1)]]
    lons = [start_lon, end_lon] + [c[0] for c in geometry_coordinates[:: max(len(geometry_coordinates) // 20, 1)]]
    south, north = min(lats), max(lats)
    west, east = min(lons), max(lons)
    # Small padding so markers aren't on the map edge.
    pad_lat = max((north - south) * 0.08, 0.15)
    pad_lon = max((east - west) * 0.08, 0.15)

    return (
        "https://www.openstreetmap.org/directions"
        f"?engine=fossgis_osrm_car"
        f"&route={start_lat}%2C{start_lon}%3B{end_lat}%2C{end_lon}"
        f"#map=7/{(south + north) / 2}/{(west + east) / 2}"
        f"&bbox={west - pad_lon}%2C{south - pad_lat}%2C{east + pad_lon}%2C{north + pad_lat}"
    )

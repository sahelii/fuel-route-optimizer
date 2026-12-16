"""Geometry helpers for route corridors (no external API calls)."""

from __future__ import annotations

import math
from dataclasses import dataclass

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 points, in miles."""
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


@dataclass(frozen=True)
class RoutePoint:
    latitude: float
    longitude: float
    distance_along_route_miles: float


def build_route_points(
    geometry_coordinates: list[list[float]],
    *,
    sample_every_miles: float = 5.0,
) -> list[RoutePoint]:
    """
    Convert OSRM [lon, lat] geometry into sampled points with cumulative mileage.

    Sampling keeps corridor checks fast without another routing API call.
    """
    if not geometry_coordinates:
        return []

    points: list[RoutePoint] = []
    prev_lon, prev_lat = geometry_coordinates[0]
    cumulative = 0.0
    points.append(RoutePoint(prev_lat, prev_lon, 0.0))
    since_sample = 0.0

    for lon, lat in geometry_coordinates[1:]:
        step = haversine_miles(prev_lat, prev_lon, lat, lon)
        cumulative += step
        since_sample += step
        if since_sample >= sample_every_miles:
            points.append(RoutePoint(lat, lon, cumulative))
            since_sample = 0.0
        prev_lat, prev_lon = lat, lon

    # Always keep the true end point.
    last_lon, last_lat = geometry_coordinates[-1]
    if not points or points[-1].latitude != last_lat or points[-1].longitude != last_lon:
        points.append(RoutePoint(last_lat, last_lon, cumulative))

    return points


def downsample_coordinates(
    geometry_coordinates: list[list[float]],
    *,
    max_points: int = 200,
) -> list[list[float]]:
    """Reduce GeoJSON coordinates for a compact API response."""
    if len(geometry_coordinates) <= max_points:
        return geometry_coordinates
    step = math.ceil(len(geometry_coordinates) / max_points)
    sampled = geometry_coordinates[::step]
    if sampled[-1] != geometry_coordinates[-1]:
        sampled.append(geometry_coordinates[-1])
    return sampled

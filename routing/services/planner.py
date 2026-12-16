"""End-to-end route + fuel planning (one OSRM call per request)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from django.conf import settings

from routing.geocoding import geocode_location
from routing.services.fuel import (
    FuelPlan,
    FuelPlanningError,
    find_stations_near_route,
    plan_fuel_stops,
)
from routing.services.geo import build_route_points, downsample_coordinates
from routing.services.osrm import RouteResult, RoutingError, get_driving_route


@dataclass(frozen=True)
class PlannedTrip:
    start: str
    finish: str
    start_coordinates: dict[str, float]
    finish_coordinates: dict[str, float]
    route: RouteResult
    fuel: FuelPlan
    route_geojson: dict

    def to_dict(self) -> dict:
        return {
            "start": {
                "label": self.start,
                "latitude": self.start_coordinates["latitude"],
                "longitude": self.start_coordinates["longitude"],
            },
            "finish": {
                "label": self.finish,
                "latitude": self.finish_coordinates["latitude"],
                "longitude": self.finish_coordinates["longitude"],
            },
            "route": {
                "distance_miles": self.route.distance_miles,
                "duration_hours": round(self.route.duration_seconds / 3600.0, 2),
                "map_url": self.route.map_url,
                "geometry": self.route_geojson,
            },
            "fuel": {
                "mpg": self.fuel.mpg,
                "max_range_miles": self.fuel.max_range_miles,
                "total_gallons": self.fuel.total_gallons,
                "total_cost_usd": self.fuel.total_cost_usd,
                "stops": [asdict(stop) for stop in self.fuel.stops],
            },
            "external_api_calls": {
                "osrm_route": 1,
                "geocoding": 0,
            },
        }


def plan_trip(start: str, finish: str) -> PlannedTrip:
    """
    Geocode locally, fetch one OSRM route, then choose fuel stops from DB prices.
    """
    start_lat, start_lon = geocode_location(start)
    finish_lat, finish_lon = geocode_location(finish)

    route = get_driving_route(start_lat, start_lon, finish_lat, finish_lon)

    sample_every = float(getattr(settings, "ROUTE_SAMPLE_EVERY_MILES", 5.0))
    route_points = build_route_points(
        route.geometry_coordinates,
        sample_every_miles=sample_every,
    )
    # Prefer sampled cumulative distance for consistency with station projection.
    total_miles = (
        route_points[-1].distance_along_route_miles
        if route_points
        else route.distance_miles
    )

    candidates = find_stations_near_route(route_points)
    fuel = plan_fuel_stops(candidates, total_distance_miles=total_miles)

    geojson = {
        "type": "LineString",
        "coordinates": downsample_coordinates(route.geometry_coordinates),
    }

    return PlannedTrip(
        start=start.strip(),
        finish=finish.strip(),
        start_coordinates={"latitude": start_lat, "longitude": start_lon},
        finish_coordinates={"latitude": finish_lat, "longitude": finish_lon},
        route=route,
        fuel=fuel,
        route_geojson=geojson,
    )


__all__ = [
    "PlannedTrip",
    "plan_trip",
    "RoutingError",
    "FuelPlanningError",
]

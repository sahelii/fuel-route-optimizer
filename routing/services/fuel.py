"""Cost-effective fuel stop selection along a route."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings

from routing.models import FuelStation
from routing.services.geo import RoutePoint, haversine_miles


@dataclass(frozen=True)
class RouteStation:
    station_id: int
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    retail_price: Decimal
    latitude: float
    longitude: float
    distance_along_route_miles: float
    detour_miles: float


@dataclass(frozen=True)
class FuelStop:
    station_id: int
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    retail_price: float
    latitude: float
    longitude: float
    distance_along_route_miles: float
    detour_miles: float
    gallons_purchased: float
    cost_usd: float


@dataclass(frozen=True)
class FuelPlan:
    stops: list[FuelStop]
    total_cost_usd: float
    total_gallons: float
    max_range_miles: float
    mpg: float


class FuelPlanningError(Exception):
    """Raised when a feasible fuel plan cannot be built."""


def find_stations_near_route(
    route_points: list[RoutePoint],
    *,
    corridor_miles: float | None = None,
) -> list[RouteStation]:
    """
    Load geocoded stations in the route bounding box and keep those near the polyline.

    All work is local DB + geometry — no extra map/routing API calls.
    """
    if len(route_points) < 2:
        return []

    corridor = corridor_miles
    if corridor is None:
        corridor = float(getattr(settings, "FUEL_CORRIDOR_MILES", 10.0))

    lats = [p.latitude for p in route_points]
    lons = [p.longitude for p in route_points]
    # ~69 miles per degree latitude; longitude scaled roughly at mid-lat.
    pad_deg = (corridor + 15.0) / 69.0
    mid_lat = (min(lats) + max(lats)) / 2.0
    lon_pad = pad_deg / max(math_cos_lat(mid_lat), 0.2)

    qs = (
        FuelStation.objects.exclude(latitude__isnull=True)
        .exclude(longitude__isnull=True)
        .filter(
            latitude__gte=min(lats) - pad_deg,
            latitude__lte=max(lats) + pad_deg,
            longitude__gte=min(lons) - lon_pad,
            longitude__lte=max(lons) + lon_pad,
        )
        .only(
            "id",
            "opis_id",
            "name",
            "address",
            "city",
            "state",
            "retail_price",
            "latitude",
            "longitude",
        )
    )

    nearby: list[RouteStation] = []
    for station in qs.iterator(chunk_size=1000):
        best = _nearest_route_point(station.latitude, station.longitude, route_points)
        if best is None:
            continue
        point, detour = best
        if detour > corridor:
            continue
        nearby.append(
            RouteStation(
                station_id=station.id,
                opis_id=station.opis_id,
                name=station.name,
                address=station.address,
                city=station.city,
                state=station.state,
                retail_price=station.retail_price,
                latitude=station.latitude,
                longitude=station.longitude,
                distance_along_route_miles=point.distance_along_route_miles,
                detour_miles=round(detour, 2),
            )
        )

    # One stop per OPIS id / near duplicate city price: keep cheapest at similar mile marker.
    nearby.sort(key=lambda s: (s.distance_along_route_miles, float(s.retail_price)))
    return _dedupe_nearby_stations(nearby)


def plan_fuel_stops(
    candidates: list[RouteStation],
    *,
    total_distance_miles: float,
    max_range_miles: float | None = None,
    mpg: float | None = None,
) -> FuelPlan:
    """
    Choose cost-effective fuel stops under a fixed vehicle range.

    Assumptions:
    - Vehicle starts with a full tank.
    - Each selected stop refills the tank to full.
    - Gallons purchased at a stop = miles driven since previous fill / mpg.
    - Final leg to the destination uses fuel already in the tank (no purchase
      counted at the destination unless a stop is required earlier).
    """
    max_range = float(
        max_range_miles
        if max_range_miles is not None
        else getattr(settings, "VEHICLE_MAX_RANGE_MILES", 500)
    )
    miles_per_gallon = float(
        mpg if mpg is not None else getattr(settings, "VEHICLE_MPG", 10)
    )
    if total_distance_miles <= 0:
        return FuelPlan([], 0.0, 0.0, max_range, miles_per_gallon)

    # If the whole trip fits in one tank, buy all fuel conceptually at the cheapest
    # on-route station when available; otherwise report fuel needed with $0 stops
    # and a note via empty stops (total still computed from average... better: use
    # cheapest station in corridor if any, else estimate is not possible without price).
    stations = sorted(candidates, key=lambda s: s.distance_along_route_miles)

    if total_distance_miles <= max_range:
        return _single_tank_plan(stations, total_distance_miles, max_range, miles_per_gallon)

    stops: list[FuelStop] = []
    position = 0.0
    fuel_miles = max_range
    total_cost = 0.0
    total_gallons = 0.0
    safety = 0

    while position + fuel_miles < total_distance_miles:
        safety += 1
        if safety > 10_000:
            raise FuelPlanningError("Fuel planner failed to converge.")

        reach = position + fuel_miles
        reachable = [
            s
            for s in stations
            if position < s.distance_along_route_miles <= reach
        ]
        if not reachable:
            raise FuelPlanningError(
                "Cannot complete the trip with a 500-mile range: "
                "no fuel station is reachable before the tank is empty."
            )
        reachable.sort(key=lambda s: s.distance_along_route_miles)

        chosen = _choose_next_stop(reachable, reach)
        miles_driven = chosen.distance_along_route_miles - position
        gallons = miles_driven / miles_per_gallon
        cost = gallons * float(chosen.retail_price)

        stops.append(
            FuelStop(
                station_id=chosen.station_id,
                opis_id=chosen.opis_id,
                name=chosen.name,
                address=chosen.address,
                city=chosen.city,
                state=chosen.state,
                retail_price=round(float(chosen.retail_price), 5),
                latitude=chosen.latitude,
                longitude=chosen.longitude,
                distance_along_route_miles=round(chosen.distance_along_route_miles, 2),
                detour_miles=chosen.detour_miles,
                gallons_purchased=round(gallons, 2),
                cost_usd=round(cost, 2),
            )
        )
        total_cost += cost
        total_gallons += gallons
        fuel_miles = max_range
        position = chosen.distance_along_route_miles

    # Fuel consumed on the final leg was purchased at the last stop (or initial tank).
    # Charge the remaining trip distance against the last fill price when we stopped;
    # if never stopped but somehow exited the loop, nothing left to charge.
    remaining = total_distance_miles - position
    if remaining > 1e-6 and stops:
        gallons = remaining / miles_per_gallon
        price = stops[-1].retail_price
        cost = gallons * price
        # Fold final leg gallons into the last stop purchase for a coherent total.
        last = stops[-1]
        stops[-1] = FuelStop(
            station_id=last.station_id,
            opis_id=last.opis_id,
            name=last.name,
            address=last.address,
            city=last.city,
            state=last.state,
            retail_price=last.retail_price,
            latitude=last.latitude,
            longitude=last.longitude,
            distance_along_route_miles=last.distance_along_route_miles,
            detour_miles=last.detour_miles,
            gallons_purchased=round(last.gallons_purchased + gallons, 2),
            cost_usd=round(last.cost_usd + cost, 2),
        )
        total_cost += cost
        total_gallons += gallons
    elif remaining > 1e-6 and not stops:
        # Started full and never stopped — initial tank covers the trip.
        # Still report gallons/cost using cheapest nearby station if present.
        return _single_tank_plan(stations, total_distance_miles, max_range, miles_per_gallon)

    return FuelPlan(
        stops=stops,
        total_cost_usd=round(total_cost, 2),
        total_gallons=round(total_gallons, 2),
        max_range_miles=max_range,
        mpg=miles_per_gallon,
    )


def _single_tank_plan(
    stations: list[RouteStation],
    total_distance_miles: float,
    max_range: float,
    mpg: float,
) -> FuelPlan:
    gallons = total_distance_miles / mpg
    if not stations:
        # No priced stop on route; report gallons with unknown market price as 0 cost
        # is misleading — use a clear zero-stop plan and let the API document it.
        return FuelPlan([], 0.0, round(gallons, 2), max_range, mpg)

    # Optional top-up at the cheapest on-route station (still within one tank).
    best = min(stations, key=lambda s: (float(s.retail_price), s.distance_along_route_miles))
    if best.distance_along_route_miles > max_range:
        return FuelPlan([], 0.0, round(gallons, 2), max_range, mpg)

    cost = gallons * float(best.retail_price)
    stop = FuelStop(
        station_id=best.station_id,
        opis_id=best.opis_id,
        name=best.name,
        address=best.address,
        city=best.city,
        state=best.state,
        retail_price=round(float(best.retail_price), 5),
        latitude=best.latitude,
        longitude=best.longitude,
        distance_along_route_miles=round(best.distance_along_route_miles, 2),
        detour_miles=best.detour_miles,
        gallons_purchased=round(gallons, 2),
        cost_usd=round(cost, 2),
    )
    return FuelPlan([stop], round(cost, 2), round(gallons, 2), max_range, mpg)


def _choose_next_stop(reachable: list[RouteStation], reach_miles: float) -> RouteStation:
    """
    Cost-aware greedy choice:

    1. Prefer the cheapest station in range.
    2. If several share that price, pick the farthest (covers more ground).
    3. Bias slightly toward stations in the later part of the reach window so we
       do not refuel earlier than necessary at the same price.
    """
    min_price = min(float(s.retail_price) for s in reachable)
    cheapest = [s for s in reachable if float(s.retail_price) <= min_price + 1e-9]

    # Among cheapest, prefer stops in the far half of remaining reach when possible.
    far_threshold = reach_miles - (reach_miles - reachable[0].distance_along_route_miles) * 0.35
    far_cheap = [s for s in cheapest if s.distance_along_route_miles >= far_threshold]
    pool = far_cheap or cheapest
    return max(pool, key=lambda s: s.distance_along_route_miles)


def _nearest_route_point(
    lat: float,
    lon: float,
    route_points: list[RoutePoint],
) -> tuple[RoutePoint, float] | None:
    best_point = None
    best_detour = float("inf")
    for point in route_points:
        detour = haversine_miles(lat, lon, point.latitude, point.longitude)
        if detour < best_detour:
            best_detour = detour
            best_point = point
    if best_point is None:
        return None
    return best_point, best_detour


def _dedupe_nearby_stations(stations: list[RouteStation]) -> list[RouteStation]:
    """Keep the cheapest station when several sit within ~5 miles along the route."""
    if not stations:
        return []
    kept: list[RouteStation] = []
    for station in stations:
        if not kept:
            kept.append(station)
            continue
        prev = kept[-1]
        if abs(station.distance_along_route_miles - prev.distance_along_route_miles) < 5.0:
            if float(station.retail_price) < float(prev.retail_price):
                kept[-1] = station
            continue
        kept.append(station)
    return kept


def math_cos_lat(lat: float) -> float:
    import math

    return math.cos(math.radians(lat))

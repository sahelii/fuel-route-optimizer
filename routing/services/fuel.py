"""Cost-effective fuel-stop selection along a route.

Stops are required only when the destination is beyond remaining range.
Among reachable stations that can still finish the trip, pick the cheapest
(ties → farthest). This is cost-effective for required fuel-ups; it is not
claimed as a globally optimal purchase schedule.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import asdict, dataclass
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
    geocode_precision: str = "city"


@dataclass(frozen=True)
class FuelPlan:
    """
    total_cost_usd = actual pump spend after departure (can be 0).
    estimated_trip_fuel_cost_usd = optional what-if priced at a recommended station.
    """

    stops: list[FuelStop]
    total_cost_usd: float
    estimated_trip_fuel_cost_usd: float | None
    recommended_station: FuelStop | None
    gallons_consumed: float
    gallons_purchased: float
    tank_capacity_gallons: float
    max_range_miles: float
    mpg: float
    assumptions: dict

    @property
    def total_gallons(self) -> float:
        return self.gallons_consumed


class FuelPlanningError(Exception):
    """Raised when a feasible fuel plan cannot be built."""


def find_stations_near_route(
    route_points: list[RoutePoint],
    *,
    corridor_miles: float | None = None,
) -> list[RouteStation]:
    """Keep stations near the route polyline (city-level coordinates)."""
    if len(route_points) < 2:
        return []

    corridor = corridor_miles
    if corridor is None:
        corridor = float(getattr(settings, "FUEL_CORRIDOR_MILES", 10.0))

    lats = [p.latitude for p in route_points]
    lons = [p.longitude for p in route_points]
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
    Feasibility-aware greedy planner.

    Pump accounting (starts with a full tank already owned):
    - Drive using fuel already in the tank until a required stop.
    - At each required stop, purchase only the gallons burned since the previous
      fill, capped at tank capacity.
    - After the last stop, drive to the destination on fuel already in the tank.
    """
    try:
        total_distance_miles = float(total_distance_miles)
    except (TypeError, ValueError) as exc:
        raise ValueError("total_distance_miles must be a finite number.") from exc

    try:
        max_range = float(
            max_range_miles
            if max_range_miles is not None
            else getattr(settings, "VEHICLE_MAX_RANGE_MILES", 500)
        )
        miles_per_gallon = float(
            mpg if mpg is not None else getattr(settings, "VEHICLE_MPG", 10)
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("max_range_miles and mpg must be finite numbers.") from exc

    if not math.isfinite(total_distance_miles):
        raise ValueError("total_distance_miles must be a finite number.")
    if not math.isfinite(max_range):
        raise ValueError("max_range_miles must be a finite number.")
    if not math.isfinite(miles_per_gallon):
        raise ValueError("mpg must be a finite number.")
    if total_distance_miles < 0:
        raise ValueError("total_distance_miles cannot be negative.")
    if max_range <= 0:
        raise ValueError("max_range_miles must be positive.")
    if miles_per_gallon <= 0:
        raise ValueError("mpg must be positive.")

    tank_capacity_gallons = max_range / miles_per_gallon
    gallons_consumed = (
        0.0 if total_distance_miles <= 0 else total_distance_miles / miles_per_gallon
    )
    assumptions = _base_assumptions(max_range, miles_per_gallon, tank_capacity_gallons)

    if total_distance_miles <= 0:
        return FuelPlan(
            stops=[],
            total_cost_usd=0.0,
            estimated_trip_fuel_cost_usd=None,
            recommended_station=None,
            gallons_consumed=0.0,
            gallons_purchased=0.0,
            tank_capacity_gallons=tank_capacity_gallons,
            max_range_miles=max_range,
            mpg=miles_per_gallon,
            assumptions={
                **assumptions,
                "optimization": "feasibility_aware_greedy",
                "globally_optimal": False,
                "required_stops": 0,
            },
        )

    stations = sorted(candidates, key=lambda s: s.distance_along_route_miles)
    station_miles = [s.distance_along_route_miles for s in stations]

    if total_distance_miles <= max_range:
        return _short_trip_plan(
            stations,
            gallons_consumed=gallons_consumed,
            max_range=max_range,
            mpg=miles_per_gallon,
            tank_capacity_gallons=tank_capacity_gallons,
            assumptions=assumptions,
        )

    stations_reaching_dest = precompute_stations_reaching_destination(
        stations, total_distance_miles, max_range
    )

    stops: list[FuelStop] = []
    position = 0.0
    fuel_miles = max_range
    total_cost = 0.0
    gallons_purchased = 0.0
    safety = 0

    while position + fuel_miles < total_distance_miles - 1e-6:
        safety += 1
        if safety > 10_000:
            raise FuelPlanningError("Fuel planner failed to converge.")

        reach = position + fuel_miles
        reachable = _stations_in_mile_window(
            stations, station_miles, lo_exclusive=position, hi_inclusive=reach
        )
        if not reachable:
            raise FuelPlanningError(
                "Cannot complete the trip with a 500-mile range: "
                "no fuel station is reachable before the tank is empty."
            )

        feasible = [s for s in reachable if s.station_id in stations_reaching_dest]
        if not feasible:
            raise FuelPlanningError(
                "No reachable fuel station provides a feasible "
                "path to the destination."
            )
        chosen = _choose_next_stop(feasible, position=position, max_range=max_range)

        miles_driven = chosen.distance_along_route_miles - position
        gallons = min(miles_driven / miles_per_gallon, tank_capacity_gallons)
        cost = gallons * float(chosen.retail_price)

        stops.append(_to_fuel_stop(chosen, gallons, cost))
        total_cost += cost
        gallons_purchased += gallons
        fuel_miles = max_range
        position = chosen.distance_along_route_miles

    recommended, used_beyond_range_fallback = _cheapest_station(stations, max_range)
    estimated = None
    if recommended is not None:
        estimated = round(gallons_consumed * float(recommended.retail_price), 2)

    assumptions = {
        **assumptions,
        "optimization": "feasibility_aware_greedy",
        "globally_optimal": False,
        "required_stops": len(stops),
        "final_leg_purchased": False,
        "recommended_used_beyond_range_fallback": used_beyond_range_fallback,
        "note": (
            "total_cost_usd is pump spend at required stops after departure. "
            "A stop is added only when the destination is beyond remaining range. "
            "The final leg is not an extra purchase. gallons_purchased may be "
            "less than gallons_consumed because the trip starts with a full tank."
        ),
    }

    return FuelPlan(
        stops=stops,
        total_cost_usd=round(total_cost, 2),
        estimated_trip_fuel_cost_usd=estimated,
        recommended_station=(
            _to_fuel_stop(
                recommended,
                gallons_consumed,
                gallons_consumed * float(recommended.retail_price),
            )
            if recommended is not None
            else None
        ),
        gallons_consumed=round(gallons_consumed, 2),
        gallons_purchased=round(gallons_purchased, 2),
        tank_capacity_gallons=tank_capacity_gallons,
        max_range_miles=max_range,
        mpg=miles_per_gallon,
        assumptions=assumptions,
    )


def _stations_in_mile_window(
    stations: list[RouteStation],
    station_miles: list[float],
    *,
    lo_exclusive: float,
    hi_inclusive: float,
) -> list[RouteStation]:
    """Return stations with mile marker in (lo_exclusive, hi_inclusive] via bisect."""
    left = bisect.bisect_right(station_miles, lo_exclusive)
    right = bisect.bisect_right(station_miles, hi_inclusive + 1e-9)
    return stations[left:right]


def precompute_stations_reaching_destination(
    stations: list[RouteStation],
    destination_miles: float,
    max_range: float,
) -> set[int]:
    """
    Station IDs from which the destination is reachable with full refills.

    Single O(n) right-to-left pass (deque of "good" landing stations). After this,
    each candidate check is O(1) — filtering k reachable stops is O(k), not O(k·n).
    """
    from collections import deque

    miles = [s.distance_along_route_miles for s in stations]
    n = len(miles)
    good: deque[int] = deque()
    reaching: set[int] = set()

    for i in range(n - 1, -1, -1):
        while good and miles[good[-1]] > miles[i] + max_range + 1e-9:
            good.pop()
        if miles[i] + max_range >= destination_miles - 1e-9 or good:
            reaching.add(stations[i].station_id)
            good.appendleft(i)
    return reaching


def can_reach_destination(
    position: float,
    station_miles_sorted: list[float],
    destination_miles: float,
    max_range: float,
) -> bool:
    """
    O(n) jump-game from an arbitrary position (used in unit tests / ad-hoc checks).

    Planning uses `precompute_stations_reaching_destination` once instead of
    calling this per candidate (which would be O(k·n) overall).
    """
    if position + max_range >= destination_miles - 1e-9:
        return True

    miles = [m for m in station_miles_sorted if m > position]
    current_end = position + max_range
    idx = 0
    n = len(miles)

    while current_end < destination_miles - 1e-9:
        next_end = current_end
        advanced = False
        while idx < n and miles[idx] <= current_end + 1e-9:
            next_end = max(next_end, miles[idx] + max_range)
            idx += 1
            advanced = True
        if not advanced or next_end <= current_end + 1e-9:
            return False
        current_end = next_end
    return True


def _short_trip_plan(
    stations: list[RouteStation],
    *,
    gallons_consumed: float,
    max_range: float,
    mpg: float,
    tank_capacity_gallons: float,
    assumptions: dict,
) -> FuelPlan:
    """
    No required pump stops: the starting full tank covers the trip.

    total_cost_usd = 0 (actual money spent at pumps after departure).
    estimated_trip_fuel_cost_usd = what-if cost if all consumed fuel were priced
    at the cheapest on-route station (not actual spend).
    """
    recommended, used_beyond_range_fallback = _cheapest_station(stations, max_range)
    estimated = None
    recommended_stop = None
    if recommended is not None:
        estimated = round(gallons_consumed * float(recommended.retail_price), 2)
        recommended_stop = _to_fuel_stop(
            recommended,
            gallons_consumed,
            gallons_consumed * float(recommended.retail_price),
        )

    note = (
        "Trip fits in the starting full tank, so actual pump spend is $0. "
        "estimated_trip_fuel_cost_usd (if present) prices gallons_consumed "
        "at the cheapest on-route station as a hypothetical reference only."
    )
    if used_beyond_range_fallback:
        note += (
            " No station lay within the initial tank range; recommendation "
            "fell back to the cheapest station anywhere on the corridor."
        )
    elif recommended is None:
        note += " No on-route stations were available for a price estimate."

    return FuelPlan(
        stops=[],
        total_cost_usd=0.0,
        estimated_trip_fuel_cost_usd=estimated,
        recommended_station=recommended_stop,
        gallons_consumed=round(gallons_consumed, 2),
        gallons_purchased=0.0,
        tank_capacity_gallons=tank_capacity_gallons,
        max_range_miles=max_range,
        mpg=mpg,
        assumptions={
            **assumptions,
            "optimization": "feasibility_aware_greedy",
            "globally_optimal": False,
            "required_stops": 0,
            "recommended_used_beyond_range_fallback": used_beyond_range_fallback,
            "note": note,
        },
    )


def _base_assumptions(max_range: float, mpg: float, tank_capacity_gallons: float) -> dict:
    return {
        "starts_with_full_tank": True,
        "max_range_miles": max_range,
        "mpg": mpg,
        "tank_capacity_gallons": tank_capacity_gallons,
        "station_geocode_precision": "city",
        "station_geocode_note": (
            "CSV rows have no lat/lon; stations are placed at their city centroid. "
            "Markers are approximate, not street-level exit locations."
        ),
        "cost_model": (
            "total_cost_usd = gallons purchased at required stops after departure. "
            "Each refill equals miles since the last fill / mpg, capped at tank "
            "capacity. The starting tank is already owned. The final leg after "
            "the last stop is not an additional purchase. "
            "estimated_trip_fuel_cost_usd is a separate hypothetical reference."
        ),
        "algorithm": (
            "Feasibility-aware greedy. Precompute which stations can reach the "
            "destination in one O(n) pass. Each refill step uses bisect on sorted "
            "mile markers to fetch stations in the current range window, then "
            "picks the cheapest feasible station (ties → farthest). Stops are "
            "added only when the destination is beyond remaining range. After a "
            "refill, stations closer than the minimum stop spacing are skipped "
            "unless no farther feasible station is reachable."
        ),
    }


def _choose_next_stop(
    candidates: list[RouteStation],
    *,
    position: float,
    max_range: float,
) -> RouteStation:
    """
    Pick the cheapest feasible station, preferring a real driving hop.

    After a refill the tank is full, so a stop a few miles later is not useful.
    If every feasible station is inside the spacing window, keep the original
    cheapest choice so sparse corridors still work.
    """
    spacing = float(getattr(settings, "FUEL_MIN_STOP_SPACING_MILES", 100))
    spacing = min(max(spacing, 0.0), max_range)
    progressed = [
        station
        for station in candidates
        if station.distance_along_route_miles + 1e-9 >= position + spacing
    ]
    pool = progressed or candidates
    min_price = min(float(s.retail_price) for s in pool)
    cheapest = [s for s in pool if abs(float(s.retail_price) - min_price) < 1e-9]
    return max(cheapest, key=lambda s: s.distance_along_route_miles)


def _cheapest_station(
    stations: list[RouteStation],
    max_range: float,
) -> tuple[RouteStation | None, bool]:
    """
    Pick a reference station for estimated trip fuel cost.

    Prefer the cheapest station within the initial tank range (0, max_range].
    If none exist there, fall back to the cheapest station anywhere on the
    corridor list and set the fallback flag to True.
    """
    if not stations:
        return None, False
    within_range = [
        s for s in stations if 0 < s.distance_along_route_miles <= max_range + 1e-9
    ]
    if within_range:
        return (
            min(within_range, key=lambda s: (float(s.retail_price), s.distance_along_route_miles)),
            False,
        )
    return (
        min(stations, key=lambda s: (float(s.retail_price), s.distance_along_route_miles)),
        True,
    )


def _to_fuel_stop(station: RouteStation, gallons: float, cost: float) -> FuelStop:
    return FuelStop(
        station_id=station.station_id,
        opis_id=station.opis_id,
        name=station.name,
        address=station.address,
        city=station.city,
        state=station.state,
        retail_price=round(float(station.retail_price), 5),
        latitude=station.latitude,
        longitude=station.longitude,
        distance_along_route_miles=round(station.distance_along_route_miles, 2),
        detour_miles=station.detour_miles,
        gallons_purchased=round(gallons, 2),
        cost_usd=round(cost, 2),
        geocode_precision="city",
    )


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


def fuel_stop_to_dict(stop: FuelStop | None) -> dict | None:
    if stop is None:
        return None
    return asdict(stop)

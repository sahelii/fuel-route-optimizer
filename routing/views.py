from __future__ import annotations

import json
from urllib.parse import urlencode

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from routing.services.fuel import FuelPlanningError
from routing.services.osrm import RoutingError
from routing.services.planner import PlannedTrip, plan_trip


def _parse_endpoints(request):
    start = (request.GET.get("start") or "").strip()
    finish = (request.GET.get("finish") or "").strip()
    if not start or not finish:
        return None, None, JsonResponse(
            {
                "error": 'Query params "start" and "finish" are required '
                '(example: start=Chicago, IL&finish=Dallas, TX).'
            },
            status=400,
        )
    return start, finish, None


def _plan_or_error(start: str, finish: str):
    try:
        return plan_trip(start, finish), None
    except ValueError as exc:
        return None, JsonResponse({"error": str(exc)}, status=400)
    except RoutingError as exc:
        return None, JsonResponse({"error": str(exc)}, status=502)
    except FuelPlanningError as exc:
        return None, JsonResponse({"error": str(exc)}, status=422)


def _map_page_url(request, start: str, finish: str) -> str:
    query = urlencode({"start": start, "finish": finish})
    return request.build_absolute_uri(f"/api/route/map/?{query}")


def _enrich(trip: PlannedTrip, request, start: str, finish: str) -> dict:
    payload = trip.to_dict()
    map_page = _map_page_url(request, start, finish)
    payload["route"]["map_page_url"] = map_page
    # Prefer the interactive map (route + fuel markers) as the primary map link.
    payload["route"]["map_url"] = map_page
    payload["route"]["openstreetmap_directions_url"] = trip.route.map_url
    return payload


@require_GET
def route_api(request):
    """
    GET /api/route/?start=Chicago,%20IL&finish=Dallas,%20TX

    Returns route map data, optimal fuel stops, and total fuel cost.
    """
    start, finish, error = _parse_endpoints(request)
    if error:
        return error

    trip, error = _plan_or_error(start, finish)
    if error:
        return error

    return JsonResponse(_enrich(trip, request, start, finish))


@require_GET
def route_map(request):
    """
    GET /api/route/map/?start=Chicago,%20IL&finish=Dallas,%20TX

    Interactive Leaflet map with the route and fuel-stop markers.
    """
    start, finish, error = _parse_endpoints(request)
    if error:
        return error

    trip, error = _plan_or_error(start, finish)
    if error:
        return error

    payload = _enrich(trip, request, start, finish)
    return render(
        request,
        "routing/route_map.html",
        {
            "start": start,
            "finish": finish,
            "distance_miles": payload["route"]["distance_miles"],
            "duration_hours": payload["route"]["duration_hours"],
            "total_cost_usd": payload["fuel"]["total_cost_usd"],
            "total_gallons": payload["fuel"]["total_gallons"],
            "mpg": payload["fuel"]["mpg"],
            "stops": payload["fuel"]["stops"],
            "trip_json": json.dumps(payload),
        },
    )


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})

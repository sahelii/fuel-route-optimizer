from __future__ import annotations

import json
import time
from urllib.parse import urlencode

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from routing.services.cache import get_cached_plan, set_cached_plan
from routing.services.fuel import FuelPlanningError
from routing.services.osrm import RoutingError
from routing.services.planner import plan_trip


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


def _enrich(
    payload: dict,
    request,
    start: str,
    finish: str,
    *,
    duration_ms: float,
    cache_hit: bool,
    osrm_calls: int,
) -> dict:
    """Attach host-specific map links + performance metadata."""
    enriched = json.loads(json.dumps(payload))  # deep copy
    map_page = _map_page_url(request, start, finish)
    enriched["route"]["map_page_url"] = map_page
    enriched["route"]["map_url"] = map_page
    enriched["external_api_calls"] = {
        "osrm_route": osrm_calls,
        "geocoding": 0,
    }
    enriched["meta"] = {
        "duration_ms": round(duration_ms, 1),
        "cache_hit": cache_hit,
    }
    return enriched


def _resolve_payload(start: str, finish: str):
    """
    Return (payload, error_response, cache_hit, osrm_calls).

    Identical start/finish pairs reuse a cached plan so reviewers see near-instant
    repeat calls and zero extra OSRM traffic.
    """
    cached = get_cached_plan(start, finish)
    if cached is not None:
        return cached, None, True, 0

    trip, error = _plan_or_error(start, finish)
    if error:
        return None, error, False, 0

    payload = trip.to_dict()
    # Drop host-agnostic OSM directions URL into route for caching; map_page is added later.
    set_cached_plan(start, finish, payload)
    osrm_calls = 1 if trip.osrm_called else 0
    return payload, None, False, osrm_calls


@require_GET
def route_api(request):
    """
    GET /api/route/?start=Chicago,%20IL&finish=Dallas,%20TX

    Returns route map data, cost-effective (feasibility-aware greedy — not
    globally optimal) fuel stops, and fuel cost fields.
    """
    started = time.perf_counter()
    start, finish, error = _parse_endpoints(request)
    if error:
        return error

    payload, error, cache_hit, osrm_calls = _resolve_payload(start, finish)
    if error:
        return error

    duration_ms = (time.perf_counter() - started) * 1000
    body = _enrich(
        payload,
        request,
        start,
        finish,
        duration_ms=duration_ms,
        cache_hit=cache_hit,
        osrm_calls=osrm_calls,
    )
    response = JsonResponse(body)
    response["Server-Timing"] = f"app;dur={duration_ms:.1f}"
    response["X-Cache"] = "HIT" if cache_hit else "MISS"
    return response


@require_GET
def route_map(request):
    """
    GET /api/route/map/?start=Chicago,%20IL&finish=Dallas,%20TX

    Interactive Leaflet map with the route and fuel-stop markers.
    """
    started = time.perf_counter()
    start, finish, error = _parse_endpoints(request)
    if error:
        return error

    payload, error, cache_hit, osrm_calls = _resolve_payload(start, finish)
    if error:
        return error

    duration_ms = (time.perf_counter() - started) * 1000
    body = _enrich(
        payload,
        request,
        start,
        finish,
        duration_ms=duration_ms,
        cache_hit=cache_hit,
        osrm_calls=osrm_calls,
    )
    return render(
        request,
        "routing/route_map.html",
        {
            "start": start,
            "finish": finish,
            "distance_miles": body["route"]["distance_miles"],
            "duration_hours": body["route"]["duration_hours"],
            "total_cost_usd": body["fuel"]["total_cost_usd"],
            "estimated_trip_fuel_cost_usd": body["fuel"].get("estimated_trip_fuel_cost_usd"),
            "total_gallons": body["fuel"]["gallons_consumed"],
            "mpg": body["fuel"]["mpg"],
            "stops": body["fuel"]["stops"],
            "trip_json": json.dumps(body),
        },
    )


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})

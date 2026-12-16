from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from routing.services.fuel import FuelPlanningError
from routing.services.osrm import RoutingError
from routing.services.planner import plan_trip


@require_GET
def route_api(request):
    """
    GET /api/route/?start=Chicago,%20IL&finish=Dallas,%20TX

    Returns route map data, optimal fuel stops, and total fuel cost.
    """
    start = (request.GET.get("start") or "").strip()
    finish = (request.GET.get("finish") or "").strip()

    if not start or not finish:
        return JsonResponse(
            {
                "error": 'Query params "start" and "finish" are required '
                '(example: start=Chicago, IL&finish=Dallas, TX).'
            },
            status=400,
        )

    try:
        trip = plan_trip(start, finish)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except RoutingError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    except FuelPlanningError as exc:
        return JsonResponse({"error": str(exc)}, status=422)

    return JsonResponse(trip.to_dict())


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})

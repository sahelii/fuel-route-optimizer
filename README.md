# Fuel Route Optimizer

Django API that plans a driving route between two US cities and suggests cost-effective fuel stops from a truck-stop price dataset.

## Stack

- Python 3.12+ / Django 5.2
- SQLite for station storage
- [OSRM](https://project-osrm.org/) for routing (one call per uncached request)
- Leaflet map page for route + stop markers

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_stations --clear
python manage.py runserver
```

If `python manage.py` says Django is missing, the virtualenv is not active. Use:

```bash
.venv/bin/python manage.py runserver
```

Optional: `docker compose up --build`

## API

| Endpoint | Description |
|----------|-------------|
| `GET /api/health/` | Liveness |
| `GET /api/route/?start=City,%20ST&finish=City,%20ST` | Route, fuel stops, costs |
| `GET /api/route/map/?start=...&finish=...` | Interactive map |

Example:

```bash
curl "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"
```

### Response fields (fuel)

| Field | Meaning |
|-------|---------|
| `total_cost_usd` | Pump spend at required stops after departure |
| `gallons_consumed` | `distance / mpg` |
| `gallons_purchased` | Gallons bought at required stops |
| `estimated_trip_fuel_cost_usd` | Hypothetical reference only |
| `stops` | Required refuel stops (empty if the trip fits in one tank) |
| `assumptions` | Tank, geocoding, and algorithm notes |

Vehicle defaults: **500-mile** range, **10 mpg**. Starting **full tank** is our assumption (assessment only gave range/MPG); it is disclosed in `fuel.assumptions`.

A Postman collection is in `postman/`.

### Example response (truncated)

```json
{
  "route": {
    "distance_miles": 913.41,
    "map_url": "http://127.0.0.1:8000/api/route/map/?start=Chicago%2C+IL&finish=Dallas%2C+TX"
  },
  "fuel": {
    "mpg": 10.0,
    "max_range_miles": 500.0,
    "tank_capacity_gallons": 50.0,
    "gallons_consumed": 91.35,
    "gallons_purchased": 57.9,
    "total_cost_usd": 167.84,
    "estimated_trip_fuel_cost_usd": 264.81,
    "stops": [
      {
        "name": "QUIKTRIP #605",
        "city": "Saint Louis",
        "state": "MO",
        "retail_price": 2.899,
        "distance_along_route_miles": 302.01,
        "gallons_purchased": 30.2,
        "cost_usd": 87.55,
        "geocode_precision": "city"
      },
      {
        "name": "RAPID ROBERTS #122",
        "city": "Joplin",
        "state": "MO",
        "retail_price": 2.899,
        "distance_along_route_miles": 578.97,
        "gallons_purchased": 27.7,
        "cost_usd": 80.29,
        "geocode_precision": "city"
      }
    ],
    "assumptions": {
      "starts_with_full_tank": true,
      "globally_optimal": false,
      "station_geocode_precision": "city"
    }
  },
  "external_api_calls": {"osrm_route": 1, "geocoding": 0},
  "meta": {"duration_ms": 1800.0, "cache_hit": false}
}
```

`total_cost_usd` is actual pump spend at required stops; `estimated_trip_fuel_cost_usd` is hypothetical. Short trips can return `stops: []` and `total_cost_usd: 0`.

## Approach

1. Resolve start/finish with a local US cities file (no geocoding API)
2. Fetch the drive route once from OSRM
3. Keep truck stops near the route corridor (from the imported CSV)
4. Add a stop only when the destination is beyond remaining range; pick the cheapest feasible reachable station, skipping tiny hop stops after a refill
5. Cache identical start/finish pairs in-process

**Limitation:** station coordinates are **city-level** (CSV has no lat/lon), so map pins and corridor placement are approximate — same-city stops can overlap. See [DESIGN.md](DESIGN.md).

## Tests

```bash
python manage.py test routing
```

## Layout

```
config/           Django project
routing/          API, models, fuel planner, OSRM client
data/             fuel-prices.csv, us_cities.csv
postman/          example requests
```

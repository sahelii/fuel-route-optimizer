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
| `total_cost_usd` | Actual pump spend after departure |
| `gallons_consumed` | `distance / mpg` |
| `gallons_purchased` | Gallons bought at required stops |
| `estimated_trip_fuel_cost_usd` | Hypothetical reference only |
| `stops` | Required refuel stops (empty if the trip fits in one tank) |
| `assumptions` | Tank, geocoding, and algorithm notes |

Vehicle defaults: **500-mile** range, **10 mpg**, starts with a **full tank**.

A Postman collection is in `postman/`.

## Approach

1. Resolve start/finish with a local US cities file (no geocoding API)
2. Fetch the drive route once from OSRM
3. Keep truck stops near the route corridor (from the imported CSV)
4. Pick stops with a feasibility-aware greedy (cheapest feasible reachable stop; not a global optimum)
5. Cache identical start/finish pairs in-process

Station coordinates are **city-level** because the price CSV has no lat/lon. Details and trade-offs are in [DESIGN.md](DESIGN.md).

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

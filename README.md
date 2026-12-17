# Fuel Route Optimizer

Django API that plans a USA driving route and suggests **cost-effective fuel stops** using OPIS truck-stop prices.

## Features

- Start / finish as `"City, ST"` (USA)
- Route + interactive map (Leaflet) with **fuel-stop markers**
- Free **OSRM** routing — **1 external call** per request (0 on cache hit)
- Offline city geocoding (no geocoding API)
- Fuel stops under a **500-mile** range at **10 MPG**
- Total fuel cost from the provided price CSV
- Response timing (`meta.duration_ms`, `Server-Timing`) + route cache
- Postman collection, Docker, CI, and [DESIGN.md](DESIGN.md)

## Stack

- Python 3.12+
- Django 5.2
- OSRM public demo: `https://router.project-osrm.org`
- SQLite for local station storage
- Leaflet + OpenStreetMap tiles for the map page

## Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_stations --clear
python manage.py runserver
```

### Docker (optional)

```bash
docker compose up --build
# API: http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX
```

Import the Postman collection from `postman/Fuel_Route_Optimizer.postman_collection.json`.

## API

### `GET /api/health/`

```json
{"status": "ok"}
```

### `GET /api/route/?start=Chicago,%20IL&finish=Dallas,%20TX`

Returns JSON: route geometry, map links, fuel stops, total cost.

| Param    | Example        | Description        |
|----------|----------------|--------------------|
| `start`  | `Chicago, IL`  | Origin city/state  |
| `finish` | `Dallas, TX`   | Destination        |

```bash
curl "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"
```

### `GET /api/route/map/?start=Chicago,%20IL&finish=Dallas,%20TX`

Interactive map: route line + start/finish + fuel stops. Open in a browser (also returned as `route.map_url` in the JSON).

### Postman

1. Method: `GET`
2. URL: `http://127.0.0.1:8000/api/route/`
3. Params: `start` = `Chicago, IL`, `finish` = `Dallas, TX`
4. Send → check `fuel.stops`, `fuel.total_cost_usd`, `meta.duration_ms`
5. Send the **same** request again → `meta.cache_hit: true`, `external_api_calls.osrm_route: 0`
6. Open `route.map_url` in a browser to show the map with fuel markers

**Response (shape)**

```json
{
  "start": {"label": "Chicago, IL", "latitude": 41.88, "longitude": -87.61},
  "finish": {"label": "Dallas, TX", "latitude": 32.99, "longitude": -96.79},
  "route": {
    "distance_miles": 913.41,
    "duration_hours": 17.1,
    "map_url": "http://127.0.0.1:8000/api/route/map/?start=Chicago%2C+IL&finish=Dallas%2C+TX",
    "map_page_url": "http://127.0.0.1:8000/api/route/map/?start=Chicago%2C+IL&finish=Dallas%2C+TX",
    "openstreetmap_directions_url": "https://www.openstreetmap.org/directions?...",
    "geometry": {"type": "LineString", "coordinates": [[-87.61, 41.88]]}
  },
  "fuel": {
    "mpg": 10,
    "max_range_miles": 500,
    "total_gallons": 91.35,
    "total_cost_usd": 264.81,
    "stops": []
  },
  "external_api_calls": {"osrm_route": 1, "geocoding": 0}
}
```

## How it works

1. **Geocode** start/finish from `data/us_cities.csv` (local)
2. **One OSRM call** for the driving route + geometry
3. **Filter** truck stops from SQLite near the route corridor (~10 miles)
4. **Greedy planner**: never drive past remaining range; among reachable stops prefer the **cheapest**, and when prices tie prefer the **farthest**
5. **Cost**: gallons = miles / 10; purchases attributed to selected stops

## Assumptions

Returned on every response under `fuel.assumptions`:

- **Feasibility-aware greedy — not globally optimal** (`globally_optimal: false`)
- Starts with a **full tank** (already owned — not a purchase)
- `total_cost_usd` = **actual pump spend**; short trips can be **$0**
- `estimated_trip_fuel_cost_usd` = hypothetical reference only
- Purchases capped at tank capacity; **final leg is not an extra purchase**
- Station coordinates are **city-level** (CSV has no lat/lon)
- Reachability check is **O(n)** (jump game), not exponential DFS

See [DESIGN.md](DESIGN.md).

## Helper commands

```bash
python manage.py fetch_route "Chicago, IL" "Dallas, TX"
python manage.py load_fuel_stations --clear
python manage.py test routing
```

## Loom demo script (~5 min)

1. Show README + `DESIGN.md` (why 1 OSRM call / caching)
2. Postman: `/api/route/?start=Chicago, IL&finish=Dallas, TX`
3. Point out `external_api_calls.osrm_route = 1`, `fuel.stops`, `total_cost_usd`, `meta.duration_ms`
4. Repeat the same request → cache hit, `osrm_route = 0`, much faster
5. Open `map_url` — route + fuel markers
6. Code tour: `planner.py` → `osrm.py` → `fuel.py` (30–60s)
7. Mention CI + Docker for reviewers

## Submission checklist

- [x] Django API with start/finish
- [x] Map of route + fuel stops
- [x] 500-mile range, multiple stops
- [x] Total fuel $ at 10 MPG
- [x] Assessment CSV
- [x] Free routing API (OSRM), 1 call/request
- [ ] Loom video (you record)
- [ ] Paste GitHub + Loom into Spotter Teamtailor form

**GitHub:** https://github.com/sahelii/fuel-route-optimizer

## Project layout

```
config/                 Django settings / URLs
routing/
  models.py             FuelStation
  geocoding.py          Offline city lookup
  views.py              /api/route/ + map page
  templates/routing/    Leaflet map
  services/
    osrm.py             OSRM client (1 call)
    geo.py              Corridor / distance helpers
    fuel.py             Fuel-stop optimizer
    planner.py          End-to-end plan_trip()
data/
  fuel-prices.csv       Assessment prices
  us_cities.csv         Offline geocoder
```

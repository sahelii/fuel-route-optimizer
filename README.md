# Fuel Route Optimizer

Django API that plans a USA driving route and suggests **cost-effective fuel stops** using OPIS truck-stop prices.

## Features

- Start / finish as `"City, ST"` (USA)
- Route + map link via free **OSRM** (ideally **1 external call** per request)
- Offline city geocoding (no geocoding API)
- Fuel stops under a **500-mile** range at **10 MPG**
- Total fuel cost from the provided price CSV

## Stack

- Python 3.12+
- Django 5.2
- OSRM public demo: `https://router.project-osrm.org`
- SQLite for local station storage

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

## API

### `GET /api/health/`

```json
{"status": "ok"}
```

### `GET /api/route/?start=Chicago,%20IL&finish=Dallas,%20TX`

**Query params**

| Param    | Example        | Description        |
|----------|----------------|--------------------|
| `start`  | `Chicago, IL`  | Origin city/state  |
| `finish` | `Dallas, TX`   | Destination        |

**Example (curl)**

```bash
curl "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"
```

**Example (Postman)**

1. Method: `GET`
2. URL: `http://127.0.0.1:8000/api/route/`
3. Params: `start` = `Chicago, IL`, `finish` = `Dallas, TX`
4. Send — open `route.map_url` for the map; inspect `fuel.stops` and `fuel.total_cost_usd`

**Response (shape)**

```json
{
  "start": {"label": "Chicago, IL", "latitude": 41.88, "longitude": -87.61},
  "finish": {"label": "Dallas, TX", "latitude": 32.99, "longitude": -96.79},
  "route": {
    "distance_miles": 913.41,
    "duration_hours": 17.1,
    "map_url": "https://www.openstreetmap.org/directions?...",
    "geometry": {"type": "LineString", "coordinates": [[-87.61, 41.88], "..."]}
  },
  "fuel": {
    "mpg": 10,
    "max_range_miles": 500,
    "total_gallons": 91.34,
    "total_cost_usd": 275.12,
    "stops": [
      {
        "name": "...",
        "city": "...",
        "state": "...",
        "retail_price": 2.999,
        "distance_along_route_miles": 412.5,
        "gallons_purchased": 41.25,
        "cost_usd": 123.7,
        "latitude": 0,
        "longitude": 0
      }
    ]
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

- Vehicle starts with a **full tank** (500 miles)
- Tank is refilled at each selected stop
- Station coordinates are **city-level** approximations from the CSV city/state (not street precision)
- Only stations within ~**10 miles** of the route are considered
- Canadian / ungeocoded CSV rows are ignored for routing

## Helper commands

```bash
# Verify OSRM only
python manage.py fetch_route "Chicago, IL" "Dallas, TX"

# Reload prices
python manage.py load_fuel_stations --clear
```

## Tests

```bash
python manage.py test routing
```

## Project layout

```
config/                 Django settings / URLs
routing/
  models.py             FuelStation
  geocoding.py          Offline city lookup
  views.py              /api/route/
  services/
    osrm.py             OSRM client (1 call)
    geo.py              Corridor / distance helpers
    fuel.py             Fuel-stop optimizer
    planner.py          End-to-end plan_trip()
data/
  fuel-prices.csv       Assessment prices
  us_cities.csv         Offline geocoder
```

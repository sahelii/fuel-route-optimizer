# Design notes

Short notes for reviewers on why the system is shaped this way.

## Goals (from the assessment)

1. Fast responses
2. Minimal calls to the free routing API (1 ideal)
3. Cost-effective fuel stops under a 500-mile range
4. Clear, maintainable Django code

## Architecture

```
Client (Postman / browser)
  → Django view
    → local geocode (us_cities.csv)
    → 1× OSRM route call   [skipped on cache hit]
    → SQLite station filter along corridor
    → greedy fuel planner
  → JSON + Leaflet map
```

## Why one OSRM call is enough

| Need | Solution | External calls |
|------|----------|----------------|
| Start/finish coordinates | Offline city CSV | 0 |
| Driving route + geometry | OSRM `/route` once | 1 |
| Station locations | Pre-geocoded at import time | 0 |
| Fuel prices | Assessment CSV → SQLite | 0 |
| Repeat same trip | LocMem response cache | 0 |

## Fuel strategy (cost-effective under range)

Assumptions (documented in README):

- Start with a full tank (500 miles)
- Only stations within ~10 miles of the route corridor
- When a refill is required, choose the **cheapest reachable** station; on ties, choose the **farthest** (maximize ground covered at that price)
- Refill accounting: gallons = miles since last fill / 10 MPG

This is a practical greedy policy for fixed tank capacity. A full DP over every station combination would be slower and, given city-level station coordinates, not meaningfully more “true” for this dataset.

## Performance choices

- Stations imported once (`load_fuel_stations`), not scraped per request
- Bounding-box DB filter before corridor distance checks
- Route geometry sampled (~every 5 miles) for corridor projection
- Response cache for identical `start`/`finish`
- API returns `meta.duration_ms` and `X-Cache` so speed is measurable in Postman

## Trade-offs

- Station pins are **city-level**, not street-level (CSV has no lat/lon)
- Public OSRM demo has no SLA; fine for an assessment, not production
- Cache is process-local (LocMem); Redis would be the production upgrade

## What I’d do next in production

- Redis cache + rate limits
- Self-hosted OSRM or a commercial routing provider with SLA
- Street-level geocoding of truck stops
- Auth, observability, and load tests

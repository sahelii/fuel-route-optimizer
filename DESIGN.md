# Design notes

## Routing

Start and finish are geocoded offline from `data/us_cities.csv`. The driving path comes from a single OSRM `/route` call. Identical start/finish pairs are cached in LocMem so repeats skip OSRM.

## Fuel stops

Stations are loaded from the assessment CSV into SQLite. Because the CSV has no coordinates, each stop is placed at its **city centroid**. Only stations within a small corridor of the route polyline are considered.

Stop selection is a **feasibility-aware greedy**:

1. Precompute which stations can still reach the destination (one O(n) pass)
2. Among stations reachable with the current tank that pass that check, pick the cheapest (ties → farthest)
3. If none are feasible, fail rather than choosing an unsafe stop

This is **not** globally optimal. A more expensive stop early can sometimes unlock a cheaper sequence later; a full DP was skipped given city-level location noise and assessment scope. Overall planning cost is roughly **O(n + stops·k)**.

## Cost accounting

- The vehicle starts with a full tank (already owned)
- `total_cost_usd` is money spent at pumps after departure
- Each required stop purchases only the gallons burned since the last fill, capped at tank capacity
- The final leg after the last stop is not an extra purchase
- Trips within 500 miles require no stop: pump spend is `$0`; `estimated_trip_fuel_cost_usd` is a separate what-if

## Follow-ups

Street-level geocoding at import, Redis cache, and PostgreSQL would be the natural production upgrades.

# Design notes

## Routing

Start and finish are geocoded offline from `data/us_cities.csv`. The driving path comes from a single OSRM `/route` call. Identical start/finish pairs are cached in LocMem so repeats skip OSRM.

## Fuel stops

Stations are loaded from the assessment CSV into SQLite. Because the CSV has no coordinates, each stop is placed at its **city centroid** (not the highway exit). Multiple stops in the same city can share nearly the same map pin, and their mile markers are approximate associations to nearby sampled route points. This limitation is also returned in `fuel.assumptions.station_geocode_precision`.

Stop selection is a **feasibility-aware greedy**:

1. Precompute which stations can still reach the destination (one O(n) pass)
2. Stop only when the destination is beyond remaining range
3. Among stations reachable with the current tank that pass the feasibility check, pick the cheapest (ties → farthest)
4. After a refill, skip stations closer than 100 miles unless no farther feasible station is reachable
5. If none are feasible, fail rather than choosing an unsafe stop

This is **not** globally optimal. A more expensive stop early can sometimes unlock a cheaper sequence later. The assignment asks for cost-effective stops along the route; this planner returns required fuel-up locations a driver would actually use, not optional 1-gallon top-ups.

### Complexity

- Sorting corridor candidates by mile marker: **O(n log n)**
- One **O(n)** backward pass marks which stations can still reach the destination
- Each refill step uses **bisect** on sorted mile markers to load only stations in `(position, position+range]` — **O(log n + k)** where **k** is the window size
- Feasibility filter + pick cheapest among those k candidates: **O(k)**
- Overall: **O(n log n + S·log n + Σ kᵢ)** for S required stops

## Cost accounting

The assessment specifies a **500-mile max range** and **10 mpg**, but does not say how full the tank is at departure. We treat max range as tank capacity and **assume a full tank at start**.

- `total_cost_usd` is money spent at pumps **after** departure (initial tank is already owned)
- Each required stop purchases only the gallons burned since the last fill, capped at tank capacity
- The final leg after the last stop is not an extra purchase
- Trips within 500 miles require no stop: pump spend is `$0`; `estimated_trip_fuel_cost_usd` is a separate what-if

## Follow-ups

Street-level geocoding at import, Redis cache, and PostgreSQL would be the natural production upgrades.

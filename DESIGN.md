# Design notes

## Accurate description of the fuel planner

**Feasibility-aware greedy fuel-stop optimisation — not globally optimal.**

Among stations reachable with the current tank, we keep those from which the
destination is still reachable (O(n) jump-game check), then pick the **cheapest**
(ties → **farthest**).

A slightly more expensive stop now can sometimes unlock a cheaper sequence later.
We do **not** search all sequences (DP). That is an intentional trade-off for this
dataset and assessment scope.

## Cost model (pump spend vs estimate)

| Field | Meaning |
|-------|---------|
| `total_cost_usd` | **Actual** money spent at pumps after departure |
| `gallons_purchased` | Gallons bought at those pumps |
| `gallons_consumed` | `distance / mpg` (physics) |
| `estimated_trip_fuel_cost_usd` | Hypothetical reference only |
| `recommended_station` | Cheapest on-route station (reference) |

### Starts with a full tank

- The initial tank is **already owned** → not counted as a purchase at departure.
- At each **required** stop we purchase only `miles_since_last_fill / mpg`,
  **capped at tank capacity** (`max_range / mpg`).
- The **final leg** after the last stop is **not** an extra purchase (fuel is
  already in the tank). So `gallons_purchased` can be **less than**
  `gallons_consumed`; the gap is covered by the starting tank.

### Short trips (≤ 500 miles)

- `stops`: `[]` (no required stop)
- `total_cost_usd`: **0**
- `estimated_trip_fuel_cost_usd`: prices `gallons_consumed` at the cheapest
  on-route station as a **what-if**, not actual spend

## Reachability complexity

`can_reach_destination` is an **O(n)** forward jump scan over sorted station
miles (not exponential DFS). Safe with thousands of corridor candidates.

## Station coordinates

CSV has **no lat/lon**. We use **city centroids**. Disclosed in
`fuel.assumptions.station_geocode_precision = "city"`.

## Why one OSRM call

| Need | Solution | Calls |
|------|----------|-------|
| Start/finish coords | Offline city CSV | 0 |
| Route geometry | OSRM once | 1 |
| Station prices/coords | SQLite preload | 0 |
| Repeat trip | LocMem cache | 0 |

## Production next steps

- Street-level geocode at import
- PostgreSQL + Redis (Spotter stack)
- Optional DP if coordinates become precise enough to justify it

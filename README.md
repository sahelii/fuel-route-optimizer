# Fuel Route Optimizer

Django API that plans a driving route between two locations in the USA and suggests cost-effective fuel stops along the way.

## Stack

- Python 3.12+
- Django 5.2

## Project layout

```
config/          # Django project settings
routing/         # Route + fuel-stop API app
data/            # Fuel price dataset
```

## Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## Data

- `data/fuel-prices.csv` — OPIS truck stop retail prices (assessment dataset)
- `data/us_cities.csv` — local city coordinates for offline geocoding (no external geo API)

Load stations into the database:

```bash
python manage.py migrate
python manage.py load_fuel_stations --clear
```

Stations are matched to latitude/longitude by **city + state**. Rows that cannot be geocoded are still imported with null coordinates.

## Status

Fuel station model + CSV import are in place. Routing API and fuel-stop optimization coming next.

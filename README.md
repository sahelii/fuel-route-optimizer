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

Fuel prices live in `data/fuel-prices.csv` (OPIS truck stop retail prices used for the assessment).

## Status

Initial project scaffold. Routing and fuel-stop optimization coming next.

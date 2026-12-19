#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv. Create it with: python3 -m virtualenv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

.venv/bin/python manage.py migrate --noinput
if ! .venv/bin/python -c "import django, os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); django.setup(); from routing.models import FuelStation; raise SystemExit(0 if FuelStation.objects.exists() else 1)"; then
  .venv/bin/python manage.py load_fuel_stations --clear
fi

exec .venv/bin/python manage.py runserver 127.0.0.1:8000

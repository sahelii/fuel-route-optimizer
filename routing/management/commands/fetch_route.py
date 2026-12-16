"""CLI helper to verify OSRM routing (one external call)."""

from django.core.management.base import BaseCommand, CommandError

from routing.geocoding import geocode_location
from routing.services import RoutingError, get_driving_route


class Command(BaseCommand):
    help = 'Fetch a driving route between two "City, ST" locations via OSRM.'

    def add_arguments(self, parser):
        parser.add_argument("start", type=str, help='Start location, e.g. "Chicago, IL"')
        parser.add_argument("finish", type=str, help='Finish location, e.g. "Dallas, TX"')

    def handle(self, *args, **options):
        try:
            start_lat, start_lon = geocode_location(options["start"])
            end_lat, end_lon = geocode_location(options["finish"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            f"Start:  {options['start']} -> ({start_lat:.5f}, {start_lon:.5f})"
        )
        self.stdout.write(
            f"Finish: {options['finish']} -> ({end_lat:.5f}, {end_lon:.5f})"
        )

        try:
            route = get_driving_route(start_lat, start_lon, end_lat, end_lon)
        except RoutingError as exc:
            raise CommandError(str(exc)) from exc

        hours = route.duration_seconds / 3600.0
        self.stdout.write(self.style.SUCCESS(f"Distance: {route.distance_miles:.2f} miles"))
        self.stdout.write(f"Duration: {hours:.1f} hours")
        self.stdout.write(f"Geometry points: {len(route.geometry_coordinates)}")
        self.stdout.write(f"Map: {route.map_url}")

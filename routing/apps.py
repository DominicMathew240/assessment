from django.apps import AppConfig


class RoutingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "routing"

    def ready(self):
        # Warm the in-memory station index so the first request is fast.
        # File I/O only; no database queries.
        from routing.services.stations import get_station_index

        get_station_index()

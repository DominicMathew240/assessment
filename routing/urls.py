from django.urls import path

from routing.views import HealthView, RouteMapView, RoutePlanView

urlpatterns = [
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/route/", RoutePlanView.as_view(), name="route-plan"),
    path("api/route/map/", RouteMapView.as_view(), name="route-map"),
]

from django.shortcuts import render
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.serializers import RouteRequestSerializer
from routing.services.http import ExternalServiceError
from routing.services.planner import PlanningError, plan_route
from routing.services.stations import get_station_index


def _payload_from_request(request):
    if request.method == "GET":
        data = {
            "start": request.query_params.get("start"),
            "finish": request.query_params.get("finish"),
        }
        # Allow explicit coordinate query params: start_lat/start_lon
        if data["start"] is None and request.query_params.get("start_lat") is not None:
            data["start"] = {
                "lat": request.query_params.get("start_lat"),
                "lon": request.query_params.get("start_lon"),
            }
        if data["finish"] is None and request.query_params.get("finish_lat") is not None:
            data["finish"] = {
                "lat": request.query_params.get("finish_lat"),
                "lon": request.query_params.get("finish_lon"),
            }
        return data
    return request.data


def _plan_or_error(request):
    serializer = RouteRequestSerializer(data=_payload_from_request(request))
    if not serializer.is_valid():
        return None, Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    try:
        plan = plan_route(
            serializer.validated_data["start"],
            serializer.validated_data["finish"],
            request=request,
        )
    except PlanningError as exc:
        return None, Response(exc.details, status=exc.status_code)
    except ExternalServiceError as exc:
        return None, Response({"detail": str(exc)}, status=exc.status_code)
    return plan, None


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        index = get_station_index()
        return Response(
            {
                "status": "ok",
                "stations_loaded": len(index.stations),
            }
        )


class RoutePlanView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        plan, error = _plan_or_error(request)
        return error or Response(plan)

    def post(self, request):
        plan, error = _plan_or_error(request)
        return error or Response(plan)


class RouteMapView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        if not request.query_params.get("start") and request.query_params.get("start_lat") is None:
            return render(
                request,
                "routing/map.html",
                {
                    "plan": None,
                    "error": None,
                    "start": request.query_params.get("start", "New York, NY"),
                    "finish": request.query_params.get("finish", "Los Angeles, CA"),
                },
            )
        plan, error = _plan_or_error(request)
        if error is not None:
            detail = error.data.get("detail") if isinstance(error.data, dict) else error.data
            return render(
                request,
                "routing/map.html",
                {
                    "plan": None,
                    "error": detail,
                    "start": request.query_params.get("start", ""),
                    "finish": request.query_params.get("finish", ""),
                },
                status=error.status_code,
            )
        return render(
            request,
            "routing/map.html",
            {
                "plan": plan,
                "error": None,
                "start": plan["start"]["query"],
                "finish": plan["finish"]["query"],
            },
        )

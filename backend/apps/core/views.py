from django.db import connection
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import Public


class HealthSerializer(serializers.Serializer[dict[str, str]]):
    status = serializers.CharField()
    database = serializers.CharField()


class HealthView(APIView):
    # Public on purpose: used by the SPA smoke test and uptime checks.
    permission_classes = [Public]
    authentication_classes: list[type] = []

    @extend_schema(
        responses={
            200: HealthSerializer,
            503: OpenApiResponse(HealthSerializer, description="Database unreachable"),
        }
    )
    def get(self, request: Request) -> Response:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            return Response(
                {"status": "error", "database": "down"}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        return Response({"status": "ok", "database": "up"})

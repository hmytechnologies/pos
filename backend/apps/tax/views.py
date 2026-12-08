from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import require
from apps.accounts.models import User

from . import services
from .models import FiscalTaxCodeMap, TaxRate
from .serializers import (
    FiscalTaxCodeSerializer,
    TaxRateQuerySerializer,
    TaxRateSerializer,
    TaxRateUpdateSerializer,
)


class TaxRateListCreateView(APIView):
    permission_classes = [require("manage_settings")]

    @extend_schema(parameters=[TaxRateQuerySerializer], responses=TaxRateSerializer(many=True))
    def get(self, request: Request) -> Response:
        query = TaxRateQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        rates = TaxRate.objects.filter(**query.validated_data)
        return Response(TaxRateSerializer(rates, many=True).data)

    @extend_schema(request=TaxRateSerializer, responses={201: TaxRateSerializer})
    def post(self, request: Request) -> Response:
        serializer = TaxRateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assert isinstance(request.user, User)
        rate = services.add_rate(request.user, **serializer.validated_data)
        return Response(TaxRateSerializer(rate).data, status=status.HTTP_201_CREATED)


class TaxRateDetailView(APIView):
    """Correct or remove a rate that has not started yet."""

    permission_classes = [require("manage_settings")]

    @extend_schema(request=TaxRateUpdateSerializer, responses=TaxRateSerializer)
    def patch(self, request: Request, pk: int) -> Response:
        get_object_or_404(TaxRate, pk=pk)
        serializer = TaxRateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assert isinstance(request.user, User)
        rate = services.update_rate(request.user, pk, serializer.validated_data["rate"])
        return Response(TaxRateSerializer(rate).data)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, pk: int) -> Response:
        get_object_or_404(TaxRate, pk=pk)
        assert isinstance(request.user, User)
        services.delete_rate(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FiscalTaxCodeListView(APIView):
    permission_classes = [require("manage_settings")]

    @extend_schema(responses=FiscalTaxCodeSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(FiscalTaxCodeSerializer(FiscalTaxCodeMap.objects.all(), many=True).data)

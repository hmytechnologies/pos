from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import require
from apps.accounts.models import User

from . import services
from .models import FiscalTaxCodeMap, TaxRate
from .serializers import FiscalTaxCodeSerializer, TaxRateQuerySerializer, TaxRateSerializer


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


class FiscalTaxCodeListView(APIView):
    permission_classes = [require("manage_settings")]

    @extend_schema(responses=FiscalTaxCodeSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(FiscalTaxCodeSerializer(FiscalTaxCodeMap.objects.all(), many=True).data)

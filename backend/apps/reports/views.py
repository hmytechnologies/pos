from dataclasses import asdict
from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import require
from apps.core.dates import today_eat
from apps.core.pagination import Pagination

from . import services
from .serializers import (
    DailySummarySerializer,
    DashboardSerializer,
    PaymentMethodTotalSerializer,
    ReportQuerySerializer,
    SalesDetailPageSerializer,
    SalesDetailRowSerializer,
    SalesTotalsSerializer,
    SetupChecklistSerializer,
)


def _filter(request: Request) -> services.SalesFilter:
    query = ReportQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    params: dict[str, Any] = query.validated_data
    return services.SalesFilter(params["date_from"], params["date_to"], params.get("cashier"))


class DashboardView(APIView):
    """Today's (EAT) sales for the whole store, its best sellers and the low-stock count.
    Its totals equal the daily summary of today."""

    permission_classes = [require("view_reports")]

    @extend_schema(operation_id="reports_dashboard", responses=DashboardSerializer)
    def get(self, request: Request) -> Response:
        return Response(DashboardSerializer(asdict(services.dashboard(today_eat()))).data)


class DailySalesView(APIView):
    """Daily sales summary: per EAT day, the sales made that day, their discounts and
    voids, net sales and VAT. Days without sales show zeros."""

    permission_classes = [require("view_reports")]

    @extend_schema(
        operation_id="reports_daily_sales",
        parameters=[ReportQuerySerializer],
        responses=DailySummarySerializer,
    )
    def get(self, request: Request) -> Response:
        summary = services.daily_summary(_filter(request))
        return Response(DailySummarySerializer(asdict(summary)).data)


class SalesDetailView(APIView):
    """Each sale behind the daily summary, oldest first, voided ones marked `voided` with
    a net of 0. `totals` covers every matching sale and equals the daily summary's."""

    permission_classes = [require("view_reports")]

    @extend_schema(
        operation_id="reports_sales_detail",
        parameters=[
            ReportQuerySerializer,
            OpenApiParameter("limit", int, description="Page size. Default 50, at most 200."),
            OpenApiParameter("offset", int, description="How many sales to skip."),
        ],
        responses=SalesDetailPageSerializer,
    )
    def get(self, request: Request) -> Response:
        f = _filter(request)
        paginator = Pagination()
        page = paginator.paginate_queryset(services.sales_detail(f), request)
        response = paginator.get_paginated_response(SalesDetailRowSerializer(page, many=True).data)
        response.data["totals"] = SalesTotalsSerializer(services.sales_totals(f)).data
        return response


class PaymentSummaryView(APIView):
    """Per payment method, what the filtered sales took and their voids paid back. The
    nets add up to net sales."""

    permission_classes = [require("view_reports")]

    @extend_schema(
        operation_id="reports_payments",
        parameters=[ReportQuerySerializer],
        responses=PaymentMethodTotalSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        rows = services.payment_summary(_filter(request))
        return Response(PaymentMethodTotalSerializer(rows, many=True).data)


class SetupChecklistView(APIView):
    """What is done and what is missing before the store goes live."""

    permission_classes = [require("manage_settings")]

    @extend_schema(operation_id="setup_checklist", responses=SetupChecklistSerializer)
    def get(self, request: Request) -> Response:
        items = services.setup_checklist(today_eat())
        data = {"ready": all(i.done for i in items), "items": items}
        return Response(SetupChecklistSerializer(data).data)

from decimal import Decimal
from typing import Any

from django.db.models import DecimalField, F, OuterRef, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import require
from apps.accounts.models import ApprovalAction, User
from apps.accounts.permissions import has_permission
from apps.catalog import services as catalog_services
from apps.catalog.models import Product
from apps.core.dates import eat_day_bounds
from apps.core.exceptions import Conflict
from apps.core.pagination import Pagination, paginated
from apps.sales.serializers import ApprovalProblemSerializer
from apps.store.services import default_branch

from . import services
from .models import GoodsReceipt, StockAdjustment, StockBalance, StockMovement
from .serializers import (
    AdjustmentCreateSerializer,
    AdjustmentQuerySerializer,
    AdjustmentSerializer,
    MovementQuerySerializer,
    MovementSerializer,
    OpeningStockSerializer,
    ReceiptCreateSerializer,
    ReceiptSerializer,
    StockQuerySerializer,
    StockRowSerializer,
)


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


def _receipts() -> QuerySet[GoodsReceipt]:
    return GoodsReceipt.objects.select_related("user").prefetch_related("lines__product")


class OpeningStockView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(request=OpeningStockSerializer, responses={201: MovementSerializer})
    def post(self, request: Request) -> Response:
        serializer = OpeningStockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        movement = services.record_opening_stock(
            _actor(request), serializer.validated_data["product"], serializer.validated_data["qty"]
        )
        movement = StockMovement.objects.select_related("product", "user").get(pk=movement.pk)
        return Response(MovementSerializer(movement).data, status=status.HTTP_201_CREATED)


class ReceiptListCreateView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(
        operation_id="receipts_list",
        responses=paginated("PaginatedReceiptList", ReceiptSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        paginator = Pagination()
        page = paginator.paginate_queryset(_receipts(), request)
        return paginator.get_paginated_response(ReceiptSerializer(page, many=True).data)

    @extend_schema(request=ReceiptCreateSerializer, responses={201: ReceiptSerializer})
    def post(self, request: Request) -> Response:
        serializer = ReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        receipt = services.create_receipt(
            _actor(request),
            data["supplier_name"],
            data["reference"],
            [services.ReceiptLineInput(**line) for line in data["lines"]],
        )
        return Response(
            ReceiptSerializer(_receipts().get(pk=receipt.pk)).data, status=status.HTTP_201_CREATED
        )


class ReceiptDetailView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(responses=ReceiptSerializer)
    def get(self, request: Request, pk: int) -> Response:
        return Response(ReceiptSerializer(get_object_or_404(_receipts(), pk=pk)).data)


class ReceiptConfirmView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(request=None, responses=ReceiptSerializer)
    def post(self, request: Request, pk: int) -> Response:
        get_object_or_404(GoodsReceipt, pk=pk)
        try:
            services.confirm_receipt(_actor(request), pk)
        except services.ReceiptStateError as exc:
            raise Conflict(str(exc)) from exc
        return Response(ReceiptSerializer(_receipts().get(pk=pk)).data)


def _stock_rows() -> QuerySet[Product]:
    """Products with their `qty` in the store's branch; no balance row counts as 0."""
    qty = Coalesce(
        Subquery(
            StockBalance.objects.filter(product=OuterRef("pk"), branch=default_branch()).values(
                "qty"
            )[:1]
        ),
        Value(Decimal(0)),
        output_field=DecimalField(max_digits=12, decimal_places=3),
    )
    return Product.objects.select_related("unit").annotate(qty=qty)


def _stock_page(request: Request, qs: QuerySet[Product]) -> Response:
    paginator = Pagination()
    page = paginator.paginate_queryset(qs, request)
    show_cost = has_permission(_actor(request), "view_cost_profit")
    return paginator.get_paginated_response(
        StockRowSerializer(list(page or []), many=True, context={"show_cost": show_cost}).data
    )


class StockOnHandView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(
        parameters=[StockQuerySerializer],
        responses=paginated("PaginatedStockList", StockRowSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        query = StockQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        qs = _stock_rows()
        if not params["include_inactive"]:
            qs = qs.filter(is_active=True)
        if params.get("q", "").strip():
            qs = qs.filter(catalog_services.search_filter(params["q"]))
        return _stock_page(request, qs)


class LowStockView(APIView):
    """Active products at or below their minimum stock (FR-026), lowest against their
    minimum first. A product with minimum 0 is listed once it has none left."""

    permission_classes = [require("receive_stock")]

    @extend_schema(
        operation_id="inventory_low_stock_list",
        responses=paginated("PaginatedLowStockList", StockRowSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        qs = (
            _stock_rows()  # type: ignore[misc]  # `qty` is annotated by _stock_rows
            .filter(is_active=True, qty__lte=F("min_stock"))
            .order_by(F("qty") - F("min_stock"), "name", "id")
        )
        return _stock_page(request, qs)


class AdjustmentListCreateView(APIView):
    """Stock adjustments with a reason (FR-024). Anyone who handles stock may record
    one; without `stock_adjust` it needs a manager's `stock_adjust` approval by PIN."""

    permission_classes = [require("receive_stock")]

    @extend_schema(
        operation_id="adjustments_list",
        parameters=[AdjustmentQuerySerializer],
        responses=paginated("PaginatedAdjustmentList", AdjustmentSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        query = AdjustmentQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        qs = StockAdjustment.objects.select_related("product", "user", "approver")
        if "product" in params:
            qs = qs.filter(product_id=params["product"])
        if "reason" in params:
            qs = qs.filter(reason=params["reason"])
        paginator = Pagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AdjustmentSerializer(page, many=True).data)

    @extend_schema(
        request=AdjustmentCreateSerializer,
        responses={
            201: AdjustmentSerializer,
            403: OpenApiResponse(
                ApprovalProblemSerializer,
                description="A manager's approval is needed (ask for a stock_adjust approval "
                "with POST /api/approvals and resend with its token), or the token was refused",
            ),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = AdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            adjustment = services.adjust_stock(
                _actor(request),
                services.AdjustmentInput(
                    product=data["product"],
                    reason=data["reason"],
                    counted_qty=data.get("counted_qty"),
                    expected_qty=data.get("expected_qty"),
                    delta=data.get("delta"),
                    note=data["note"],
                ),
                approval=data["approval"],
            )
        except (
            services.AdjustmentApprovalRequiredError,
            services.AdjustmentApprovalInvalidError,
        ) as exc:
            code = (
                "approval_required"
                if isinstance(exc, services.AdjustmentApprovalRequiredError)
                else "approval_invalid"
            )
            problem: dict[str, Any] = {
                "detail": str(exc),
                "code": code,
                "approvals": [
                    {
                        "action": ApprovalAction.STOCK_ADJUST,
                        "line": None,
                        "product": data["product"].pk,
                        "qty": None,
                        "sale_total": None,
                    }
                ],
            }
            return Response(
                ApprovalProblemSerializer(problem).data, status=status.HTTP_403_FORBIDDEN
            )
        adjustment = StockAdjustment.objects.select_related("product", "user", "approver").get(
            pk=adjustment.pk
        )
        return Response(AdjustmentSerializer(adjustment).data, status=status.HTTP_201_CREATED)


class MovementListView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(
        parameters=[MovementQuerySerializer],
        responses=paginated("PaginatedMovementList", MovementSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        query = MovementQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        qs = StockMovement.objects.select_related("product", "user")
        if "product" in params:
            qs = qs.filter(product_id=params["product"])
        if "type" in params:
            qs = qs.filter(type=params["type"])
        if "date_from" in params:
            start, _ = eat_day_bounds(params["date_from"], params["date_from"])
            qs = qs.filter(created_at__gte=start)
        if "date_to" in params:
            _, end = eat_day_bounds(params["date_to"], params["date_to"])
            qs = qs.filter(created_at__lt=end)
        paginator = Pagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(MovementSerializer(page, many=True).data)

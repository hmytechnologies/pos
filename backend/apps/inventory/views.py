from decimal import Decimal

from django.db.models import DecimalField, OuterRef, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.generics import get_object_or_404
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import require
from apps.accounts.models import User
from apps.accounts.permissions import has_permission
from apps.catalog import services as catalog_services
from apps.catalog.models import Product
from apps.core.dates import eat_day_bounds

from . import services
from .models import GoodsReceipt, StockBalance, StockMovement
from .serializers import (
    MovementQuerySerializer,
    MovementSerializer,
    OpeningStockSerializer,
    ReceiptCreateSerializer,
    ReceiptSerializer,
    StockQuerySerializer,
    StockRowSerializer,
)


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Conflict."
    default_code = "conflict"


class Pagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 200


def _paginated(name: str, item: serializers.BaseSerializer) -> object:  # type: ignore[type-arg]
    return inline_serializer(
        name,
        {
            "count": serializers.IntegerField(),
            "next": serializers.CharField(allow_null=True),
            "previous": serializers.CharField(allow_null=True),
            "results": item,
        },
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
        responses=_paginated("PaginatedReceiptList", ReceiptSerializer(many=True)),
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


class StockOnHandView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(
        parameters=[StockQuerySerializer],
        responses=_paginated("PaginatedStockList", StockRowSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        query = StockQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        branch = services.default_branch()
        qty = Coalesce(
            Subquery(
                StockBalance.objects.filter(product=OuterRef("pk"), branch=branch).values("qty")[:1]
            ),
            Value(Decimal(0)),
            output_field=DecimalField(max_digits=12, decimal_places=3),
        )
        qs = Product.objects.select_related("unit").annotate(qty=qty)
        if not params["include_inactive"]:
            qs = qs.filter(is_active=True)
        if params.get("q", "").strip():
            qs = qs.filter(catalog_services.search_filter(params["q"]))
        paginator = Pagination()
        page = paginator.paginate_queryset(qs, request)
        show_cost = has_permission(_actor(request), "view_cost_profit")
        return paginator.get_paginated_response(
            StockRowSerializer(list(page or []), many=True, context={"show_cost": show_cost}).data
        )


class MovementListView(APIView):
    permission_classes = [require("receive_stock")]

    @extend_schema(
        parameters=[MovementQuerySerializer],
        responses=_paginated("PaginatedMovementList", MovementSerializer(many=True)),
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

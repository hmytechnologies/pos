from django.db.models import QuerySet
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import get_object_or_404
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn, require
from apps.accounts.models import User

from . import services
from .models import Category, PriceHistory, Product, Unit
from .serializers import (
    BarcodeQuerySerializer,
    CategorySerializer,
    PriceHistorySerializer,
    ProductListQuerySerializer,
    ProductSearchQuerySerializer,
    ProductSearchResultSerializer,
    ProductSerializer,
    ProductWriteSerializer,
    UnitSerializer,
)


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


def _product_qs() -> QuerySet[Product]:
    return Product.objects.select_related("unit", "category").prefetch_related("barcodes")


class ProductPagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 200


class UnitListView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(responses=UnitSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(UnitSerializer(Unit.objects.all(), many=True).data)


class CategoryListCreateView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(responses=CategorySerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(CategorySerializer(Category.objects.all(), many=True).data)

    @extend_schema(request=CategorySerializer, responses={201: CategorySerializer})
    def post(self, request: Request) -> Response:
        serializer = CategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = services.save_category(_actor(request), serializer.validated_data["name"])
        return Response(CategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(request=CategorySerializer, responses=CategorySerializer)
    def patch(self, request: Request, pk: int) -> Response:
        category = get_object_or_404(Category, pk=pk)
        serializer = CategorySerializer(category, data=request.data)
        serializer.is_valid(raise_exception=True)
        category = services.save_category(
            _actor(request), serializer.validated_data["name"], category
        )
        return Response(CategorySerializer(category).data)


class ProductListCreateView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(
        operation_id="products_list",
        parameters=[ProductListQuerySerializer],
        responses=inline_serializer(
            "PaginatedProductList",
            {
                "count": serializers.IntegerField(),
                "next": serializers.CharField(allow_null=True),
                "previous": serializers.CharField(allow_null=True),
                "results": ProductSerializer(many=True),
            },
        ),
    )
    def get(self, request: Request) -> Response:
        query = ProductListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        qs = _product_qs()
        if params["status"] == "active":
            qs = qs.filter(is_active=True)
        elif params["status"] == "inactive":
            qs = qs.filter(is_active=False)
        if "category" in params:
            qs = qs.filter(category_id=params["category"])
        if params.get("q", "").strip():
            qs = qs.filter(services.search_filter(params["q"]))
        paginator = ProductPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(ProductSerializer(page, many=True).data)

    @extend_schema(request=ProductWriteSerializer, responses={201: ProductSerializer})
    def post(self, request: Request) -> Response:
        serializer = ProductWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        barcodes = data.pop("barcodes", [])
        confirm = data.pop("confirm_zero_price", False)
        product = services.create_product(
            _actor(request), data, barcodes, confirm_zero_price=confirm
        )
        return Response(
            ProductSerializer(_product_qs().get(pk=product.pk)).data,
            status=status.HTTP_201_CREATED,
        )


class ProductDetailView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(responses=ProductSerializer)
    def get(self, request: Request, pk: int) -> Response:
        return Response(ProductSerializer(get_object_or_404(_product_qs(), pk=pk)).data)

    @extend_schema(request=ProductWriteSerializer, responses=ProductSerializer)
    def patch(self, request: Request, pk: int) -> Response:
        product = get_object_or_404(Product, pk=pk)
        serializer = ProductWriteSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        barcodes = data.pop("barcodes", None)
        confirm = data.pop("confirm_zero_price", False)
        services.update_product(
            _actor(request), product, data, barcodes, confirm_zero_price=confirm
        )
        return Response(ProductSerializer(_product_qs().get(pk=pk)).data)


class ProductPriceHistoryView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(responses=PriceHistorySerializer(many=True))
    def get(self, request: Request, pk: int) -> Response:
        product = get_object_or_404(Product, pk=pk)
        rows = PriceHistory.objects.filter(product=product).select_related("user")
        return Response(PriceHistorySerializer(rows, many=True).data)


class ProductSearchView(APIView):
    """POS search. Open to every signed-in user; active products only; never returns cost."""

    permission_classes = [SignedIn]

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, required=True),
            OpenApiParameter("limit", int),
        ],
        responses=ProductSearchResultSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        query = ProductSearchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        results = services.search_products(query.validated_data["q"], query.validated_data["limit"])
        return Response(ProductSearchResultSerializer(results, many=True).data)


class ProductBarcodeView(APIView):
    """Scan lookup. Open to every signed-in user; active products only; never returns cost."""

    permission_classes = [SignedIn]

    @extend_schema(
        parameters=[BarcodeQuerySerializer],
        responses={
            200: ProductSearchResultSerializer,
            404: OpenApiResponse(description="No active product has this barcode"),
        },
    )
    def get(self, request: Request) -> Response:
        query = BarcodeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        product = services.find_by_barcode(query.validated_data["code"])
        if product is None:
            raise NotFound("Not found.")
        return Response(ProductSearchResultSerializer(product).data)

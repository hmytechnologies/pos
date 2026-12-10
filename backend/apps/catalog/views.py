from dataclasses import asdict

from django.db.models import QuerySet
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import get_object_or_404
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn, require, require_for_writes
from apps.accounts.models import User

from . import csv_import, services
from .models import Category, PriceHistory, Product, Unit
from .serializers import (
    BarcodeQuerySerializer,
    CategorySerializer,
    ImportColumnSerializer,
    ImportPreviewSerializer,
    ImportResultSerializer,
    ImportUploadSerializer,
    PriceHistorySerializer,
    ProductImageUploadSerializer,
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
    return Product.objects.select_related("unit", "purchase_unit", "category").prefetch_related(
        "barcodes"
    )


class ProductPagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 200


class UnitListView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(responses=UnitSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(UnitSerializer(Unit.objects.all(), many=True).data)


class CategoryListCreateView(APIView):
    permission_classes = [require_for_writes("manage_products")]

    @extend_schema(
        description="Open to every signed-in user, for the till's category tabs.",
        responses=CategorySerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        return Response(CategorySerializer(Category.objects.all(), many=True).data)

    @extend_schema(
        description="Needs `manage_products`.",
        request=CategorySerializer,
        responses={201: CategorySerializer},
    )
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


class ProductImageView(APIView):
    permission_classes = [require("manage_products")]
    parser_classes = [MultiPartParser]

    @extend_schema(
        description="Set or replace the product photo. The old file is deleted.",
        request={"multipart/form-data": ProductImageUploadSerializer},
        responses=ProductSerializer,
    )
    def put(self, request: Request, pk: int) -> Response:
        product = get_object_or_404(Product, pk=pk)
        serializer = ProductImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_product_image(_actor(request), product, serializer.validated_data["image"])
        return Response(ProductSerializer(_product_qs().get(pk=pk)).data)

    @extend_schema(
        description="Remove the product photo, if it has one, and delete its file.",
        responses={200: ProductSerializer},
    )
    def delete(self, request: Request, pk: int) -> Response:
        product = get_object_or_404(Product, pk=pk)
        services.remove_product_image(_actor(request), product)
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
        parameters=[ProductSearchQuerySerializer],
        responses=ProductSearchResultSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        query = ProductSearchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        results = services.search_products(params["q"], params["limit"], params.get("category"))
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


class ProductImportTemplateView(APIView):
    permission_classes = [require("manage_products")]

    @extend_schema(
        description=(
            "The Excel template: the header row, two example rows to replace, and dropdowns "
            "for Unit, Tax category and Category listing the current values."
        ),
        responses={(200, csv_import.XLSX_CONTENT_TYPE): OpenApiTypes.BINARY},
    )
    def get(self, request: Request) -> HttpResponse:
        response = HttpResponse(
            csv_import.template_xlsx(), content_type=csv_import.XLSX_CONTENT_TYPE
        )
        response["Content-Disposition"] = 'attachment; filename="product-import-template.xlsx"'
        return response


class ProductImportColumnsView(APIView):
    """What each template column means, for the import screen."""

    permission_classes = [require("manage_products")]

    @extend_schema(responses=ImportColumnSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(
            ImportColumnSerializer([asdict(c) for c in csv_import.COLUMNS], many=True).data
        )


def _upload(request: Request) -> tuple[bytes, bool]:
    serializer = ImportUploadSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    upload = serializer.validated_data["file"]
    if upload.size > csv_import.MAX_BYTES:
        raise csv_import.ImportFileError(
            {"file": [f"The file is over {csv_import.MAX_BYTES // (1024 * 1024)} MB."]}
        )
    return upload.read(), serializer.validated_data["confirm_zero_price"]


class ProductImportPreviewView(APIView):
    """Check a CSV file and show what would be imported. Saves nothing."""

    permission_classes = [require("manage_products")]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ImportUploadSerializer},
        responses={200: ImportPreviewSerializer},
    )
    def post(self, request: Request) -> Response:
        data, confirm = _upload(request)
        checked = csv_import.check_file(data, _actor(request), confirm_zero_price=confirm)
        return Response(
            ImportPreviewSerializer(
                {
                    "total_rows": checked.total_rows,
                    "valid_count": len(checked.rows),
                    "skipped_count": checked.skipped_rows,
                    "new_categories": checked.new_categories,
                    "rows": [r.as_dict() for r in checked.rows],
                    "errors": [asdict(e) for e in checked.errors],
                }
            ).data
        )


class ProductImportConfirmView(APIView):
    """Import the valid rows of a CSV file. Send the same file the preview checked; it is
    checked again, and rows that have errors now are skipped and listed."""

    permission_classes = [require("manage_products")]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ImportUploadSerializer},
        responses={
            201: ImportResultSerializer,
            409: OpenApiResponse(description="Another request took a SKU or barcode; retry."),
        },
    )
    def post(self, request: Request) -> Response:
        data, confirm = _upload(request)
        result = csv_import.import_products(_actor(request), data, confirm_zero_price=confirm)
        checked = result.checked
        return Response(
            ImportResultSerializer(
                {
                    "total_rows": checked.total_rows,
                    "created_count": len(result.products),
                    "skipped_count": checked.skipped_rows,
                    "opening_movements": result.opening_movements,
                    "new_categories": checked.new_categories,
                    "products": [
                        {"row": row, "id": p.pk, "sku": p.sku} for row, p in result.products
                    ],
                    "errors": [asdict(e) for e in checked.errors],
                }
            ).data,
            status=status.HTTP_201_CREATED,
        )

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn
from apps.accounts.models import User
from apps.core.exceptions import Conflict
from apps.payments.services import PaymentInput
from apps.store import audit
from apps.tax.services import NoTaxRateError

from . import services
from .models import Sale
from .receipt import build_receipt
from .serializers import (
    CheckoutRequestSerializer,
    QuoteRequestSerializer,
    QuoteSerializer,
    SaleReceiptSerializer,
    SaleSerializer,
)


class CartQuoteView(APIView):
    """Stateless price of a cart (D8). Changes nothing; the till calls it after every edit."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=QuoteRequestSerializer,
        responses={
            200: QuoteSerializer,
            409: OpenApiResponse(description="No tax rate is set for a product's tax category"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = QuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lines = [
            services.CartLineInput(product_id=line["product"], qty=line["qty"])
            for line in serializer.validated_data["lines"]
        ]
        try:
            result = services.quote(lines)
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        return Response(QuoteSerializer(result).data)


class CheckoutView(APIView):
    """Complete a sale: lines, payments (cash, non-cash, split), stock and fiscal outbox."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=CheckoutRequestSerializer,
        responses={
            201: SaleSerializer,
            200: OpenApiResponse(
                SaleSerializer,
                description="Retry of a request that already completed: the original sale",
            ),
            409: OpenApiResponse(
                description="No open register session, the idempotency key was used for a "
                "different sale, prices changed since the quote (re-quote and retry), or a "
                "tax rate is missing"
            ),
        },
    )
    def post(self, request: Request) -> Response:
        assert isinstance(request.user, User)
        serializer = CheckoutRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        checkout_input = services.CheckoutInput(
            idempotency_key=data["idempotency_key"],
            lines=[
                services.CartLineInput(product_id=line["product"], qty=line["qty"])
                for line in data["lines"]
            ],
            payments=[
                PaymentInput(method=p["method"], tendered=p["tendered"], reference=p["reference"])
                for p in data["payments"]
            ],
            expected_total=data["expected_total"],
        )
        try:
            result = services.checkout(request.user, checkout_input)
        except (
            services.NoOpenSessionError,
            services.IdempotencyConflictError,
            services.PriceChangedError,
        ) as exc:
            raise Conflict(str(exc)) from exc
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        sale = (
            Sale.objects.select_related("cashier")
            .prefetch_related("lines", "payments__method")
            .get(pk=result.sale.pk)
        )
        code = status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
        return Response(SaleSerializer(sale).data, status=code)


def _sale_for_receipt(pk: int) -> Sale:
    return get_object_or_404(
        Sale.objects.select_related("cashier").prefetch_related("lines", "payments__method"),
        pk=pk,
    )


class ReceiptView(APIView):
    """The receipt of a sale, for the print view that opens after checkout."""

    permission_classes = [SignedIn]

    @extend_schema(
        responses={200: SaleReceiptSerializer, 404: OpenApiResponse(description="No such sale")}
    )
    def get(self, request: Request, pk: int) -> Response:
        return Response(SaleReceiptSerializer(build_receipt(_sale_for_receipt(pk))).data)


class ReceiptReprintView(APIView):
    """A reprint: the same receipt marked COPY, recorded in the audit log."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=None,
        responses={200: SaleReceiptSerializer, 404: OpenApiResponse(description="No such sale")},
    )
    def post(self, request: Request, pk: int) -> Response:
        assert isinstance(request.user, User)
        sale = _sale_for_receipt(pk)
        with transaction.atomic():
            audit.record(
                actor=request.user,
                action="sale.reprint",
                object_type="sale",
                object_id=sale.pk,
                after={"number": sale.number},
            )
        return Response(SaleReceiptSerializer(build_receipt(sale, copy=True)).data)

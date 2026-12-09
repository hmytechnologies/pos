from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn, require
from apps.accounts.models import User
from apps.core.dates import eat_day_bounds
from apps.core.exceptions import Conflict
from apps.core.pagination import Pagination, paginated
from apps.payments.services import PaymentInput
from apps.store import audit
from apps.tax.services import NoTaxRateError

from . import services
from .models import Sale
from .receipt import build_receipt
from .serializers import (
    ApprovalProblemSerializer,
    CheckoutRequestSerializer,
    HeldCartSerializer,
    HoldRequestSerializer,
    QuoteRequestSerializer,
    QuoteSerializer,
    ResumedCartSerializer,
    SaleCashierSerializer,
    SaleQuerySerializer,
    SaleReceiptSerializer,
    SaleSerializer,
    SaleSummarySerializer,
    VoidRequestSerializer,
)


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


def _discount(data: dict[str, Any] | None) -> services.DiscountInput | None:
    if data is None:
        return None
    return services.DiscountInput(
        kind=data["kind"], value=data["value"], reason=data["reason"], approval=data["approval"]
    )


def _override(data: dict[str, Any] | None) -> services.PriceOverrideInput | None:
    if data is None:
        return None
    return services.PriceOverrideInput(
        unit_price=data["unit_price"], reason=data["reason"], approval=data["approval"]
    )


def _cart_lines(data: dict[str, Any]) -> list[services.CartLineInput]:
    return [
        services.CartLineInput(
            product_id=line["product"],
            qty=line["qty"],
            price_override=_override(line.get("price_override")),
            discount=_discount(line.get("discount")),
        )
        for line in data["lines"]
    ]


def _approval_problem(
    exc: services.ApprovalRequiredError | services.ApprovalInvalidError,
) -> Response:
    code = (
        "approval_required"
        if isinstance(exc, services.ApprovalRequiredError)
        else "approval_invalid"
    )
    body = {
        "detail": str(exc),
        "code": code,
        "approvals": [
            {
                "action": n.action,
                "line": n.line,
                "product": n.target.product,
                "qty": n.target.qty,
                "sale_total": n.target.sale_total,
                "price_tier": n.target.price_tier,
            }
            for n in exc.needed
        ],
    }
    return Response(ApprovalProblemSerializer(body).data, status=status.HTTP_403_FORBIDDEN)


APPROVAL_403 = OpenApiResponse(
    ApprovalProblemSerializer,
    description="A discount or price override needs a manager's approval (ask for one with "
    "POST /api/approvals and resend with its token), or the token sent was refused",
)


class CartQuoteView(APIView):
    """Stateless price of a cart (D8). Changes nothing; the till calls it after every edit."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=QuoteRequestSerializer,
        responses={
            200: QuoteSerializer,
            403: APPROVAL_403,
            409: OpenApiResponse(description="No tax rate is set for a product's tax category"),
        },
    )
    def post(self, request: Request) -> Response:
        assert isinstance(request.user, User)
        serializer = QuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = services.quote(
                request.user,
                _cart_lines(data),
                _discount(data.get("sale_discount")),
                price_tier=data["price_tier"],
            )
        except (services.ApprovalRequiredError, services.ApprovalInvalidError) as exc:
            return _approval_problem(exc)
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
            403: APPROVAL_403,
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
            lines=_cart_lines(data),
            sale_discount=_discount(data.get("sale_discount")),
            payments=[
                PaymentInput(method=p["method"], tendered=p["tendered"], reference=p["reference"])
                for p in data["payments"]
            ],
            expected_total=data["expected_total"],
            buyer=services.BuyerInput(
                name=data["buyer_name"],
                id_type=data["buyer_id_type"],
                id_number=data["buyer_id_number"],
            ),
            price_tier=data["price_tier"],
        )
        try:
            result = services.checkout(request.user, checkout_input)
        except (services.ApprovalRequiredError, services.ApprovalInvalidError) as exc:
            return _approval_problem(exc)
        except (
            services.NoOpenSessionError,
            services.IdempotencyConflictError,
            services.PriceChangedError,
        ) as exc:
            raise Conflict(str(exc)) from exc
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        code = status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
        sale = _full(Sale.objects.all()).get(pk=result.sale.pk)
        return Response(SaleSerializer(sale).data, status=code)


def _full(sales: QuerySet[Sale]) -> QuerySet[Sale]:
    return sales.select_related("cashier", "void__user", "void__manager").prefetch_related(
        "lines", "payments__method"
    )


def _visible_sale(request: Request, pk: int) -> Sale:
    """The sale with its lines and payments, if the user may see it (404 otherwise)."""
    sale = _full(services.visible_sales(_actor(request))).filter(pk=pk).first()
    if sale is None:
        raise NotFound("No such sale.")
    return sale


NO_SUCH_SALE = OpenApiResponse(description="No such sale, or not one of yours")


class SaleListView(APIView):
    """Sales history (FR-038), newest first. Cashiers see only their own sales; users with
    view_reports or void_sale see everyone's."""

    permission_classes = [SignedIn]

    @extend_schema(
        operation_id="sales_list",
        parameters=[SaleQuerySerializer],
        responses=paginated("PaginatedSaleList", SaleSummarySerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        query = SaleQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        sales = services.visible_sales(_actor(request)).select_related("cashier")
        if "date_from" in params:
            start, _ = eat_day_bounds(params["date_from"], params["date_from"])
            sales = sales.filter(created_at__gte=start)
        if "date_to" in params:
            _, end = eat_day_bounds(params["date_to"], params["date_to"])
            sales = sales.filter(created_at__lt=end)
        if "cashier" in params:
            sales = sales.filter(cashier_id=params["cashier"])
        if params.get("number", "").strip():
            sales = sales.filter(number__icontains=params["number"].strip())
        if "status" in params:
            sales = sales.filter(status=params["status"])
        if "min_total" in params:
            sales = sales.filter(total__gte=params["min_total"])
        if "max_total" in params:
            sales = sales.filter(total__lte=params["max_total"])
        paginator = Pagination()
        page = paginator.paginate_queryset(sales, request)
        return paginator.get_paginated_response(SaleSummarySerializer(page, many=True).data)


class SaleCashierListView(APIView):
    """Who made the sales you can see, by username: the sales history's cashier filter.
    Cashiers get only themselves."""

    permission_classes = [SignedIn]

    @extend_schema(operation_id="sales_cashiers_list", responses=SaleCashierSerializer(many=True))
    def get(self, request: Request) -> Response:
        sales = services.visible_sales(_actor(request))
        cashiers = User.objects.filter(pk__in=sales.values("cashier")).order_by("username")
        return Response(SaleCashierSerializer(cashiers, many=True).data)


class SaleDetailView(APIView):
    """One sale with its lines, payments and reversals, buyer details and void."""

    permission_classes = [SignedIn]

    @extend_schema(responses={200: SaleSerializer, 404: NO_SUCH_SALE})
    def get(self, request: Request, pk: int) -> Response:
        return Response(SaleSerializer(_visible_sale(request, pk)).data)


class SaleVoidView(APIView):
    """Void a sale from today (FR-037): stock returns, payments are reversed and the sale
    stays visible as voided. Users without void_sale need a manager's approval."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=VoidRequestSerializer,
        responses={
            200: SaleSerializer,
            403: OpenApiResponse(
                ApprovalProblemSerializer,
                description="A manager's approval is needed (ask for a void_sale approval "
                "with POST /api/approvals and resend with its token), or the token was refused",
            ),
            404: NO_SUCH_SALE,
            409: OpenApiResponse(
                description="Already voided, not from today, made in another branch, or no "
                "open register session"
            ),
        },
    )
    def post(self, request: Request, pk: int) -> Response:
        serializer = VoidRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            services.void_sale(_actor(request), pk, data["reason"], data["approval"])
        except services.SaleNotFoundError as exc:
            raise NotFound(str(exc)) from exc
        except (services.ApprovalRequiredError, services.ApprovalInvalidError) as exc:
            return _approval_problem(exc)
        except (
            services.NoOpenSessionError,
            services.AlreadyVoidedError,
            services.VoidRefusedError,
        ) as exc:
            raise Conflict(str(exc)) from exc
        return Response(SaleSerializer(_full(Sale.objects.all()).get(pk=pk)).data)


class ReceiptView(APIView):
    """The receipt of a sale, for the print view that opens after checkout."""

    permission_classes = [SignedIn]

    @extend_schema(responses={200: SaleReceiptSerializer, 404: NO_SUCH_SALE})
    def get(self, request: Request, pk: int) -> Response:
        return Response(SaleReceiptSerializer(build_receipt(_visible_sale(request, pk))).data)


class ReceiptReprintView(APIView):
    """A reprint: the same receipt marked COPY, recorded in the audit log."""

    permission_classes = [SignedIn]

    @extend_schema(request=None, responses={200: SaleReceiptSerializer, 404: NO_SUCH_SALE})
    def post(self, request: Request, pk: int) -> Response:
        sale = _visible_sale(request, pk)
        with transaction.atomic():
            audit.record(
                actor=_actor(request),
                action="sale.reprint",
                object_type="sale",
                object_id=sale.pk,
                after={"number": sale.number},
            )
        return Response(SaleReceiptSerializer(build_receipt(sale, copy=True)).data)


NO_SUCH_HELD = OpenApiResponse(
    description="No such held cart, or one held by someone else and you lack resume_held"
)
ALREADY_RESUMED = "The held cart has already been resumed"


class HeldCartListView(APIView):
    """Held carts (FR-039). Holding never touches stock. Users with resume_held see and
    resume everyone's held carts; others only their own."""

    permission_classes = [SignedIn]

    @extend_schema(operation_id="held_carts_list", responses=HeldCartSerializer(many=True))
    def get(self, request: Request) -> Response:
        carts = services.visible_held_carts(_actor(request))
        return Response(HeldCartSerializer(carts, many=True).data)

    @extend_schema(
        operation_id="held_carts_create",
        request=HoldRequestSerializer,
        responses={
            201: HeldCartSerializer,
            409: OpenApiResponse(description="No tax rate is set for a product's tax category"),
        },
        description="Hold the current cart; the till then clears it. Only products and "
        "quantities are held: discounts and price overrides are not, so re-apply them "
        "after resuming.",
    )
    def post(self, request: Request) -> Response:
        serializer = HoldRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lines = [
            services.CartLineInput(product_id=line["product"], qty=line["qty"])
            for line in serializer.validated_data["lines"]
        ]
        try:
            held = services.hold_cart(
                _actor(request), lines, serializer.validated_data["price_tier"]
            )
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        return Response(HeldCartSerializer(held).data, status=status.HTTP_201_CREATED)


class HeldCartResumeView(APIView):
    """Resume a held cart, once: concurrent resumes give one winner. The lines come back
    re-quoted at the cart's price tier and current prices and rates; lines for
    deactivated products are dropped and listed with a reason."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=None,
        responses={
            200: ResumedCartSerializer,
            404: NO_SUCH_HELD,
            409: OpenApiResponse(
                description=f"{ALREADY_RESUMED}, no open register session, or no tax "
                "rate is set for a product's tax category (the cart stays held)"
            ),
        },
    )
    def post(self, request: Request, pk: int) -> Response:
        try:
            resumed = services.resume_held_cart(_actor(request), pk)
        except services.HeldCartNotFoundError as exc:
            raise NotFound(str(exc)) from exc
        except (services.AlreadyResumedError, services.NoOpenSessionError) as exc:
            raise Conflict(str(exc)) from exc
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        return Response(ResumedCartSerializer(resumed).data)


class HeldCartDetailView(APIView):
    """A manager deletes a held cart nobody will resume, such as one from an earlier day.
    The audit log keeps its contents."""

    permission_classes = [require("approve")]

    @extend_schema(
        responses={
            204: None,
            404: OpenApiResponse(description="No such held cart"),
            409: OpenApiResponse(description=ALREADY_RESUMED),
        }
    )
    def delete(self, request: Request, pk: int) -> Response:
        try:
            services.delete_held_cart(_actor(request), pk)
        except services.HeldCartNotFoundError as exc:
            raise NotFound(str(exc)) from exc
        except services.AlreadyResumedError as exc:
            raise Conflict(str(exc)) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)

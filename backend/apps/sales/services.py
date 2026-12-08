"""Cart quote (D8) and checkout: the only places line totals, VAT and the total are
worked out, and the only place a sale is written."""

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.core.dates import today_eat
from apps.fiscal import services as fiscal
from apps.fiscal.adapters import get_adapter
from apps.inventory import services as inventory
from apps.inventory.models import MovementType
from apps.inventory.services import QTY_STEP, qty_problem
from apps.payments import services as payments
from apps.payments.models import Payment
from apps.payments.services import PaymentInput
from apps.registers.services import lock_open_session
from apps.store.models import Store
from apps.tax.services import rate_for

from .models import Sale, SaleCounter, SaleLine
from .pricing import CENT, TaxedAmount, Totals, line_total, totals

MAX_LINES = 200
MAX_MONEY = Decimal("999999999999.99")  # numeric(14,2)


@dataclass(frozen=True)
class CartLineInput:
    product_id: int
    qty: Decimal


@dataclass(frozen=True)
class QuoteLine:
    product: Product
    qty: Decimal
    unit_price: Decimal
    tax_category: str
    tax_rate: Decimal
    line_total: Decimal


@dataclass(frozen=True)
class Quote:
    lines: list[QuoteLine]
    totals: Totals


def _line_errors(
    lines: list[CartLineInput], products: dict[int, Product]
) -> dict[int, dict[str, list[str]]]:
    """Errors keyed by line index, failing lines only: the shape DRF uses for list input."""
    errors: dict[int, dict[str, list[str]]] = {}
    for index, line in enumerate(lines):
        product = products.get(line.product_id)
        if product is None:
            errors[index] = {"product": ["Product not found."]}
        elif not product.is_active:
            errors[index] = {"product": [f"{product.name} is no longer sold."]}
        elif line.qty <= 0:
            errors[index] = {"qty": ["Quantity must be greater than zero."]}
        elif problem := qty_problem(product, line.qty):
            errors[index] = {"qty": [problem]}
    return errors


def quote(lines: list[CartLineInput]) -> Quote:
    """Price the cart at today's retail prices and the store's VAT rates (D6, D8).

    Line errors come back under `lines`, keyed by line index, so the till can mark the
    line at fault. A missing tax rate raises `NoTaxRateError`; it is never 0%.
    """
    if len(lines) > MAX_LINES:
        raise ValidationError({"lines": [f"A cart holds at most {MAX_LINES} lines."]})
    products = Product.objects.select_related("unit").in_bulk({line.product_id for line in lines})
    errors = _line_errors(lines, products)
    if errors:
        raise ValidationError({"lines": errors})

    jurisdiction = Store.load().jurisdiction if lines else ""
    on = today_eat()
    rates: dict[str, Decimal] = {}
    priced: list[QuoteLine] = []
    for line in lines:
        product = products[line.product_id]
        category = product.tax_category
        if category not in rates:
            rates[category] = rate_for(category, jurisdiction, on)
        amount = line_total(line.qty, product.retail_price)
        priced.append(
            QuoteLine(
                product=product,
                qty=line.qty,
                unit_price=product.retail_price,
                tax_category=category,
                tax_rate=rates[category],
                line_total=amount,
            )
        )
    result = totals(TaxedAmount(p.tax_category, p.tax_rate, p.line_total) for p in priced)
    if result.subtotal > MAX_MONEY:
        raise ValidationError({"lines": ["The cart total is too large."]})
    return Quote(lines=priced, totals=result)


class NoOpenSessionError(Exception):
    """The cashier has no open register session to sell in."""


class IdempotencyConflictError(Exception):
    """The idempotency key was already used for a different request (409)."""


class PriceChangedError(Exception):
    """The total no longer matches the quote the till showed (409): re-quote and retry."""


@dataclass(frozen=True)
class CheckoutInput:
    idempotency_key: UUID
    lines: list[CartLineInput]
    payments: list[PaymentInput]
    expected_total: Decimal  # the total of the quote the cashier saw


@dataclass(frozen=True)
class CheckoutResult:
    sale: Sale
    created: bool  # False: a retry of a request that already made this sale


def request_hash(actor: User, data: CheckoutInput) -> str:
    """Fingerprint of who sent what, with numbers normalised ("2" == "2.000")."""
    canonical = {
        "cashier": actor.pk,
        "lines": [[line.product_id, str(line.qty.quantize(QTY_STEP))] for line in data.lines],
        "payments": [
            [p.method, str(p.tendered.quantize(CENT)), p.reference.strip()] for p in data.payments
        ],
        "expected_total": str(data.expected_total.quantize(CENT)),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _replay(key: UUID, digest: str) -> CheckoutResult | None:
    existing = Sale.objects.filter(idempotency_key=key).first()
    if existing is None:
        return None
    if existing.request_hash != digest:
        raise IdempotencyConflictError(
            "This idempotency key was already used for a different sale. "
            "Start a new sale to get a new key."
        )
    return CheckoutResult(sale=existing, created=False)


def checkout(actor: User, data: CheckoutInput) -> CheckoutResult:
    """Complete a sale in one transaction (FR-044, BR-001, BR-002, BR-005, BR-007, D5–D9).

    A retry with the same key and the same request returns the original sale; the same
    key with a different request raises `IdempotencyConflictError`.
    """
    digest = request_hash(actor, data)
    if replay := _replay(data.idempotency_key, digest):
        return replay
    if not data.lines:
        raise ValidationError({"lines": ["The cart is empty."]})
    try:
        return _checkout(actor, data, digest)
    except IntegrityError:
        # Two requests with one key from different sessions: the unique key lets one in.
        if replay := _replay(data.idempotency_key, digest):
            return replay
        raise


@transaction.atomic
def _checkout(actor: User, data: CheckoutInput, digest: str) -> CheckoutResult:
    # Lock order (D5): register session, sale counter, stock balances by product_id.
    session = lock_open_session(actor)
    if session is None:
        raise NoOpenSessionError("Open the register before selling.")
    # A double-click waits on the session lock above, then finds the first sale here.
    if replay := _replay(data.idempotency_key, digest):
        return replay

    priced = quote(data.lines)
    if priced.totals.total != data.expected_total:
        raise PriceChangedError(
            f"Prices changed since the cart was priced: the total is now "
            f"TZS {priced.totals.total:,.0f}, not TZS {data.expected_total:,.0f}. "
            "Check the cart and pay again."
        )
    planned = payments.plan(priced.totals.total, data.payments)
    adapter = get_adapter()
    branch = session.register.branch

    SaleCounter.objects.get_or_create(branch=branch)
    counter = SaleCounter.objects.select_for_update().get(branch=branch)
    inventory.lock_balances(branch, [line.product.pk for line in priced.lines])

    counter.last_number += 1
    counter.save(update_fields=["last_number"])
    t = priced.totals
    sale = Sale.objects.create(
        number=f"{branch.code}-{counter.last_number:06d}",
        seq=counter.last_number,
        branch=branch,
        register_session=session,
        cashier=actor,
        idempotency_key=data.idempotency_key,
        request_hash=digest,
        subtotal=t.subtotal,
        discount_total=t.discount_total,
        vat_breakdown=[
            {
                "tax_category": g.tax_category,
                "rate": str(g.rate),
                "gross": str(g.gross),
                "vat": str(g.vat),
            }
            for g in t.vat
        ],
        vat_total=t.vat_total,
        total=t.total,
        fiscal_status=adapter.outbox_status,
    )
    _allow_lines_for(sale)
    lines = SaleLine.objects.bulk_create(
        [
            SaleLine(
                sale=sale,
                line_no=index,
                product=p.product,
                sku=p.product.sku,
                name=p.product.name,
                unit_code=p.product.unit.code,
                allows_fraction=p.product.unit.allows_fraction,
                qty=p.qty,
                unit_price=p.unit_price,
                unit_cost=p.product.last_cost,
                tax_category=p.tax_category,
                tax_rate=p.tax_rate,
                line_total=p.line_total,
            )
            for index, p in enumerate(priced.lines, start=1)
        ]
    )
    for line in sorted(lines, key=lambda x: (x.product_id, x.line_no)):
        try:
            inventory.apply_movement(
                product=line.product,
                branch=branch,
                type=MovementType.SALE,
                delta=-line.qty,
                user=actor,
                reference_type="Sale",
                reference_id=sale.pk,
            )
        except inventory.InsufficientStockError as exc:
            raise ValidationError(
                {"lines": {line.line_no - 1: {"qty": [f"Not enough stock. {exc}"]}}}
            ) from exc
    paid = payments.record(sale, planned, actor)
    fiscal.enqueue_sale(adapter, sale, _fiscal_payload(sale, lines, paid))
    return CheckoutResult(sale=sale, created=True)


def _allow_lines_for(sale: Sale) -> None:
    """Let this transaction insert lines for `sale` only. The sale-line insert trigger
    refuses lines for any other sale, so a saved sale never gains lines (D7). The
    setting is transaction-local and rolls back with a savepoint."""
    with connection.cursor() as cur:
        cur.execute("SELECT set_config('pos.sale_in_progress', %s, true)", [str(sale.pk)])


def _fiscal_payload(sale: Sale, lines: list[SaleLine], paid: list[Payment]) -> dict[str, Any]:
    """What an R2 adapter needs to report the sale; amounts as decimal strings."""
    return {
        "number": sale.number,
        "branch": sale.branch.code,
        "created_at": sale.created_at.isoformat(),
        "lines": [
            {
                "sku": line.sku,
                "name": line.name,
                "qty": str(line.qty),
                "unit_price": str(line.unit_price),
                "discount": str(line.line_discount),
                "tax_category": line.tax_category,
                "tax_rate": str(line.tax_rate),
                "line_total": str(line.line_total),
            }
            for line in lines
        ],
        "subtotal": str(sale.subtotal),
        "discount_total": str(sale.discount_total),
        "vat": sale.vat_breakdown,
        "vat_total": str(sale.vat_total),
        "total": str(sale.total),
        "payments": [
            {
                "method": p.method.type,
                "amount": str(p.amount),
                "reference": p.reference,
                "manually_recorded": p.manually_recorded,
            }
            for p in paid
        ],
    }

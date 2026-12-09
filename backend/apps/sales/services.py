"""Cart quote (D8), checkout and void: the only places line totals, VAT and the total
are worked out, and the only places a sale is written."""

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import approvals
from apps.accounts.models import Approval, ApprovalAction, User
from apps.accounts.permissions import has_permission
from apps.catalog.models import PriceTier, Product, tier_price
from apps.core.dates import EAT, today_eat
from apps.fiscal import services as fiscal
from apps.fiscal.adapters import get_adapter
from apps.inventory import services as inventory
from apps.inventory.models import MovementType
from apps.inventory.services import QTY_STEP, qty_problem
from apps.payments import services as payments
from apps.payments.models import Payment
from apps.payments.services import PaymentInput
from apps.registers.services import lock_open_session
from apps.store import audit
from apps.store.models import Store
from apps.tax.services import rate_for

from .models import HeldCart, Sale, SaleCounter, SaleLine, SaleStatus, Void
from .pricing import (
    CENT,
    ZERO,
    DiscountKind,
    TaxedAmount,
    Totals,
    discount_amount,
    discount_pct,
    is_whole_tzs,
    line_total,
    spread,
    stacked_pct,
    totals,
)

MAX_LINES = 200
MAX_MONEY = Decimal("999999999999.99")  # numeric(14,2)


@dataclass(frozen=True)
class DiscountInput:
    kind: str  # DiscountKind
    value: Decimal  # percent, or whole TZS
    reason: str
    approval: str = ""  # token from POST /api/approvals when the discount needs one


@dataclass(frozen=True)
class PriceOverrideInput:
    unit_price: Decimal
    reason: str
    approval: str = ""


@dataclass(frozen=True)
class CartLineInput:
    product_id: int
    qty: Decimal
    price_override: PriceOverrideInput | None = None
    discount: DiscountInput | None = None


@dataclass(frozen=True)
class QuoteLine:
    product: Product
    qty: Decimal
    price_tier: str  # the tier whose price is the list price: retail on a fallback
    falls_back: bool  # a wholesale sale, but the product has no wholesale price
    list_price: Decimal  # the product's price in `price_tier`
    unit_price: Decimal  # the price charged: the list price unless overridden
    tax_category: str
    tax_rate: Decimal
    line_total: Decimal  # qty × unit price, before discounts
    line_discount: Decimal  # this line's own discount
    sale_discount_share: Decimal
    price_override: PriceOverrideInput | None  # None if the price is the list price
    discount: DiscountInput | None

    @property
    def net_total(self) -> Decimal:
        return self.line_total - self.line_discount - self.sale_discount_share


@dataclass(frozen=True)
class Approved:
    """A manager approval the cart needs, with the approval that covers it."""

    action: str
    line: int | None  # index into the cart lines; None for the sale discount
    approval: Approval


@dataclass(frozen=True)
class Quote:
    price_tier: str
    lines: list[QuoteLine]
    totals: Totals
    sale_discount: Decimal
    sale_discount_input: DiscountInput | None
    approvals: list[Approved]


@dataclass(frozen=True)
class NeededApproval:
    action: str
    line: int | None  # index into the cart lines; None for the sale discount
    target: approvals.Target  # what to send to POST /api/approvals with the PIN


class ApprovalRequiredError(Exception):
    """A discount or price override needs a manager's approval the cart does not carry (403)."""

    def __init__(self, needed: list[NeededApproval]) -> None:
        super().__init__(approvals.approval_needed_message(n.action for n in needed))
        self.needed = needed


class ApprovalInvalidError(Exception):
    """An approval token was refused: used, expired, or for something else (403)."""

    def __init__(self, message: str, needed: NeededApproval) -> None:
        super().__init__(message)
        self.needed = [needed]


def _line_errors(
    lines: list[CartLineInput], products: dict[int, Product]
) -> dict[int, dict[str, list[str]]]:
    """Errors keyed by line index, failing lines only: the shape DRF uses for list input."""
    errors: dict[int, dict[str, list[str]]] = {}
    for index, line in enumerate(lines):
        product = products.get(line.product_id)
        override = line.price_override
        if product is None:
            errors[index] = {"product": ["Product not found."]}
        elif not product.is_active:
            errors[index] = {"product": [f"{product.name} is no longer sold."]}
        elif line.qty <= 0:
            errors[index] = {"qty": ["Quantity must be greater than zero."]}
        elif problem := qty_problem(product, line.qty):
            errors[index] = {"qty": [problem]}
        elif override is not None and override.unit_price <= 0:
            errors[index] = {"price_override": ["The price must be greater than zero."]}
        elif override is not None and not override.reason.strip():
            errors[index] = {"price_override": ["Give a reason for the price change."]}
    return errors


def _discount_problem(base: Decimal, discount: DiscountInput, of: str) -> str | None:
    """Why `discount` cannot be taken off `base` (the `of` total), or None."""
    if discount.kind not in DiscountKind.values:
        return "Choose a percent or an amount."
    if discount.value <= 0:
        return "A discount must be greater than zero."
    if discount.kind == DiscountKind.PERCENT and discount.value > 100:
        return "A discount cannot be more than 100%."
    if discount.kind == DiscountKind.AMOUNT and not is_whole_tzs(discount.value):
        return "Enter the discount in whole shillings."
    if discount_amount(base, discount.kind, discount.value) > base:
        return f"A discount larger than the {of} total is refused."
    return None


def quote(
    actor: User,
    lines: list[CartLineInput],
    sale_discount: DiscountInput | None = None,
    *,
    price_tier: str = PriceTier.RETAIL,
    lock_approvals: bool = False,
) -> Quote:
    """Price the cart for `actor` at today's prices and the store's VAT rates (D6, D8).

    Each line's list price is the product's price in `price_tier`; a product without a
    wholesale price falls back to retail in a wholesale sale (FR-016). A price override
    replaces the list price. Each line's own discount comes off
    its total; the sale discount comes off what is left and is spread over the lines
    pro rata. VAT is then taken from the discounted totals.

    Line errors come back under `lines`, keyed by line index, so the till can mark the
    line at fault. A discount above `actor`'s limit, or a price override they may not
    make, raises `ApprovalRequiredError` unless it carries a manager's approval token;
    a bad token raises `ApprovalInvalidError`. A missing tax rate raises
    `NoTaxRateError`; it is never 0%.
    """
    if len(lines) > MAX_LINES:
        raise ValidationError({"lines": [f"A cart holds at most {MAX_LINES} lines."]})
    if price_tier not in PriceTier.values:
        raise ValidationError({"price_tier": ["Choose retail or wholesale."]})
    products = Product.objects.select_related("unit").in_bulk({line.product_id for line in lines})
    errors = _line_errors(lines, products)
    if errors:
        raise ValidationError({"lines": errors})

    listed = [tier_price(products[line.product_id], price_tier) for line in lines]
    gross: list[Decimal] = []
    own: list[Decimal] = []
    for index, line in enumerate(lines):
        list_price = listed[index][0]
        override = _effective_override(line, list_price)
        amount = line_total(line.qty, override.unit_price if override else list_price)
        gross.append(amount)
        own.append(ZERO)
        if line.discount is not None:
            if problem := _discount_problem(amount, line.discount, "line"):
                errors[index] = {"discount": [problem]}
            else:
                own[index] = discount_amount(amount, line.discount.kind, line.discount.value)
    if errors:
        raise ValidationError({"lines": errors})

    nets = [g - d for g, d in zip(gross, own, strict=True)]
    sale_amount = ZERO
    if sale_discount is not None:
        if problem := _discount_problem(sum(nets, ZERO), sale_discount, "sale"):
            raise ValidationError({"sale_discount": [problem]})
        sale_amount = discount_amount(sum(nets, ZERO), sale_discount.kind, sale_discount.value)
    shares = spread(sale_amount, nets)

    jurisdiction = Store.load().jurisdiction if lines else ""
    on = today_eat()
    rates: dict[str, Decimal] = {}
    priced: list[QuoteLine] = []
    for index, line in enumerate(lines):
        product = products[line.product_id]
        category = product.tax_category
        if category not in rates:
            rates[category] = rate_for(category, jurisdiction, on)
        list_price, used_tier = listed[index]
        override = _effective_override(line, list_price)
        priced.append(
            QuoteLine(
                product=product,
                qty=line.qty,
                price_tier=used_tier,
                falls_back=used_tier != price_tier,
                list_price=list_price,
                unit_price=override.unit_price if override else list_price,
                tax_category=category,
                tax_rate=rates[category],
                line_total=gross[index],
                line_discount=own[index],
                sale_discount_share=shares[index],
                price_override=override,
                discount=line.discount,
            )
        )
    result = totals(
        TaxedAmount(
            p.tax_category, p.tax_rate, p.line_total, p.line_discount + p.sale_discount_share
        )
        for p in priced
    )
    if result.subtotal > MAX_MONEY:
        raise ValidationError({"lines": ["The cart total is too large."]})
    approved = _approvals(actor, priced, sale_discount, price_tier, lock=lock_approvals)
    return Quote(
        price_tier=price_tier,
        lines=priced,
        totals=result,
        sale_discount=sale_amount,
        sale_discount_input=sale_discount,
        approvals=approved,
    )


REASON_ABOVE_LIMIT = "Give a reason for a discount above the usual limit."


def _effective_override(line: CartLineInput, list_price: Decimal) -> PriceOverrideInput | None:
    """The line's price override, or None if it asks for the list price anyway."""
    override = line.price_override
    if override is None or override.unit_price == list_price:
        return None
    return override


def _approvals(
    actor: User,
    lines: list[QuoteLine],
    sale_discount: DiscountInput | None,
    price_tier: str,
    *,
    lock: bool,
) -> list[Approved]:
    """Check which approvals the cart needs and that it carries valid ones (D4).

    Without `price_override`, any price override needs approval. A line discount is
    above the limit if it is more than `actor.discount_limit_pct` of the line; so is a
    sale discount that, on top of a line's own discount, takes more than the limit off
    any line. Limits compare exact percentages, before rounding to whole TZS.

    A discount above the limit needs a reason, and, without `discount_above_limit`,
    an approval (whose request carries the reason). A discount within the limit needs
    neither. A token sent for something that needs no approval is ignored.

    Line approvals are bound to the sale's price tier and the sale discount's to the
    total before it, so switching tiers re-checks every discount against the new
    prices, and an approval given at one tier does not cover the other.
    """
    limit = Fraction(actor.discount_limit_pct)
    unlimited = has_permission(actor, "discount_above_limit")
    needs: list[tuple[NeededApproval, str, dict[str, Any]]] = []
    no_reason: dict[int, dict[str, list[str]]] = {}
    own_pcts: list[Fraction] = []
    for index, q in enumerate(lines):
        override, discount = q.price_override, q.discount
        target = approvals.Target(product=q.product.pk, qty=q.qty, price_tier=price_tier)
        if override is not None and not has_permission(actor, "price_override"):
            needs.append(
                (
                    NeededApproval(ApprovalAction.PRICE_OVERRIDE, index, target),
                    override.approval,
                    approvals.price_override_payload(target, override.unit_price, override.reason),
                )
            )
        if discount is None:
            own_pcts.append(Fraction(0))
            continue
        pct = discount_pct(q.line_total, discount.kind, discount.value)
        own_pcts.append(pct)
        if pct <= limit:
            continue
        if unlimited:
            if not discount.reason.strip():
                no_reason[index] = {"discount": [REASON_ABOVE_LIMIT]}
        else:
            needs.append(
                (
                    NeededApproval(ApprovalAction.DISCOUNT_ABOVE_LIMIT, index, target),
                    discount.approval,
                    approvals.discount_payload(
                        target, discount.kind, discount.value, discount.reason
                    ),
                )
            )
    if no_reason:
        raise ValidationError({"lines": no_reason})
    if sale_discount is not None:
        base = sum((q.line_total - q.line_discount for q in lines), ZERO)
        sale_pct = discount_pct(base, sale_discount.kind, sale_discount.value)
        worst = max(
            (
                stacked_pct(pct, sale_pct)
                for pct, q in zip(own_pcts, lines, strict=True)
                if q.line_total > q.line_discount  # a fully discounted line takes no share
            ),
            default=sale_pct,
        )
        if worst > limit and unlimited and not sale_discount.reason.strip():
            raise ValidationError({"sale_discount": [REASON_ABOVE_LIMIT]})
        if worst > limit and not unlimited:
            sale_target = approvals.Target(sale_total=base)
            needs.append(
                (
                    NeededApproval(ApprovalAction.DISCOUNT_ABOVE_LIMIT, None, sale_target),
                    sale_discount.approval,
                    approvals.discount_payload(
                        sale_target, sale_discount.kind, sale_discount.value, sale_discount.reason
                    ),
                )
            )

    missing = [need for need, token, _ in needs if not token]
    if missing:
        raise ApprovalRequiredError(missing)
    approved: list[Approved] = []
    seen: set[str] = set()
    for need, token, payload in needs:
        if token in seen:
            raise ApprovalInvalidError(
                "This approval was already used. Ask a manager to approve again.", need
            )
        seen.add(token)
        try:
            approval = approvals.verify(actor, token, need.action, payload, lock=lock)
        except approvals.ApprovalRefusedError as exc:
            raise ApprovalInvalidError(str(exc), need) from exc
        approved.append(Approved(action=need.action, line=need.line, approval=approval))
    return approved


class NoOpenSessionError(Exception):
    """The cashier has no open register session to sell in."""


class IdempotencyConflictError(Exception):
    """The idempotency key was already used for a different request (409)."""


class PriceChangedError(Exception):
    """The total no longer matches the quote the till showed (409): re-quote and retry."""


@dataclass(frozen=True)
class BuyerInput:
    """Optional buyer details (FR-036). The ID type and number come together or not at all."""

    name: str = ""
    id_type: str = ""  # BuyerIdType
    id_number: str = ""

    def __bool__(self) -> bool:
        return bool(self.name or self.id_type or self.id_number)


@dataclass(frozen=True)
class CheckoutInput:
    idempotency_key: UUID
    lines: list[CartLineInput]
    payments: list[PaymentInput]
    expected_total: Decimal  # the total of the quote the cashier saw
    sale_discount: DiscountInput | None = None
    buyer: BuyerInput = BuyerInput()
    price_tier: str = PriceTier.RETAIL


@dataclass(frozen=True)
class CheckoutResult:
    sale: Sale
    created: bool  # False: a retry of a request that already made this sale


def _discount_key(d: DiscountInput | None) -> list[str] | None:
    if d is None:
        return None
    return [d.kind, str(d.value.quantize(CENT)), d.reason.strip(), d.approval]


def _override_key(o: PriceOverrideInput | None) -> list[str] | None:
    return None if o is None else [str(o.unit_price.quantize(CENT)), o.reason.strip(), o.approval]


def request_hash(actor: User, data: CheckoutInput) -> str:
    """Fingerprint of who sent what, with numbers normalised ("2" == "2.000")."""
    canonical = {
        "cashier": actor.pk,
        "lines": [
            [
                line.product_id,
                str(line.qty.quantize(QTY_STEP)),
                _override_key(line.price_override),
                _discount_key(line.discount),
            ]
            for line in data.lines
        ],
        "sale_discount": _discount_key(data.sale_discount),
        "payments": [
            [p.method, str(p.tendered.quantize(CENT)), p.reference.strip()] for p in data.payments
        ],
        "expected_total": str(data.expected_total.quantize(CENT)),
    }
    if data.buyer:  # left out when empty, so sales made before buyer details keep their hash
        b = data.buyer
        canonical["buyer"] = [b.name.strip(), b.id_type, b.id_number.strip()]
    if data.price_tier != PriceTier.RETAIL:  # left out for retail, as for the buyer
        canonical["price_tier"] = data.price_tier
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
    if bool(data.buyer.id_type) != bool(data.buyer.id_number.strip()):
        raise ValidationError({"buyer_id_number": ["Give the ID type and number together."]})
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

    # Approval rows are locked next. Only their requester can use them, and the
    # requester's checkouts already queue on the session row, so no lock cycle forms.
    priced = quote(
        actor, data.lines, data.sale_discount, price_tier=data.price_tier, lock_approvals=True
    )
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
        price_tier=priced.price_tier,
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
        buyer_name=data.buyer.name.strip(),
        buyer_id_type=data.buyer.id_type,
        buyer_id_number=data.buyer.id_number.strip(),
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
                price_tier=p.price_tier,
                unit_price=p.unit_price,
                unit_cost=p.product.last_cost,
                tax_category=p.tax_category,
                tax_rate=p.tax_rate,
                line_total=p.line_total,
                line_discount=p.line_discount,
                sale_discount_share=p.sale_discount_share,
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
    for approved in priced.approvals:
        approvals.consume(approved.approval, used_for_type="sale", used_for_id=sale.pk)
    _audit_price_changes(actor, sale, lines, priced)
    fiscal.enqueue_sale(adapter, sale, _fiscal_payload(sale, lines, paid))
    return CheckoutResult(sale=sale, created=True)


def _audit_price_changes(actor: User, sale: Sale, lines: list[SaleLine], priced: Quote) -> None:
    """One audit row per price override and per discount, naming the approving manager
    when one approved it. A seller using their own permission is the only user named."""
    approver = {(a.action, a.line): a.approval.approver for a in priced.approvals}
    for index, (line, q) in enumerate(zip(lines, priced.lines, strict=True)):
        where = {"line_no": line.line_no, "sku": line.sku}
        if q.price_override is not None:
            audit.record(
                actor=actor,
                approver=approver.get((ApprovalAction.PRICE_OVERRIDE, index)),
                action="sale.price_override",
                object_type="sale",
                object_id=sale.pk,
                before={**where, "unit_price": str(q.list_price)},
                after={
                    **where,
                    "unit_price": str(q.unit_price),
                    "reason": q.price_override.reason.strip(),
                },
            )
        if q.discount is not None:
            audit.record(
                actor=actor,
                approver=approver.get((ApprovalAction.DISCOUNT_ABOVE_LIMIT, index)),
                action="sale.discount",
                object_type="sale",
                object_id=sale.pk,
                before={**where, "line_total": str(q.line_total)},
                after={
                    **where,
                    "kind": q.discount.kind,
                    "value": str(q.discount.value),
                    "discount": str(q.line_discount),
                    "line_total": str(q.line_total - q.line_discount),
                    "reason": q.discount.reason.strip(),
                },
            )
    d = priced.sale_discount_input
    if d is not None:
        before_total = sum((q.line_total - q.line_discount for q in priced.lines), ZERO)
        audit.record(
            actor=actor,
            approver=approver.get((ApprovalAction.DISCOUNT_ABOVE_LIMIT, None)),
            action="sale.discount",
            object_type="sale",
            object_id=sale.pk,
            before={"total": str(before_total)},
            after={
                "kind": d.kind,
                "value": str(d.value),
                "discount": str(priced.sale_discount),
                "total": str(before_total - priced.sale_discount),
                "reason": d.reason.strip(),
            },
        )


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
        "buyer": {
            "name": sale.buyer_name,
            "id_type": sale.buyer_id_type,
            "id_number": sale.buyer_id_number,
        },
        "lines": [
            {
                "sku": line.sku,
                "name": line.name,
                "qty": str(line.qty),
                "unit_price": str(line.unit_price),
                "discount": str(line.line_discount),
                "sale_discount": str(line.sale_discount_share),
                "net_total": str(line.net_total),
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


def sees_all_sales(user: User) -> bool:
    """Owners and managers see every sale; anyone else, cashiers included, only their own.
    Whoever may void any sale must be able to find it."""
    return has_permission(user, "view_reports") or has_permission(user, "void_sale")


def visible_sales(user: User) -> QuerySet[Sale]:
    """The sales `user` may look up: in history, as a receipt, or to void."""
    sales = Sale.objects.all()
    return sales if sees_all_sales(user) else sales.filter(cashier=user)


class SaleNotFoundError(Exception):
    """No such sale, or not one the user may see (404)."""


class AlreadyVoidedError(Exception):
    """The sale was already voided (409)."""


class VoidRefusedError(Exception):
    """The sale cannot be voided here or now: not today's, or another branch's (409)."""


@transaction.atomic
def void_sale(actor: User, sale_id: int, reason: str, approval: str = "") -> Sale:
    """Void a completed sale from today, in one transaction (FR-037, BR-004).

    Writes the Void, one `void` stock movement per line so the stock returns, and one
    reversal per payment; the sale becomes voided and a fiscal outbox row is queued.
    The void counts against `actor`'s open register session, which it needs.

    Without `void_sale`, `actor` needs a manager's approval of this sale and reason
    (`ApprovalRequiredError`, or `ApprovalInvalidError` for a refused token).
    """
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": ["Give a reason for the void."]})
    # Lock order (D5): the voider's register session, the sale, then stock balances
    # by product_id. A second void of the same sale waits on the sale row, then
    # finds it voided.
    session = lock_open_session(actor)
    if session is None:
        raise NoOpenSessionError("Open the register before voiding a sale.")
    sale = visible_sales(actor).select_for_update().filter(pk=sale_id).first()
    if sale is None:
        raise SaleNotFoundError("No such sale.")
    if sale.status == SaleStatus.VOIDED:
        raise AlreadyVoidedError(f"Sale {sale.number} is already voided.")
    sold_on = sale.created_at.astimezone(EAT).date()
    if sold_on != today_eat():
        raise VoidRefusedError(
            f"Sale {sale.number} was made on {sold_on:%d/%m/%Y}. Only today's sales can be voided."
        )
    if sale.branch_id != session.register.branch_id:
        raise VoidRefusedError(f"Void sale {sale.number} at a till in the branch that made it.")

    approved: Approval | None = None
    if not has_permission(actor, "void_sale"):
        need = NeededApproval(ApprovalAction.VOID_SALE, None, approvals.Target())
        if not approval:
            raise ApprovalRequiredError([need])
        try:
            approved = approvals.verify(
                actor,
                approval,
                ApprovalAction.VOID_SALE,
                approvals.void_payload(sale.pk, reason),
                lock=True,
            )
        except approvals.ApprovalRefusedError as exc:
            raise ApprovalInvalidError(str(exc), need) from exc

    lines = list(sale.lines.select_related("product__unit").order_by("product_id", "line_no"))
    inventory.lock_balances(sale.branch, [line.product_id for line in lines])
    void = Void.objects.create(
        sale=sale,
        reason=reason,
        user=actor,
        manager=approved.approver if approved else actor,
        approval=approved,
        register_session=session,
    )
    for line in lines:
        inventory.apply_movement(
            product=line.product,
            branch=sale.branch,
            type=MovementType.VOID,
            delta=line.qty,
            user=actor,
            reference_type="Void",
            reference_id=void.pk,
            allows_fraction=line.allows_fraction,  # the unit as sold
        )
    reversals = payments.reverse(sale, actor)
    sale.status = SaleStatus.VOIDED
    sale.save(update_fields=["status"])
    if approved is not None:
        approvals.consume(approved, used_for_type="void", used_for_id=void.pk)
    audit.record(
        actor=actor,
        approver=approved.approver if approved else None,
        action="sale.void",
        object_type="sale",
        object_id=sale.pk,
        before={"number": sale.number, "status": SaleStatus.COMPLETED, "total": str(sale.total)},
        after={"number": sale.number, "status": SaleStatus.VOIDED, "reason": reason},
    )
    fiscal.enqueue_void(
        get_adapter(),
        sale,
        {
            "number": sale.number,
            "branch": sale.branch.code,
            "voided_at": void.created_at.isoformat(),
            "reason": reason,
            "total": str(sale.total),
            "payments": [
                {"method": p.method.type, "amount": str(p.amount), "reference": p.reference}
                for p in reversals
            ],
        },
    )
    return sale


# Held carts (FR-039). A held cart is a list of products and quantities: it never
# touches stock, and it carries no discounts or price overrides, whose approvals are
# bound to the prices of the moment. Resuming re-quotes it at current prices and rates.


class HeldCartNotFoundError(Exception):
    """No such waiting held cart, or one the user may not resume."""


class AlreadyResumedError(Exception):
    """Someone resumed the cart first (409)."""


@dataclass(frozen=True)
class DroppedLine:
    """A held line left out on resume, and why."""

    product: int
    sku: str
    name: str
    qty: Decimal
    reason: str


@dataclass(frozen=True)
class Resumed:
    held: HeldCart
    quote: Quote
    dropped: list[DroppedLine]


def resumes_any_held(user: User) -> bool:
    """`resume_held` resumes anyone's held cart; everyone resumes their own."""
    return has_permission(user, "resume_held")


def visible_held_carts(user: User) -> QuerySet[HeldCart]:
    """Held carts still waiting that `user` may resume, newest first. Carts from earlier
    EAT days stay listed until resumed or deleted."""
    carts = HeldCart.objects.filter(resumed_at__isnull=True).select_related("user")
    return carts if resumes_any_held(user) else carts.filter(user=user)


def hold_cart(
    actor: User, lines: list[CartLineInput], price_tier: str = PriceTier.RETAIL
) -> HeldCart:
    """Park the cart with its price tier. It is quoted first, so a cart that could not be
    sold now (unknown or inactive product, bad quantity, missing tax rate) is refused
    rather than held."""
    if not lines:
        raise ValidationError({"lines": ["The cart is empty."]})
    plain = [CartLineInput(product_id=line.product_id, qty=line.qty) for line in lines]
    priced = quote(actor, plain, price_tier=price_tier)
    cart = {
        "price_tier": priced.price_tier,
        "lines": [
            {
                "product": p.product.pk,
                "sku": p.product.sku,
                "name": p.product.name,
                "qty": str(p.qty),
            }
            for p in priced.lines
        ],
    }
    return HeldCart.objects.create(
        user=actor, cart=cart, item_count=len(priced.lines), total=priced.totals.total
    )


def held_tier(held: HeldCart) -> str:
    """The price tier a cart was held at; carts held before tiers existed are retail."""
    tier: str = held.cart.get("price_tier", PriceTier.RETAIL)
    return tier


def _lock_waiting(actor: User, held_id: int) -> HeldCart:
    """The held cart, locked FOR UPDATE, if `actor` may resume it. A cart someone else
    has just resumed raises AlreadyResumedError once their transaction commits."""
    held = HeldCart.objects.select_for_update().filter(pk=held_id).first()
    if held is None or (held.user_id != actor.pk and not resumes_any_held(actor)):
        raise HeldCartNotFoundError("No such held cart.")
    if held.resumed_at is not None:
        raise AlreadyResumedError("This held cart has already been resumed.")
    return held


def resume_held_cart(actor: User, held_id: int) -> Resumed:
    """Take the cart back to the till, once. Lines whose product was removed or deactivated,
    or whose quantity no longer suits the product's unit, are dropped with a reason; the
    rest are quoted at the cart's price tier and today's prices and rates. Needs an open
    register session. If the quote fails nothing changes, so the cart stays held."""
    with transaction.atomic():
        # D5: the session row first. A cart resumed away from an open till would leave
        # the held list with nowhere to be sold.
        if lock_open_session(actor) is None:
            raise NoOpenSessionError("Open the register before resuming a held cart.")
        held = _lock_waiting(actor, held_id)
        stored: list[dict[str, Any]] = held.cart.get("lines", [])
        products = Product.objects.select_related("unit").in_bulk(
            {int(line["product"]) for line in stored}
        )
        kept: list[CartLineInput] = []
        dropped: list[DroppedLine] = []
        for line in stored:
            qty = Decimal(line["qty"])
            product = products.get(int(line["product"]))
            reason = ""
            if product is None:
                reason = f"{line['name']} is no longer in the catalogue."
            elif not product.is_active:
                reason = f"{product.name} is no longer sold."
            elif problem := qty_problem(product, qty):
                reason = problem
            if reason:
                dropped.append(
                    DroppedLine(
                        product=int(line["product"]),
                        sku=line["sku"],
                        name=line["name"],
                        qty=qty,
                        reason=reason,
                    )
                )
            else:
                kept.append(CartLineInput(product_id=int(line["product"]), qty=qty))
        priced = quote(actor, kept, price_tier=held_tier(held))
        held.resumed_at = timezone.now()
        held.resumed_by = actor
        held.save(update_fields=["resumed_at", "resumed_by"])
    return Resumed(held=held, quote=priced, dropped=dropped)


def delete_held_cart(actor: User, held_id: int) -> None:
    """A manager discards a waiting held cart, such as one left from an earlier day.
    The audit log keeps what it held."""
    with transaction.atomic():
        held = HeldCart.objects.select_for_update().filter(pk=held_id).first()
        if held is None:
            raise HeldCartNotFoundError("No such held cart.")
        if held.resumed_at is not None:
            raise AlreadyResumedError("This held cart has already been resumed.")
        audit.record(
            actor=actor,
            action="held_cart.delete",
            object_type="held_cart",
            object_id=held.pk,
            before={
                "user": held.user_id,
                "created_at": held.created_at.isoformat(),
                "item_count": held.item_count,
                "total": str(held.total),
                "cart": held.cart,
            },
        )
        held.delete()

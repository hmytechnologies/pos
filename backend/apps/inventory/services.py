"""The only place stock changes. Every change writes a StockMovement (conventions)."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import connection, transaction
from django.db.models import DecimalField, F, OuterRef, QuerySet, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import approvals
from apps.accounts.models import Approval, ApprovalAction, User
from apps.accounts.permissions import has_permission
from apps.catalog import services as catalog_services
from apps.catalog.models import Product, Unit
from apps.store import audit
from apps.store.models import Branch, Setting
from apps.store.services import default_branch

from .models import (
    AdjustmentReason,
    GoodsReceipt,
    GoodsReceiptLine,
    MovementType,
    ReceiptStatus,
    StockAdjustment,
    StockBalance,
    StockMovement,
)

QTY_STEP = Decimal("0.001")
QTY_MAX = Decimal("999999999.999")  # numeric(12,3)
CENT = Decimal("0.01")
COST_MAX = Decimal("999999999999.99")  # numeric(14,2)


class InsufficientStockError(Exception):
    """A stock decrease would take the balance below zero while negative stock is off."""


class ReceiptStateError(Exception):
    """The receipt is not in a state that allows the action (already confirmed)."""


class AdjustmentApprovalRequiredError(Exception):
    """The adjuster lacks `stock_adjust` and sent no manager approval (403)."""


class AdjustmentApprovalInvalidError(Exception):
    """The adjustment approval token was refused (403)."""


@dataclass(frozen=True)
class ReceiptLineInput:
    """`qty` and `unit_cost` are in the purchase unit when `in_purchase_unit`, else in
    the sale unit."""

    product: Product
    qty: Decimal
    unit_cost: Decimal
    in_purchase_unit: bool = False


def qty_problem(product: Product, qty: Decimal, allows_fraction: bool | None = None) -> str | None:
    """Why `qty` is not a valid quantity of `product`, or None. Quantities have at most
    3 decimals, and are whole numbers unless the unit allows fractions (D12).
    `allows_fraction` replaces the unit's own flag, for a qty recorded under an earlier unit."""
    if allows_fraction is None:
        allows_fraction = product.unit.allows_fraction
    return _unit_qty_problem(product, product.unit.code, allows_fraction, qty)


def _unit_qty_problem(
    product: Product, unit_code: str, allows_fraction: bool, qty: Decimal
) -> str | None:
    if qty != qty.quantize(QTY_STEP):
        return "At most 3 decimal places."
    if not allows_fraction and qty != qty.to_integral_value():
        return f"{product.name} is counted in whole {unit_code}; no fractions."
    return None


def check_qty(product: Product, qty: Decimal, allows_fraction: bool | None = None) -> None:
    problem = qty_problem(product, qty, allows_fraction)
    if problem:
        raise ValidationError({"qty": [problem]})


def apply_movement(
    *,
    product: Product,
    branch: Branch,
    type: str,
    delta: Decimal,
    user: User,
    reference_type: str = "",
    reference_id: int | str = "",
    allows_fraction: bool | None = None,
    purchase_qty: Decimal | None = None,
    purchase_unit: str = "",
) -> StockMovement:
    """Lock the balance row, apply `delta` and write the movement. Must run in a transaction.

    `allows_fraction` overrides the product's current unit when `delta` undoes a qty
    recorded earlier: a void returns what the sale line recorded, even if the unit
    has since changed from kg to piece. `purchase_qty` and `purchase_unit` record, for
    reference, the qty as received in a purchase unit; `delta` is in the sale unit.

    Callers touching several products lock them in `product_id` order (D5), and lock
    every balance before inserting rows that reference the products (sale lines), so
    no lock is waited on while holding one a later caller needs.
    """
    assert connection.in_atomic_block, "apply_movement must run inside transaction.atomic()"
    if delta == 0:
        raise ValueError("A stock movement needs a non-zero quantity.")
    check_qty(product, abs(delta), allows_fraction)  # D12, enforced so no caller skips it
    StockBalance.objects.get_or_create(product=product, branch=branch)
    balance = StockBalance.objects.select_for_update().get(product=product, branch=branch)
    before = balance.qty
    after = before + delta
    if delta < 0 and after < 0 and not Setting.load().allow_negative_stock:
        raise InsufficientStockError(f"{product.name}: {before} on hand, {-delta} requested.")
    balance.qty = after
    balance.save(update_fields=["qty"])
    movement = StockMovement.objects.create(
        product=product,
        branch=branch,
        type=type,
        qty_delta=delta,
        qty_before=before,
        qty_after=after,
        reference_type=reference_type,
        reference_id=str(reference_id),
        purchase_qty=purchase_qty,
        purchase_unit=purchase_unit,
        user=user,
    )
    if delta < 0 and after < 0:
        # Only reached while the owner's negative-stock override is on (FR-025).
        audit.record(
            actor=user,
            action="stock.negative_override",
            object_type="product",
            object_id=product.pk,
            before={"qty": str(before)},
            after={
                "sku": product.sku,
                "name": product.name,
                "qty": str(after),
                "movement": movement.pk,
                "reference_type": reference_type,
                "reference_id": str(reference_id),
            },
        )
    return movement


def lock_balances(branch: Branch, product_ids: list[int]) -> None:
    """Lock the balance rows of `product_ids` in product_id order (D5), creating missing
    ones. Callers then insert rows that reference the products, and `apply_movement`
    finds its row already locked.

    One product at a time: inserting a missing row locks it too, so creating every
    missing row first would take those locks out of product_id order.
    """
    assert connection.in_atomic_block, "lock_balances must run inside transaction.atomic()"
    for product_id in sorted(set(product_ids)):
        StockBalance.objects.get_or_create(product_id=product_id, branch=branch)
        StockBalance.objects.select_for_update().get(product_id=product_id, branch=branch)


@transaction.atomic
def record_opening_stock(actor: User, product: Product, qty: Decimal) -> StockMovement:
    """First stock for a product. Later corrections are adjustments (M12)."""
    branch = default_branch()
    check_qty(product, qty)
    # Lock the balance row first so a concurrent opening or receipt cannot slip in between
    # the history check and the movement.
    StockBalance.objects.get_or_create(product=product, branch=branch)
    StockBalance.objects.select_for_update().get(product=product, branch=branch)
    if StockMovement.objects.filter(product=product, branch=branch).exists():
        raise ValidationError(
            {"product": [f"{product.name} already has stock history; opening stock is set once."]}
        )
    return apply_movement(
        product=product, branch=branch, type=MovementType.OPENING, delta=qty, user=actor
    )


def record_opening_stock_for_new_products(
    actor: User, items: list[tuple[Product, Decimal]], *, reference_type: str = ""
) -> int:
    """Opening stock for products created in the caller's transaction (CSV import), in
    bulk: one balance row and one `opening` movement each. No other transaction can see
    these products yet, so no balance rows exist and nothing needs locking. Returns the
    number of movements written."""
    assert connection.in_atomic_block, "must run inside the transaction that made the products"
    for product, qty in items:
        if qty <= 0:
            raise ValueError("Opening stock must be positive.")
        check_qty(product, qty)
    if not items:
        return 0
    ids = [p.pk for p, _ in items]
    if StockBalance.objects.filter(product_id__in=ids).exists():
        raise ValueError("Bulk opening stock is only for products with no stock history.")
    branch = default_branch()
    StockBalance.objects.bulk_create(
        [StockBalance(product=p, branch=branch, qty=qty) for p, qty in items], batch_size=1000
    )
    StockMovement.objects.bulk_create(
        [
            StockMovement(
                product=p,
                branch=branch,
                type=MovementType.OPENING,
                qty_delta=qty,
                qty_before=Decimal(0),
                qty_after=qty,
                reference_type=reference_type,
                user=actor,
            )
            for p, qty in items
        ],
        batch_size=1000,
    )
    return len(items)


def _receipt_line(line: ReceiptLineInput) -> GoodsReceiptLine | dict[str, list[str]]:
    """The line converted to sale units, or its errors keyed by field. Goods received in
    the purchase unit raise the balance by qty × factor sale units, and cost
    unit_cost ÷ factor per sale unit, half-up to 2 dp (FR-015)."""
    product = line.product
    sale_unit: Unit = product.unit
    if not line.in_purchase_unit:
        unit, factor = sale_unit, Decimal(1)
    elif product.purchase_unit is None or product.conversion_factor is None:
        return {"in_purchase_unit": [f"{product.name} has no purchase unit."]}
    else:
        unit, factor = product.purchase_unit, product.conversion_factor
    if problem := _unit_qty_problem(product, unit.code, unit.allows_fraction, line.qty):
        return {"qty": [problem]}
    sale_qty = line.qty * factor
    if sale_qty > QTY_MAX:
        return {"qty": [f"At most {QTY_MAX} {sale_unit.code} in one line."]}
    if problem := qty_problem(product, sale_qty):
        return {
            "qty": [f"{line.qty} {unit.code} is {sale_qty.normalize()} {sale_unit.code}: {problem}"]
        }
    sale_unit_cost = (line.unit_cost / factor).quantize(CENT, ROUND_HALF_UP)
    if sale_unit_cost > COST_MAX:
        return {"unit_cost": [f"Cost per {sale_unit.code} would exceed {COST_MAX}."]}
    return GoodsReceiptLine(
        product=product,
        qty=line.qty,
        unit_cost=line.unit_cost,
        in_purchase_unit=line.in_purchase_unit,
        unit_code=unit.code,
        factor=factor,
        sale_qty=sale_qty,
        sale_unit_cost=sale_unit_cost,
    )


@transaction.atomic
def create_receipt(
    actor: User, supplier_name: str, reference: str, lines: list[ReceiptLineInput]
) -> GoodsReceipt:
    """Save a draft. It changes no stock until confirmed (BR-008). Each line keeps the
    unit, factor and sale-unit qty and cost it was entered with, so a later change to the
    product's conversion does not alter it."""
    rows = [_receipt_line(line) for line in lines]
    if any(isinstance(row, dict) for row in rows):
        # Same shape as the serializer's nested errors, so the form marks the exact line.
        raise ValidationError({"lines": [row if isinstance(row, dict) else {} for row in rows]})
    receipt = GoodsReceipt.objects.create(
        branch=default_branch(), supplier_name=supplier_name, reference=reference, user=actor
    )
    for row in rows:
        assert isinstance(row, GoodsReceiptLine)
        row.receipt = receipt
    GoodsReceiptLine.objects.bulk_create(rows)  # type: ignore[arg-type]
    audit.record(
        actor=actor,
        action="receipt.create",
        object_type="GoodsReceipt",
        object_id=receipt.pk,
        after={"supplier_name": supplier_name, "reference": reference, "lines": len(lines)},
    )
    return receipt


@transaction.atomic
def confirm_receipt(actor: User, receipt_id: int) -> GoodsReceipt:
    """Raise each product's balance by the line's sale-unit qty, write one `receipt`
    movement per line and set the product's cost to the line's sale-unit cost (with
    price history)."""
    receipt = GoodsReceipt.objects.select_for_update().get(pk=receipt_id)
    if receipt.status != ReceiptStatus.DRAFT:
        raise ReceiptStateError("This receipt is already confirmed.")
    lines = list(receipt.lines.select_related("product__unit").order_by("product_id", "id"))
    for line in lines:
        apply_movement(
            product=line.product,
            branch=receipt.branch,
            type=MovementType.RECEIPT,
            delta=line.sale_qty,
            user=actor,
            reference_type="GoodsReceipt",
            reference_id=receipt.pk,
            purchase_qty=line.qty if line.in_purchase_unit else None,
            purchase_unit=line.unit_code if line.in_purchase_unit else "",
        )
        catalog_services.set_last_cost(actor, line.product_id, line.sale_unit_cost)
    receipt.status = ReceiptStatus.CONFIRMED
    receipt.confirmed_at = timezone.now()
    receipt.save(update_fields=["status", "confirmed_at"])
    audit.record(
        actor=actor,
        action="receipt.confirm",
        object_type="GoodsReceipt",
        object_id=receipt.pk,
        before={"status": ReceiptStatus.DRAFT},
        after={"status": ReceiptStatus.CONFIRMED},
    )
    return receipt


@dataclass(frozen=True)
class AdjustmentInput:
    """Either a count, with the qty the adjuster saw when counting (`expected_qty`),
    or the delta the stock changes by."""

    product: Product
    reason: str
    counted_qty: Decimal | None = None
    expected_qty: Decimal | None = None
    delta: Decimal | None = None
    note: str = ""


@transaction.atomic
def adjust_stock(actor: User, data: AdjustmentInput, approval: str = "") -> StockAdjustment:
    """Correct a product's stock with a reason (FR-024, BR-004): one `adjustment`
    movement, the StockAdjustment it points to, and an audit row.

    Without `stock_adjust`, `actor` needs a manager's approval of exactly this
    adjustment (`AdjustmentApprovalRequiredError`, or `AdjustmentApprovalInvalidError`
    for a refused token).

    A count changes the stock by counted − expected, applied to the balance as it
    stands now, so a sale between the count and the adjustment is not undone (D17).
    An adjustment never creates or worsens negative stock, whatever the negative-stock
    setting; one that raises negative stock is allowed.
    """
    product, counted, expected = data.product, data.counted_qty, data.expected_qty
    if data.reason not in AdjustmentReason.values:
        raise ValidationError(
            {"reason": ["Give a reason: damage, expiry, theft or count correction."]}
        )
    if (counted is None) == (data.delta is None):
        raise ValidationError({"counted_qty": ["Give either the counted qty or the change."]})
    if (counted is None) != (expected is None):
        raise ValidationError(
            {"expected_qty": ["Send expected_qty with counted_qty, and not with delta."]}
        )
    if counted is not None and expected is not None:
        if counted < 0:
            raise ValidationError({"counted_qty": ["Stock cannot be counted below zero."]})
        problem = qty_problem(product, counted)
        if problem:
            raise ValidationError({"counted_qty": [problem]})
        delta = counted - expected
        if delta == 0:
            raise ValidationError(
                {"counted_qty": ["The count matches the stock; nothing to adjust."]}
            )
    else:
        assert data.delta is not None
        delta = data.delta
        if delta == 0:
            raise ValidationError({"delta": ["The change cannot be zero."]})
        problem = qty_problem(product, abs(delta))
        if problem:
            raise ValidationError({"delta": [problem]})

    approved: Approval | None = None
    if not has_permission(actor, "stock_adjust"):
        if not approval:
            raise AdjustmentApprovalRequiredError(
                approvals.approval_needed_message([ApprovalAction.STOCK_ADJUST])
            )
        payload = approvals.adjustment_payload(
            product.pk, counted, expected, data.delta, data.reason, data.note
        )
        try:
            approved = approvals.verify(
                actor, approval, ApprovalAction.STOCK_ADJUST, payload, lock=True
            )
        except approvals.ApprovalRefusedError as exc:
            raise AdjustmentApprovalInvalidError(str(exc)) from exc

    branch = default_branch()
    lock_balances(branch, [product.pk])
    before = StockBalance.objects.get(product=product, branch=branch).qty
    after = before + delta
    if after < 0 and delta < 0:
        field = "delta" if data.delta is not None else "counted_qty"
        raise ValidationError(
            {field: [f"{product.name}: {before} on hand; an adjustment cannot go below zero."]}
        )
    adjustment = StockAdjustment.objects.create(
        product=product,
        branch=branch,
        reason=data.reason,
        note=data.note.strip(),
        counted_qty=counted,
        expected_qty=expected,
        qty_before=before,
        qty_after=after,
        user=actor,
        approver=approved.approver if approved else actor,
        approval=approved,
    )
    apply_movement(
        product=product,
        branch=branch,
        type=MovementType.ADJUSTMENT,
        delta=delta,
        user=actor,
        reference_type="StockAdjustment",
        reference_id=adjustment.pk,
        # The input qty was checked above; a whole count can still differ by a
        # fraction from an expected qty recorded under an earlier fractional unit.
        allows_fraction=True,
    )
    if approved is not None:
        approvals.consume(approved, used_for_type="stock_adjustment", used_for_id=adjustment.pk)
    audit.record(
        actor=actor,
        approver=approved.approver if approved else None,
        action="stock.adjust",
        object_type="StockAdjustment",
        object_id=adjustment.pk,
        before={"product": product.pk, "sku": product.sku, "qty": str(before)},
        after={
            "qty": str(after),
            "counted_qty": None if counted is None else str(counted),
            "expected_qty": None if expected is None else str(expected),
            "reason": data.reason,
            "note": adjustment.note,
        },
    )
    return adjustment


def reconcile() -> list[tuple[int, int, Decimal, Decimal]]:
    """Balances that differ from the sum of their movements, as
    (product_id, branch_id, balance, movement_sum). Empty means the ledger is sound."""
    sums = {
        (p, b): total
        for p, b, total in StockMovement.objects.values_list("product_id", "branch_id").annotate(
            total=Sum("qty_delta")
        )
    }
    balances = {(b.product_id, b.branch_id): b.qty for b in StockBalance.objects.all()}
    zero = Decimal(0)
    return [
        (p, b, balances.get((p, b), zero), sums.get((p, b), zero))
        for p, b in sorted(set(sums) | set(balances))
        if balances.get((p, b), zero) != sums.get((p, b), zero)
    ]


def stock_rows() -> QuerySet[Product]:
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


def low_stock() -> QuerySet[Product]:
    """Active products at or below their minimum stock (FR-026), largest deficit first."""
    return (
        stock_rows()  # type: ignore[misc]  # `qty` is annotated by stock_rows
        .filter(is_active=True, qty__lte=F("min_stock"))
        .order_by(F("qty") - F("min_stock"), "name", "id")
    )

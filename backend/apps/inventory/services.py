"""The only place stock changes. Every change writes a StockMovement (conventions)."""

from dataclasses import dataclass
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.catalog import services as catalog_services
from apps.catalog.models import Product
from apps.store import audit
from apps.store.models import Branch, Setting
from apps.store.services import default_branch

from .models import (
    GoodsReceipt,
    GoodsReceiptLine,
    MovementType,
    ReceiptStatus,
    StockBalance,
    StockMovement,
)

QTY_STEP = Decimal("0.001")


class InsufficientStockError(Exception):
    """A stock decrease would take the balance below zero while negative stock is off."""


class ReceiptStateError(Exception):
    """The receipt is not in a state that allows the action (already confirmed)."""


@dataclass(frozen=True)
class ReceiptLineInput:
    product: Product
    qty: Decimal
    unit_cost: Decimal


def qty_problem(product: Product, qty: Decimal, allows_fraction: bool | None = None) -> str | None:
    """Why `qty` is not a valid quantity of `product`, or None. Quantities have at most
    3 decimals, and are whole numbers unless the unit allows fractions (D12).
    `allows_fraction` replaces the unit's own flag, for a qty recorded under an earlier unit."""
    if allows_fraction is None:
        allows_fraction = product.unit.allows_fraction
    if qty != qty.quantize(QTY_STEP):
        return "At most 3 decimal places."
    if not allows_fraction and qty != qty.to_integral_value():
        return f"{product.name} is counted in whole {product.unit.code}; no fractions."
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
) -> StockMovement:
    """Lock the balance row, apply `delta` and write the movement. Must run in a transaction.

    `allows_fraction` overrides the product's current unit when `delta` undoes a qty
    recorded earlier: a void returns what the sale line recorded, even if the unit
    has since changed from kg to piece.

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
    return StockMovement.objects.create(
        product=product,
        branch=branch,
        type=type,
        qty_delta=delta,
        qty_before=before,
        qty_after=after,
        reference_type=reference_type,
        reference_id=str(reference_id),
        user=user,
    )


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


@transaction.atomic
def create_receipt(
    actor: User, supplier_name: str, reference: str, lines: list[ReceiptLineInput]
) -> GoodsReceipt:
    """Save a draft. It changes no stock until confirmed (BR-008)."""
    problems = [qty_problem(line.product, line.qty) for line in lines]
    if any(problems):
        # Same shape as the serializer's nested errors, so the form marks the exact line.
        raise ValidationError({"lines": [{"qty": [p]} if p else {} for p in problems]})
    receipt = GoodsReceipt.objects.create(
        branch=default_branch(), supplier_name=supplier_name, reference=reference, user=actor
    )
    GoodsReceiptLine.objects.bulk_create(
        [
            GoodsReceiptLine(
                receipt=receipt, product=line.product, qty=line.qty, unit_cost=line.unit_cost
            )
            for line in lines
        ]
    )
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
    """Raise each product's balance, write one `receipt` movement per line and set the
    product's cost to the line's unit cost (with price history)."""
    receipt = GoodsReceipt.objects.select_for_update().get(pk=receipt_id)
    if receipt.status != ReceiptStatus.DRAFT:
        raise ReceiptStateError("This receipt is already confirmed.")
    lines = list(receipt.lines.select_related("product__unit").order_by("product_id", "id"))
    for line in lines:
        check_qty(line.product, line.qty)
        apply_movement(
            product=line.product,
            branch=receipt.branch,
            type=MovementType.RECEIPT,
            delta=line.qty,
            user=actor,
            reference_type="GoodsReceipt",
            reference_id=receipt.pk,
        )
        catalog_services.set_last_cost(actor, line.product_id, line.unit_cost)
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

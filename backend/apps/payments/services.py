"""Payment validation and recording: cash, non-cash and split payments."""

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import connection
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.store.models import PaymentMethod

from .models import Payment

if TYPE_CHECKING:
    from apps.sales.models import Sale


@dataclass(frozen=True)
class PaymentInput:
    method: str
    tendered: Decimal  # cash handed over, or the amount a non-cash method covers
    reference: str = ""


@dataclass(frozen=True)
class PlannedPayment:
    method: PaymentMethod
    amount: Decimal
    tendered: Decimal
    change: Decimal
    reference: str
    manually_recorded: bool


def _tzs(amount: Decimal) -> str:
    return f"TZS {amount:,.0f}"


def _fail(index: int, field: str, message: str) -> ValidationError:
    return ValidationError({"payments": {index: {field: [message]}}})


def plan(total: Decimal, inputs: list[PaymentInput]) -> list[PlannedPayment]:
    """Check the payments cover `total` and work out the change. Saves nothing.

    Non-cash payments (mobile money, card, bank transfer) are typed in by the cashier,
    so each needs a reference and is saved as manually recorded (BR-009). They apply
    their full amount; if together they exceed the total the request is refused,
    because only cash gives change. Cash covers what is left, and its change is
    tendered minus that remainder. A method may appear once per sale.
    """
    if not inputs:
        raise ValidationError({"payments": ["Add at least one payment."]})
    methods = {m.type: m for m in PaymentMethod.objects.all()}
    seen: set[str] = set()
    for index, given in enumerate(inputs):
        method = methods.get(given.method)
        if method is None or not method.is_active:
            raise _fail(index, "method", f"{given.method} payments are switched off.")
        if given.method in seen:
            raise _fail(index, "method", "Each payment method can be used once per sale.")
        seen.add(given.method)
        if given.method == PaymentMethod.Type.CASH:
            if given.reference:
                raise _fail(index, "reference", "Cash payments take no reference.")
        else:
            if not given.reference.strip():
                raise _fail(index, "reference", "Enter the payment reference.")
            if given.tendered <= 0:
                raise _fail(index, "tendered", "Enter the amount paid.")

    non_cash = sum(
        (g.tendered for g in inputs if g.method != PaymentMethod.Type.CASH), Decimal("0.00")
    )
    if non_cash > total:
        raise ValidationError(
            {
                "payments": [
                    f"Non-cash payments of {_tzs(non_cash)} are more than the total "
                    f"{_tzs(total)}. Only cash gives change."
                ]
            }
        )
    remainder = total - non_cash
    planned: list[PlannedPayment] = []
    for index, given in enumerate(inputs):
        method = methods[given.method]
        if given.method != PaymentMethod.Type.CASH:
            planned.append(
                PlannedPayment(
                    method=method,
                    amount=given.tendered,
                    tendered=given.tendered,
                    change=Decimal("0.00"),
                    reference=given.reference.strip(),
                    manually_recorded=True,
                )
            )
            continue
        if remainder == 0:
            raise _fail(index, "tendered", "The other payments already cover the total.")
        if given.tendered < remainder:
            raise _fail(
                index,
                "tendered",
                f"Tendered {_tzs(given.tendered)} is less than the {_tzs(remainder)} still due.",
            )
        planned.append(
            PlannedPayment(
                method=method,
                amount=remainder,
                tendered=given.tendered,
                change=given.tendered - remainder,
                reference="",
                manually_recorded=False,
            )
        )
    if sum((p.amount for p in planned), Decimal("0.00")) != total:
        raise ValidationError(
            {
                "payments": [
                    f"Payments of {_tzs(non_cash)} do not cover the total {_tzs(total)}. "
                    "Add a cash payment for the rest."
                ]
            }
        )
    return planned


def record(sale: "Sale", planned: list[PlannedPayment], user: User) -> list[Payment]:
    """Save the planned payments against `sale`. Must run in the sale's transaction."""
    assert connection.in_atomic_block, "payments are recorded inside the sale transaction"
    return [
        Payment.objects.create(
            sale=sale,
            method=p.method,
            amount=p.amount,
            tendered=p.tendered,
            change_given=p.change,
            reference=p.reference,
            manually_recorded=p.manually_recorded,
            user=user,
        )
        for p in planned
    ]


def reverse(sale: "Sale", user: User) -> list[Payment]:
    """Write one reversal per payment of `sale` (FR-037). Must run in the void's transaction.

    A reversal pays back what the payment applied to the sale: for cash that is the
    amount kept, not what was tendered, since the change was already handed back.
    Non-cash reversals keep the reference and stay manually recorded: the store pays
    them back by hand (BR-009). Which register session the cash comes from is the
    void's, through `sale.void`.
    """
    assert connection.in_atomic_block, "payments are reversed inside the void transaction"
    originals = list(sale.payments.select_related("method").filter(is_reversal=False))
    return [
        Payment.objects.create(
            sale=sale,
            method=p.method,
            amount=p.amount,
            tendered=p.amount,
            change_given=Decimal("0.00"),
            reference=p.reference,
            manually_recorded=p.manually_recorded,
            is_reversal=True,
            user=user,
        )
        for p in originals
    ]

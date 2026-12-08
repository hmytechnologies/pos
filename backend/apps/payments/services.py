"""Payment validation and recording. M6 takes one cash payment; M8 adds non-cash and splits."""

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
    tendered: Decimal


@dataclass(frozen=True)
class PlannedPayment:
    method: PaymentMethod
    amount: Decimal
    tendered: Decimal
    change: Decimal


def _tzs(amount: Decimal) -> str:
    return f"TZS {amount:,.0f}"


def plan(total: Decimal, inputs: list[PaymentInput]) -> list[PlannedPayment]:
    """Check the payments cover `total` and work out the change. Saves nothing."""
    if len(inputs) != 1:
        raise ValidationError({"payments": ["Pay with exactly one cash payment."]})
    [given] = inputs
    if given.method != PaymentMethod.Type.CASH:
        raise ValidationError({"payments": {0: {"method": ["Only cash payments are supported."]}}})
    method = PaymentMethod.objects.filter(type=given.method, is_active=True).first()
    if method is None:
        raise ValidationError({"payments": {0: {"method": ["Cash payments are switched off."]}}})
    if given.tendered < total:
        raise ValidationError(
            {
                "payments": {
                    0: {
                        "tendered": [
                            f"Tendered {_tzs(given.tendered)} is less than the total {_tzs(total)}."
                        ]
                    }
                }
            }
        )
    return [
        PlannedPayment(
            method=method, amount=total, tendered=given.tendered, change=given.tendered - total
        )
    ]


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
            user=user,
        )
        for p in planned
    ]

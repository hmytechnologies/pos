"""Tax rate lookup and maintenance."""

import datetime as dt
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.core.dates import today_eat
from apps.store import audit
from apps.store.models import Store

from .models import TaxCategory, TaxRate


class NoTaxRateError(LookupError):
    """No rate is effective for the category, jurisdiction and date. Never treated as 0%."""


def rate_for(category: str, jurisdiction: str | None = None, on: dt.date | None = None) -> Decimal:
    """VAT percent effective on the EAT date `on` (default today).

    `jurisdiction` defaults to the store's setting (BR-011).
    """
    if isinstance(on, dt.datetime):
        raise TypeError("rate_for needs an EAT calendar date, not a datetime.")
    jurisdiction = jurisdiction or Store.load().jurisdiction
    on = on or today_eat()
    rate = (
        TaxRate.objects.filter(jurisdiction=jurisdiction, category=category, effective_from__lte=on)
        .exclude(effective_to__lt=on)
        .order_by("-effective_from")
        .first()
    )
    if rate is None:
        raise NoTaxRateError(f"No {category} tax rate for {jurisdiction} on {on.isoformat()}.")
    return rate.rate


def _snapshot(rate: TaxRate) -> dict[str, str | None]:
    return {
        "jurisdiction": rate.jurisdiction,
        "category": rate.category,
        "rate": str(rate.rate),
        "effective_from": rate.effective_from.isoformat(),
        "effective_to": rate.effective_to.isoformat() if rate.effective_to else None,
    }


ZERO_CATEGORIES = frozenset({TaxCategory.ZERO_RATED, TaxCategory.EXEMPT, TaxCategory.NON_VAT})


def _check_zero_category(category: str, rate: Decimal) -> None:
    if category in ZERO_CATEGORIES and rate != 0:
        raise ValidationError({"rate": [f"The {category} category always carries 0% VAT."]})


def _lock_rates() -> None:
    Store.objects.select_for_update().get_or_create(pk=1)  # serialise rate changes


def _locked_future_rate(rate_id: int) -> TaxRate:
    _lock_rates()
    row = TaxRate.objects.select_for_update().get(pk=rate_id)
    if row.effective_from <= today_eat():
        raise ValidationError(
            {"effective_from": ["This rate is already in effect and can no longer change."]}
        )
    return row


@transaction.atomic
def update_rate(actor: User, rate_id: int, rate: Decimal) -> TaxRate:
    """Correct the percentage of a rate that has not started yet."""
    row = _locked_future_rate(rate_id)
    _check_zero_category(row.category, rate)
    if row.rate == rate:
        return row
    before = _snapshot(row)
    row.rate = rate
    row.save(update_fields=["rate"])
    audit.record(
        actor=actor,
        action="tax_rate.update",
        object_type="TaxRate",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
    )
    return row


@transaction.atomic
def delete_rate(actor: User, rate_id: int) -> None:
    """Remove a rate that has not started; the rate before it runs on until the next one."""
    row = _locked_future_rate(rate_id)
    siblings = TaxRate.objects.select_for_update().filter(
        jurisdiction=row.jurisdiction, category=row.category
    )
    previous = (
        siblings.filter(effective_from__lt=row.effective_from).order_by("-effective_from").first()
    )
    following = (
        siblings.filter(effective_from__gt=row.effective_from).order_by("effective_from").first()
    )
    before = _snapshot(row)
    row.delete()
    if previous is not None:
        prev_before = _snapshot(previous)
        previous.effective_to = (
            following.effective_from - dt.timedelta(days=1) if following else None
        )
        previous.save(update_fields=["effective_to"])
        audit.record(
            actor=actor,
            action="tax_rate.reopen",
            object_type="TaxRate",
            object_id=previous.pk,
            before=prev_before,
            after=_snapshot(previous),
        )
    audit.record(
        actor=actor,
        action="tax_rate.delete",
        object_type="TaxRate",
        object_id=rate_id,
        before=before,
    )


@transaction.atomic
def add_rate(
    actor: User,
    *,
    jurisdiction: str,
    category: str,
    rate: Decimal,
    effective_from: dt.date,
) -> TaxRate:
    """Add an open-ended rate and close the previous open one the day before.

    A rate starts tomorrow at the earliest, so one EAT day never mixes two rates.
    Only rates that have not started can be corrected or removed, so earlier dates
    keep resolving as they did.
    """
    if effective_from <= today_eat():
        raise ValidationError({"effective_from": ["A new rate must start after today."]})
    _check_zero_category(category, rate)
    _lock_rates()
    existing = list(
        TaxRate.objects.filter(jurisdiction=jurisdiction, category=category).order_by(
            "effective_from"
        )
    )
    for row in existing:
        if row.effective_from >= effective_from or (
            row.effective_to is not None and row.effective_to >= effective_from
        ):
            raise ValidationError(
                {
                    "effective_from": [
                        "Overlaps an existing rate for this jurisdiction and category."
                    ]
                }
            )
    for row in existing:
        if row.effective_to is None:
            before = _snapshot(row)
            row.effective_to = effective_from - dt.timedelta(days=1)
            row.save(update_fields=["effective_to"])
            audit.record(
                actor=actor,
                action="tax_rate.close",
                object_type="TaxRate",
                object_id=row.pk,
                before=before,
                after=_snapshot(row),
            )
    created = TaxRate.objects.create(
        jurisdiction=jurisdiction, category=category, rate=rate, effective_from=effective_from
    )
    audit.record(
        actor=actor,
        action="tax_rate.create",
        object_type="TaxRate",
        object_id=created.pk,
        after=_snapshot(created),
    )
    return created

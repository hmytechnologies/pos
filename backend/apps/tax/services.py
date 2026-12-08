"""Tax rate lookup and maintenance."""

import datetime as dt
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.core.dates import today_eat
from apps.store import audit
from apps.store.models import Store

from .models import TaxRate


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

    Rates are never edited or deleted, so earlier dates keep resolving as they did.
    """
    if effective_from < today_eat():
        raise ValidationError({"effective_from": ["A new rate cannot start in the past."]})
    Store.objects.select_for_update().get_or_create(pk=1)  # serialise rate changes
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

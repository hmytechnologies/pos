"""Store profile, settings and payment-method changes, each committed with its audit row."""

from typing import Any

from django.db import models, transaction

from apps.accounts.models import User

from . import audit
from .models import PaymentMethod


def snapshot(obj: models.Model, fields: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in fields:
        value = getattr(obj, name)
        out[name] = value if isinstance(value, bool | int | None) else str(value)
    return out


@transaction.atomic
def update_row[M: models.Model](actor: User, obj: M, changes: dict[str, Any], *, action: str) -> M:
    """Apply `changes` to a locked row and audit before/after. No change, no audit row."""
    fields = list(changes)
    locked = type(obj)._default_manager.select_for_update().get(pk=obj.pk)
    before = snapshot(locked, fields)
    for name, value in changes.items():
        setattr(locked, name, value)
    after = snapshot(locked, fields)
    if before != after:
        locked.save(update_fields=fields)
        audit.record(
            actor=actor,
            action=action,
            object_type=type(obj).__name__,
            object_id=locked.pk,
            before=before,
            after=after,
        )
    return locked


def set_payment_method_active(actor: User, method: PaymentMethod, active: bool) -> PaymentMethod:
    updated = update_row(actor, method, {"is_active": active}, action="payment_method.update")
    assert isinstance(updated, PaymentMethod)
    return updated

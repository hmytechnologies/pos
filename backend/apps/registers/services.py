"""Register sessions. Closing, the X-report and the closed-session trigger come in M11."""

from decimal import Decimal

from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.store import audit

from .models import Register, RegisterSession, SessionStatus


class SessionConflictError(Exception):
    """The cashier already has an open session, or the till is in use."""


def current_session(user: User) -> RegisterSession | None:
    return (
        RegisterSession.objects.select_related("register", "cashier")
        .filter(cashier=user, status=SessionStatus.OPEN)
        .first()
    )


def lock_open_session(user: User) -> RegisterSession | None:
    """`user`'s open session, locked FOR UPDATE; None if there is none.

    D5: anything that writes against a session (checkout, void, close) locks this row
    before any other. If a close commits while we wait, Postgres re-checks the status
    filter on the new row version and we get None, so no sale lands in a closed session.
    """
    assert transaction.get_connection().in_atomic_block, "lock inside a transaction"
    return (
        RegisterSession.objects.select_for_update(of=("self",))
        .select_related("register__branch")
        .filter(cashier=user, status=SessionStatus.OPEN)
        .first()
    )


@transaction.atomic
def open_session(actor: User, register_id: int, opening_float: Decimal) -> RegisterSession:
    """Open `actor`'s session on the till with the counted opening float (FR-050)."""
    # Locking the till serialises opens on it, so the checks below give a clear message;
    # the partial unique indexes still decide if two requests race on different tills.
    register = Register.objects.select_for_update().filter(pk=register_id).first()
    if register is None or not register.is_active:
        raise ValidationError({"register": ["No active till with this id."]})
    if opening_float < 0:
        raise ValidationError({"opening_float": ["The opening float cannot be negative."]})
    mine = current_session(actor)
    if mine is not None:
        raise SessionConflictError(
            f"You already have an open session on {mine.register.name}. Close it first."
        )
    busy = (
        RegisterSession.objects.select_related("cashier")
        .filter(register=register, status=SessionStatus.OPEN)
        .first()
    )
    if busy is not None:
        raise SessionConflictError(f"{register.name} is already open for {busy.cashier.username}.")
    try:
        with transaction.atomic():
            session = RegisterSession.objects.create(
                register=register, cashier=actor, opening_float=opening_float
            )
    except IntegrityError as exc:  # another open raced past the checks above
        raise SessionConflictError(
            "You or this till already have an open session. Refresh and retry."
        ) from exc
    audit.record(
        actor=actor,
        action="register_session.open",
        object_type="RegisterSession",
        object_id=session.pk,
        after={"register": register.code, "opening_float": str(opening_float)},
    )
    return session

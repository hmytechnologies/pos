"""Register sessions: open, close with a cash count, and who sees which (FR-050..055)."""

from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import approvals
from apps.accounts.models import Approval, ApprovalAction, User
from apps.accounts.permissions import has_permission
from apps.store import audit
from apps.store.models import Setting, Store

from .models import ClosingSummary, Register, RegisterSession, SessionStatus
from .reports import SessionReport, session_report


class SessionConflictError(Exception):
    """The cashier already has an open session, the till is in use, or the session is
    already closed."""


class SessionNotFoundError(Exception):
    """No such session, or not one the user may see (404)."""


class NotYourSessionError(Exception):
    """Only the cashier who opened a session closes it (403)."""


class VarianceApprovalRequiredError(Exception):
    """The variance is above the threshold and the closer cannot accept it (403)."""


class VarianceApprovalInvalidError(Exception):
    """The variance approval token was refused (403)."""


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


def sees_all_sessions(user: User) -> bool:
    return has_permission(user, "view_reports")


def visible_sessions(user: User) -> "QuerySet[RegisterSession]":
    """Every session for users with `view_reports`; otherwise only the user's own (D16)."""
    sessions = RegisterSession.objects.select_related(
        "register__branch", "cashier", "variance_approver"
    )
    return sessions if sees_all_sessions(user) else sessions.filter(cashier=user)


def variance_approval_payload(
    actor: User, session_id: int, counted_cash: Decimal, note: str
) -> dict[str, Any]:
    """What a register_variance approval for `actor` covers: their open session, with
    its expected cash as of now, the count and the note."""
    session = (
        RegisterSession.objects.select_related("register")
        .filter(pk=session_id, cashier=actor, status=SessionStatus.OPEN)
        .first()
    )
    if session is None:
        raise ValidationError({"variance": {"session": ["Not your open register session."]}})
    expected = session_report(session).expected_cash
    return approvals.variance_payload(session.pk, expected, counted_cash, note)


def _tzs(amount: Decimal) -> str:
    return f"TZS {amount:,.0f}"


def needs_note(variance: Decimal, threshold: Decimal) -> bool:
    """A variance above the threshold, either way, needs a note and a manager (FR-054).
    One exactly at the threshold does not."""
    return abs(variance) > threshold


@transaction.atomic
def close_session(
    actor: User, session_id: int, counted_cash: Decimal, note: str = "", approval: str = ""
) -> RegisterSession:
    """Close `actor`'s open session with the cash they counted (FR-053..055).

    Works out expected cash, saves expected, counted and variance, and freezes the
    closing summary; the session is read-only afterwards. A variance above the store's
    threshold needs a note and, unless `actor` holds `approve`, a manager's
    register_variance approval of this session, count and note.
    """
    # D5: the session row first. A checkout or void waiting on it then finds the
    # session closed, so nothing lands in it after its figures are taken.
    session = visible_sessions(actor).select_for_update(of=("self",)).filter(pk=session_id).first()
    if session is None:
        raise SessionNotFoundError("No such register session.")
    if session.cashier_id != actor.pk:
        raise NotYourSessionError(
            f"Only {session.cashier.username}, who opened this session, can close it."
        )
    if session.status == SessionStatus.CLOSED:
        raise SessionConflictError("This register session is already closed.")
    if counted_cash < 0:
        raise ValidationError({"counted_cash": ["Counted cash cannot be negative."]})
    note = note.strip()

    report = session_report(session)
    variance = counted_cash - report.expected_cash
    threshold = Setting.load().variance_threshold
    approved: Approval | None = None
    approver: User | None = None
    if needs_note(variance, threshold):
        if not note:
            raise ValidationError(
                {
                    "note": [
                        f"The variance of {_tzs(variance)} is more than the {_tzs(threshold)} "
                        "allowed. Explain it in a note."
                    ]
                }
            )
        if has_permission(actor, "approve"):
            approver = actor
        else:
            message = approvals.approval_needed_message([ApprovalAction.REGISTER_VARIANCE])
            if not approval:
                raise VarianceApprovalRequiredError(message)
            try:
                approved = approvals.verify(
                    actor,
                    approval,
                    ApprovalAction.REGISTER_VARIANCE,
                    approvals.variance_payload(
                        session.pk, report.expected_cash, counted_cash, note
                    ),
                    lock=True,
                )
            except approvals.ApprovalRefusedError as exc:
                raise VarianceApprovalInvalidError(str(exc)) from exc
            approver = approved.approver

    session.status = SessionStatus.CLOSED
    session.closed_at = timezone.now()
    session.expected_cash = report.expected_cash
    session.counted_cash = counted_cash
    session.variance = variance
    session.close_note = note
    session.variance_approver = approver
    session.approval = approved
    session.save(
        update_fields=[
            "status",
            "closed_at",
            "expected_cash",
            "counted_cash",
            "variance",
            "close_note",
            "variance_approver",
            "approval",
        ]
    )
    if approved is not None:
        approvals.consume(approved, used_for_type="register_session", used_for_id=session.pk)
    ClosingSummary.objects.create(
        session=session, data=closing_document(session, report, threshold)
    )
    audit.record(
        actor=actor,
        approver=approved.approver if approved else None,
        action="register_session.close",
        object_type="RegisterSession",
        object_id=session.pk,
        before={"status": SessionStatus.OPEN},
        after={
            "status": SessionStatus.CLOSED,
            "expected_cash": str(report.expected_cash),
            "counted_cash": str(counted_cash),
            "variance": str(variance),
            "note": note,
        },
    )
    return session


def closing_document(
    session: RegisterSession, report: SessionReport, threshold: Decimal
) -> dict[str, Any]:
    """The closing summary as it prints: who, where and when, the session report, and
    the count. Names are copied in so a later rename does not change a past summary."""
    assert session.closed_at is not None and session.counted_cash is not None
    assert session.variance is not None
    store = Store.load()
    return {
        "store_name": store.trading_name or store.legal_name,
        "branch_code": session.register.branch.code,
        "register_code": session.register.code,
        "register_name": session.register.name,
        "cashier": session.cashier.username,
        "opened_at": session.opened_at.isoformat(),
        "closed_at": session.closed_at.isoformat(),
        **report.as_json(),
        "counted_cash": str(session.counted_cash),
        "variance": str(session.variance),
        "variance_threshold": str(threshold),
        "close_note": session.close_note,
        "variance_approver": session.variance_approver.username
        if session.variance_approver
        else "",
    }

"""Manager PINs and single-use approvals (D4, FR-004).

A manager types their PIN on the cashier's screen. `grant` checks it and issues a
token bound to the action, the cashier and a hash of exactly what is approved. The
action checks the token with `verify` and uses it up with `consume`, in the same
transaction as the change it approves.
"""

import hashlib
import json
import math
import re
import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.store import audit
from apps.store.models import AuditLog

from .models import Approval, ApprovalAction, User
from .permissions import has_permission

APPROVAL_TTL = timedelta(minutes=15)
PIN_MAX_FAILURES = 5
PIN_FAILURE_WINDOW = timedelta(minutes=5)
PIN_LOCK = timedelta(minutes=15)
PIN_PATTERN = r"^[0-9]{4,6}$"
_CENT = Decimal("0.01")
_QTY = Decimal("0.001")

# Audit actions on the approver's user row. A lock, a new PIN or a reset starts the
# wrong-PIN count again.
PIN_FAILED = "approval.pin_failed"
PIN_LOCKED = "approval.pin_locked"
PIN_SET = "user.pin_set"
PIN_RESET = "user.pin_reset"


class ApprovalRefusedError(Exception):
    """The PIN or the approval token was refused (403)."""


class PinLockedError(Exception):
    """Too many wrong PINs: the approver's PIN is locked until `until` (429)."""

    def __init__(self, message: str, until: datetime) -> None:
        super().__init__(message)
        self.until = until


def label(action: str) -> str:
    return str(ApprovalAction(action).label).lower()


def approval_needed_message(actions: Iterable[str]) -> str:
    """ "Manager approval needed: discount above limit", naming each action once."""
    return "Manager approval needed: " + ", ".join(label(a) for a in dict.fromkeys(actions))


# What a token approves, in canonical form: the till sends the same values when it
# asks for the approval and when it uses it. A line approval covers that product at
# that qty at that price tier; a sale-discount approval covers that sale total.
# Changing any of them after the approval makes the token fail, so one approval cannot
# cover a bigger cart, or a cheaper one where the same amount off is a larger share.


@dataclass(frozen=True)
class Target:
    """What an approval applies to: a cart line (product, qty and the sale's price tier)
    or the whole sale (its total before the sale discount)."""

    product: int | None = None
    qty: Decimal | None = None
    sale_total: Decimal | None = None
    price_tier: str | None = None  # set for cart lines

    def canonical(self) -> dict[str, Any]:
        out = {
            "product": self.product,
            "qty": None if self.qty is None else str(self.qty.quantize(_QTY)),
            "sale_total": None if self.sale_total is None else str(self.sale_total.quantize(_CENT)),
        }
        if self.price_tier is not None:
            out["price_tier"] = self.price_tier
        return out


def discount_payload(target: Target, kind: str, value: Decimal, reason: str) -> dict[str, Any]:
    return {
        **target.canonical(),
        "kind": kind,
        "value": str(value.quantize(_CENT)),
        "reason": reason.strip(),
    }


def price_override_payload(target: Target, unit_price: Decimal, reason: str) -> dict[str, Any]:
    return {
        **target.canonical(),
        "unit_price": str(unit_price.quantize(_CENT)),
        "reason": reason.strip(),
    }


def void_payload(sale: int, reason: str) -> dict[str, Any]:
    """A void approval covers that one sale, for that reason."""
    return {"sale": sale, "reason": reason.strip()}


def variance_payload(
    session: int, expected_cash: Decimal, counted_cash: Decimal, note: str
) -> dict[str, Any]:
    """A variance approval covers closing that session with that count and that note,
    while expected cash is what the manager saw: any sale or void in between voids it."""
    return {
        "session": session,
        "expected_cash": str(expected_cash.quantize(_CENT)),
        "counted_cash": str(counted_cash.quantize(_CENT)),
        "note": note.strip(),
    }


def adjustment_payload(
    product: int,
    counted_qty: Decimal | None,
    expected_qty: Decimal | None,
    delta: Decimal | None,
    reason: str,
    note: str,
) -> dict[str, Any]:
    """A stock adjustment approval covers that product, counted at that qty while the
    stock showed `expected_qty`, or changed by that delta, for that reason and note.
    It does not cover the live balance, so sales in the meantime leave it valid."""

    def qty(value: Decimal | None) -> str | None:
        return None if value is None else str(value.quantize(_QTY))

    return {
        "product": product,
        "counted_qty": qty(counted_qty),
        "expected_qty": qty(expected_qty),
        "delta": qty(delta),
        "reason": reason,
        "note": note.strip(),
    }


def payload_hash(action: str, payload: dict[str, Any]) -> str:
    raw = json.dumps({"action": action, "payload": payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def permission_for(action: str) -> str:
    """The permission that lets a user do `action` without approval. A register variance
    has no permission of its own: whoever may approve may accept one (D16)."""
    return "approve" if action == ApprovalAction.REGISTER_VARIANCE else action


def can_approve(user: User, action: str) -> bool:
    """Approvers need `approve` and the permission the action itself needs."""
    return (
        user.is_active
        and has_permission(user, "approve")
        and has_permission(user, permission_for(action))
    )


def approvers() -> list[tuple[User, list[str]]]:
    """Active users with a PIN who can approve something, with the actions they can approve."""
    users = User.objects.filter(is_active=True).exclude(pin_hash="").order_by("username")
    found = [(u, [a for a in ApprovalAction.values if can_approve(u, a)]) for u in users]
    return [(u, actions) for u, actions in found if actions]


def check_pin_format(pin: str) -> None:
    if not re.match(PIN_PATTERN, pin):
        raise ValidationError({"pin": ["A PIN is 4 to 6 digits."]})


@transaction.atomic
def set_own_pin(user: User, *, password: str, pin: str) -> None:
    """Set the signed-in user's own PIN. Their password confirms it is them; a new PIN
    also lifts a lockout."""
    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.check_password(password):
        raise ValidationError({"password": ["Wrong password."]})
    check_pin_format(pin)
    had_pin = bool(user.pin_hash)
    user.pin_hash = make_password(pin)
    user.pin_locked_until = None
    user.save(update_fields=["pin_hash", "pin_locked_until"])
    audit.record(
        actor=user,
        action=PIN_SET,
        object_type="user",
        object_id=user.pk,
        before={"pin": "[set]" if had_pin else "[none]"},
        after={"pin": "[changed]"},
    )


@dataclass(frozen=True)
class IssuedApproval:
    approval: Approval
    token: str  # shown once; only its hash is stored


def grant(
    requester: User, *, approver_id: int, pin: str, action: str, payload: dict[str, Any]
) -> IssuedApproval:
    """Check the approver's PIN and issue a single-use token for `requester` (D4).

    A wrong PIN is recorded even though the request fails. The fifth wrong PIN within
    PIN_FAILURE_WINDOW locks that approver's PIN for PIN_LOCK.
    """
    outcome = _grant(requester, approver_id, pin, action, payload)
    if isinstance(outcome, Exception):
        raise outcome  # after the commit, so the wrong-PIN record stays
    return outcome


@transaction.atomic
def _grant(
    requester: User, approver_id: int, pin: str, action: str, payload: dict[str, Any]
) -> IssuedApproval | ApprovalRefusedError | PinLockedError:
    # The approver's row lock makes concurrent attempts count their failures in turn.
    # Both users are locked in pk order, as user admin does, so the two cannot deadlock.
    locked = User.objects.select_for_update().filter(pk__in={requester.pk, approver_id})
    approver = next((u for u in locked.order_by("pk") if u.pk == approver_id), None)
    if approver is not None and not approver.is_active:
        approver = None
    if approver is None:
        return ApprovalRefusedError("No such approver.")
    if approver.pk == requester.pk:
        return ApprovalRefusedError("You cannot approve your own request.")
    if not can_approve(approver, action):
        return ApprovalRefusedError(f"{approver.username} cannot approve a {label(action)}.")
    if not approver.pin_hash:
        return ApprovalRefusedError(f"{approver.username} has not set a PIN.")
    now = timezone.now()
    if approver.pin_locked_until is not None and approver.pin_locked_until > now:
        return _locked(approver, now)
    if not check_password(pin, approver.pin_hash):
        return _wrong_pin(requester, approver, now)

    token = secrets.token_urlsafe(32)
    approval = Approval.objects.create(
        token_hash=_token_hash(token),
        action=action,
        requester=requester,
        approver=approver,
        payload=payload,
        payload_hash=payload_hash(action, payload),
        expires_at=now + APPROVAL_TTL,
    )
    audit.record(
        actor=requester,
        approver=approver,
        action="approval.grant",
        object_type="approval",
        object_id=approval.pk,
        after={"action": action, "payload": payload},
    )
    return IssuedApproval(approval=approval, token=token)


def _locked(approver: User, now: datetime) -> PinLockedError:
    assert approver.pin_locked_until is not None
    minutes = math.ceil((approver.pin_locked_until - now).total_seconds() / 60)
    return PinLockedError(
        f"{approver.username}'s PIN is locked after too many wrong tries. Try again in "
        f"{minutes} minute{'s' if minutes != 1 else ''}, or ask the owner to reset it.",
        approver.pin_locked_until,
    )


def _wrong_pin(
    requester: User, approver: User, now: datetime
) -> ApprovalRefusedError | PinLockedError:
    audit.record(actor=requester, action=PIN_FAILED, object_type="user", object_id=approver.pk)
    on_approver = AuditLog.objects.filter(object_type="user", object_id=str(approver.pk))
    fence = (
        on_approver.filter(action__in=[PIN_LOCKED, PIN_SET, PIN_RESET])
        .order_by("-id")
        .values_list("id", flat=True)
        .first()
    )
    failures = on_approver.filter(
        action=PIN_FAILED, created_at__gte=now - PIN_FAILURE_WINDOW, id__gt=fence or 0
    ).count()
    if failures < PIN_MAX_FAILURES:
        left = PIN_MAX_FAILURES - failures
        return ApprovalRefusedError(
            f"Wrong PIN. {left} more wrong {'try locks' if left == 1 else 'tries lock'} "
            f"{approver.username}'s PIN for {PIN_LOCK.seconds // 60} minutes."
        )
    approver.pin_locked_until = now + PIN_LOCK
    approver.save(update_fields=["pin_locked_until"])
    audit.record(
        actor=requester,
        action=PIN_LOCKED,
        object_type="user",
        object_id=approver.pk,
        after={"locked_until": approver.pin_locked_until.isoformat()},
    )
    return _locked(approver, now)


def verify(
    requester: User, token: str, action: str, payload: dict[str, Any], *, lock: bool = False
) -> Approval:
    """The unused, unexpired approval `token` grants `requester` for exactly this
    `action` and `payload`; raises `ApprovalRefusedError` otherwise. With `lock`, the
    approval row stays locked until the transaction ends, ready for `consume`."""
    rows = Approval.objects.select_related("approver")
    if lock:
        rows = rows.select_for_update(of=("self",))
    approval = rows.filter(token_hash=_token_hash(token)).first()
    if approval is None or approval.requester_id != requester.pk:
        raise ApprovalRefusedError("This approval is not valid. Ask a manager to approve again.")
    if approval.used_at is not None:
        raise ApprovalRefusedError(
            "This approval was already used. Ask a manager to approve again."
        )
    if approval.action != action:
        raise ApprovalRefusedError(
            f"This approval is for a {label(approval.action)}, not a {label(action)}."
        )
    if approval.payload_hash != payload_hash(action, payload):
        raise ApprovalRefusedError(f"This approval is for a different {label(action)}.")
    if approval.expires_at <= timezone.now():
        raise ApprovalRefusedError("This approval has expired. Ask a manager to approve again.")
    if not can_approve(approval.approver, action):
        raise ApprovalRefusedError(f"{approval.approver.username} can no longer approve this.")
    return approval


def consume(approval: Approval, *, used_for_type: str, used_for_id: int | str) -> None:
    """Use up an approval returned by `verify(..., lock=True)` in the same transaction."""
    assert transaction.get_connection().in_atomic_block, "consume inside the action's transaction"
    approval.used_at = timezone.now()
    approval.used_for_type = used_for_type
    approval.used_for_id = str(used_for_id)
    approval.save(update_fields=["used_at", "used_for_type", "used_for_id"])

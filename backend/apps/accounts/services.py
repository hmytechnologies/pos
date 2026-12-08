"""User administration. Every change and its audit row commit together."""

from typing import Any

from django.contrib.auth import password_validation
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.store import audit

from .approvals import PIN_RESET
from .models import User
from .permissions import ROLE_DEFAULTS, Role, effective_permissions, has_permission


def snapshot(user: User) -> dict[str, Any]:
    """Audit-safe view of a user: never includes hashes."""
    return {
        "username": user.username,
        "phone": user.phone,
        "role": user.role,
        "is_active": user.is_active,
        "permission_grants": sorted(user.permission_grants),
        "permission_revokes": sorted(user.permission_revokes),
        "discount_limit_pct": str(user.discount_limit_pct),
    }


def check_password_strength(password: str, user: User | None = None) -> None:
    try:
        password_validation.validate_password(password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"password": list(exc.messages)}) from exc


def _lock_active_users() -> list[User]:
    """Lock every active user in pk order (a tiny table) so admin changes serialise."""
    return list(User.objects.select_for_update().filter(is_active=True).order_by("pk"))


def _is_owner(user: User) -> bool:
    return user.is_active and user.role == Role.OWNER


def _ensure_admin_remains(locked: list[User], before: User, after: User) -> None:
    """Keep one active owner, and one active owner who can manage users. An owner who
    hands manage_users to a manager and drops it themselves would otherwise be locked out:
    only owners may change owner accounts."""
    others = [u for u in locked if u.pk != after.pk]
    if _is_owner(before) and not _is_owner(after) and not any(_is_owner(u) for u in others):
        raise ValidationError({"detail": "The last active owner cannot be deactivated or demoted."})

    def owner_admin(u: User) -> bool:
        return _is_owner(u) and has_permission(u, "manage_users")

    if owner_admin(before) and not owner_admin(after) and not any(owner_admin(u) for u in others):
        raise ValidationError(
            {"detail": "At least one active owner must keep the manage users permission."}
        )


# Only owners hand these out, even to non-owners.
OWNER_ONLY = frozenset({"manage_users", "manage_settings"})


def _granted(user: User) -> frozenset[str]:
    """What the user would hold if active: role defaults + grants - revokes."""
    base = ROLE_DEFAULTS.get(user.role, frozenset())
    return frozenset((base | set(user.permission_grants)) - set(user.permission_revokes))


def _locked_actor(locked: list[User], actor: User | None) -> User | None:
    """Re-read the actor under the user-table lock: a deactivation or demotion that
    committed after this request authenticated must still stop it."""
    if actor is None:
        return None
    current = next((u for u in locked if u.pk == actor.pk), None)
    if current is None or not has_permission(current, "manage_users"):
        raise PermissionDenied("You no longer have permission to manage users.")
    return current


def _require_owner_for_privileged(
    actor: User | None, target: User | None, fields: dict[str, Any]
) -> None:
    """Only owners may touch owner accounts, make owners or hand out manage_users."""
    if actor is None or actor.role == Role.OWNER:
        return
    if target is not None and target.role == Role.OWNER:
        raise PermissionDenied("Only an owner can change an owner account.")
    if fields.get("role") == Role.OWNER:
        raise PermissionDenied("Only an owner can assign the owner role.")
    if "manage_users" in fields.get("permission_grants", []):
        raise PermissionDenied("Only an owner can grant manage_users.")
    privileged = {"role", "permission_grants", "permission_revokes"} & set(fields)
    if target is not None and target.pk == actor.pk and privileged:
        raise PermissionDenied("Only an owner can change your own role or permissions.")


def _require_no_escalation(actor: User | None, before: frozenset[str], after: User) -> None:
    """A non-owner may not give anyone a permission they lack, nor an owner-only one."""
    if actor is None or actor.role == Role.OWNER:
        return
    gained = _granted(after) - before
    allowed = effective_permissions(actor) - OWNER_ONLY
    if gained - allowed:
        codes = ", ".join(sorted(gained - allowed))
        raise PermissionDenied(f"Only an owner can give these permissions: {codes}.")


def _integrity_error(exc: IntegrityError) -> ValidationError:
    field = "phone" if "phone" in str(exc) else "username"
    return ValidationError({field: ["A user with this value already exists."]})


def _save(user: User, **kwargs: Any) -> None:
    try:
        with transaction.atomic():
            user.save(**kwargs)
    except IntegrityError as exc:
        raise _integrity_error(exc) from exc


def end_sessions(user: User, keep: str | None = None) -> None:
    """Delete every live session of `user` so reactivation cannot revive an old one.

    `keep` is the caller's own session key; the view flushes that one itself.
    """
    sessions = Session.objects.filter(expire_date__gt=timezone.now()).exclude(session_key=keep)
    for session in sessions.iterator():
        if session.get_decoded().get("_auth_user_id") == str(user.pk):
            session.delete()


@transaction.atomic
def create_user(actor: User | None, *, password: str, **fields: Any) -> User:
    actor = _locked_actor(_lock_active_users(), actor)
    _require_owner_for_privileged(actor, None, fields)
    user = User(**fields)
    _require_no_escalation(actor, frozenset(), user)
    check_password_strength(password, user)
    user.set_password(password)
    _save(user)
    audit.record(
        actor=actor,
        action="user.create",
        object_type="user",
        object_id=user.pk,
        after=snapshot(user),
    )
    return user


@transaction.atomic
def update_user(actor: User, user: User, **fields: Any) -> User:
    locked = _lock_active_users()
    current_actor = _locked_actor(locked, actor)
    user = User.objects.select_for_update().get(pk=user.pk)
    _require_owner_for_privileged(current_actor, user, fields)
    before_obj = User.objects.get(pk=user.pk)
    before = snapshot(user)
    for name, value in fields.items():
        setattr(user, name, value)
    _require_no_escalation(current_actor, _granted(before_obj), user)
    _ensure_admin_remains(locked, before_obj, user)
    _save(user)
    after = snapshot(user)
    if after != before:
        action = "user.role_change" if before["role"] != after["role"] else "user.update"
        audit.record(
            actor=actor,
            action=action,
            object_type="user",
            object_id=user.pk,
            before=before,
            after=after,
        )
    return user


@transaction.atomic
def set_active(actor: User, user: User, active: bool, keep_session_key: str | None = None) -> User:
    locked = _lock_active_users()
    current_actor = _locked_actor(locked, actor)
    user = User.objects.select_for_update().get(pk=user.pk)
    _require_owner_for_privileged(current_actor, user, {})
    if user.is_active == active:
        return user
    if active:
        # Reactivating hands back every permission the account holds.
        _require_no_escalation(current_actor, frozenset(), user)
    before_obj = User.objects.get(pk=user.pk)
    before = snapshot(user)
    user.is_active = active
    if not active:
        _ensure_admin_remains(locked, before_obj, user)
    user.save(update_fields=["is_active"])
    if not active:
        end_sessions(user, keep_session_key)
    audit.record(
        actor=actor,
        action="user.activate" if active else "user.deactivate",
        object_type="user",
        object_id=user.pk,
        before=before,
        after=snapshot(user),
    )
    return user


@transaction.atomic
def reset_password(actor: User, user: User, password: str) -> User:
    current_actor = _locked_actor(_lock_active_users(), actor)
    user = User.objects.select_for_update().get(pk=user.pk)
    _require_owner_for_privileged(current_actor, user, {})
    check_password_strength(password, user)
    user.set_password(password)  # changes the session hash: existing sessions end
    user.save(update_fields=["password"])
    audit.record(
        actor=actor,
        action="user.password_reset",
        object_type="user",
        object_id=user.pk,
        before={"password": "[hidden]"},
        after={"password": "[changed]"},
    )
    return user


@transaction.atomic
def reset_pin(actor: User, user: User) -> User:
    """Owner only: clear a user's PIN and lift a lockout. The user then sets a new PIN
    themselves, so the owner never knows it."""
    current_actor = _locked_actor(_lock_active_users(), actor)
    if current_actor is None or current_actor.role != Role.OWNER:
        raise PermissionDenied("Only an owner can reset a PIN.")
    user = User.objects.select_for_update().get(pk=user.pk)
    locked = user.pin_locked_until is not None and user.pin_locked_until > timezone.now()
    before = {"pin": "[set]" if user.pin_hash else "[none]", "locked": locked}
    user.pin_hash = ""
    user.pin_locked_until = None
    user.save(update_fields=["pin_hash", "pin_locked_until"])
    audit.record(
        actor=actor,
        action=PIN_RESET,
        object_type="user",
        object_id=user.pk,
        before=before,
        after={"pin": "[none]", "locked": False},
    )
    return user

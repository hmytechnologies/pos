from typing import TYPE_CHECKING, Any

from .models import AuditLog

if TYPE_CHECKING:
    from apps.accounts.models import User


def record(
    *,
    actor: "User | None",
    action: str,
    object_type: str,
    object_id: int | str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    approver: "User | None" = None,
) -> AuditLog:
    """Write an audit row. Call inside the transaction of the change it describes."""
    return AuditLog.objects.create(
        actor=actor,
        approver=approver,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        before=before,
        after=after,
    )

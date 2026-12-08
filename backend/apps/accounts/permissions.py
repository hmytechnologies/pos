"""Permission codes, role defaults and the single resolver used by every API check."""

from typing import TYPE_CHECKING

from django.db import models

if TYPE_CHECKING:
    from .models import User


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    MANAGER = "manager", "Manager"
    CASHIER = "cashier", "Cashier"
    STOCK_KEEPER = "stock_keeper", "Stock keeper"


PERMISSION_CODES: tuple[str, ...] = (
    "price_override",
    "discount_above_limit",
    "void_sale",
    "stock_adjust",
    "register_reopen",  # reserved for R2
    "view_cost_profit",
    "manage_users",
    "manage_settings",
    "manage_products",
    "receive_stock",
    "view_reports",
    "approve",
    "resume_held",
)

_MANAGER = frozenset(PERMISSION_CODES) - {"manage_users", "manage_settings"}

# Assumption until the store confirms: cashiers can only resume held sales.
ROLE_DEFAULTS: dict[str, frozenset[str]] = {
    Role.OWNER: frozenset(PERMISSION_CODES),
    Role.MANAGER: _MANAGER,
    Role.CASHIER: frozenset({"resume_held"}),
    Role.STOCK_KEEPER: frozenset({"manage_products", "receive_stock"}),
}


def effective_permissions(user: "User") -> frozenset[str]:
    """Role defaults, plus per-user grants, minus per-user revokes."""
    if not user.is_active:
        return frozenset()
    base = ROLE_DEFAULTS.get(user.role, frozenset())
    return (base | set(user.permission_grants)) - set(user.permission_revokes)


def has_permission(user: "User", code: str) -> bool:
    return code in effective_permissions(user)

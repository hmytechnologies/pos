from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower

from .permissions import Role


class User(AbstractUser):
    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]
    email = None  # type: ignore[assignment]

    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CASHIER)
    permission_grants = models.JSONField(default=list, blank=True)
    permission_revokes = models.JSONField(default=list, blank=True)
    discount_limit_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    pin_hash = models.CharField(max_length=128, blank=True, default="")
    pin_locked_until = models.DateTimeField(null=True, blank=True)

    REQUIRED_FIELDS = []

    class Meta:
        constraints = [models.UniqueConstraint(Lower("username"), name="user_username_ci_unique")]


class ApprovalAction(models.TextChoices):
    """What a manager can approve at the till. `approvals.permission_for` names the
    permission that lets a user do it without approval, and that an approver must hold:
    the action's own code, except a register variance, which needs `approve` (D16)."""

    DISCOUNT_ABOVE_LIMIT = "discount_above_limit", "Discount above limit"
    PRICE_OVERRIDE = "price_override", "Price override"
    VOID_SALE = "void_sale", "Void sale"
    REGISTER_VARIANCE = "register_variance", "Register variance"
    STOCK_ADJUST = "stock_adjust", "Stock adjustment"


class Approval(models.Model):
    """A manager's single-use approval of one action for one requester (D4, FR-004).

    The token itself is never stored, only its SHA-256. The action that uses the
    approval sets `used_at` in its own transaction.
    """

    token_hash = models.CharField(max_length=64, unique=True)
    action = models.CharField(max_length=32, choices=ApprovalAction.choices)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    payload = models.JSONField(help_text="What was approved, as the till sent it.")
    payload_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    used_for_type = models.CharField(max_length=64, blank=True, default="")
    used_for_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"{self.action} for {self.requester_id} by {self.approver_id}"

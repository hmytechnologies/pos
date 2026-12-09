from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q

MONEY: dict[str, Any] = {"max_digits": 14, "decimal_places": 2}


class Register(models.Model):
    """A till."""

    branch = models.ForeignKey("store.Branch", on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class SessionStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class RegisterSession(models.Model):
    """One cashier's shift on one till, from opening float to close (FR-050..055).

    The database allows one open session per cashier and one per till. A trigger keeps
    the till, cashier, float and open time fixed, lets an open session change only to
    closed, and rejects every UPDATE and DELETE of a closed one (D7, FR-055).

    The close fields are set together when the session closes; `variance` is counted
    minus expected cash. `variance_approver` accepted a variance above the threshold:
    the manager whose PIN approved it, or the closer when they hold `approve` (D16).
    """

    register = models.ForeignKey(Register, on_delete=models.PROTECT, related_name="sessions")
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    opening_float = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=SessionStatus.choices, default=SessionStatus.OPEN
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    expected_cash = models.DecimalField(**MONEY, null=True, blank=True)
    counted_cash = models.DecimalField(**MONEY, null=True, blank=True)
    variance = models.DecimalField(**MONEY, null=True, blank=True)
    close_note = models.CharField(max_length=500, blank=True, default="")
    variance_approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approval = models.OneToOneField(
        "accounts.Approval", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["cashier"],
                condition=Q(status="open"),
                name="registersession_one_open_per_cashier",
            ),
            models.UniqueConstraint(
                fields=["register"],
                condition=Q(status="open"),
                name="registersession_one_open_per_register",
            ),
            models.CheckConstraint(
                condition=Q(opening_float__gte=0), name="registersession_float_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(status="open", closed_at__isnull=True)
                | Q(status="closed", closed_at__isnull=False),
                name="registersession_closed_at_matches_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    status="open",
                    expected_cash__isnull=True,
                    counted_cash__isnull=True,
                    variance__isnull=True,
                    close_note="",
                    variance_approver__isnull=True,
                    approval__isnull=True,
                )
                | Q(
                    status="closed",
                    expected_cash__isnull=False,
                    counted_cash__isnull=False,
                    variance__isnull=False,
                    counted_cash__gte=0,
                    variance=F("counted_cash") - F("expected_cash"),
                ),
                name="registersession_close_figures_match_status",
            ),
        ]

    def __str__(self) -> str:
        return f"Session {self.pk} on {self.register_id} ({self.status})"


class ClosingSummary(models.Model):
    """What a session took, frozen at close: cash, payment methods and tax categories
    (fiscal-ready 8). Printed at close and reprinted from session history. Immutable:
    a trigger rejects UPDATE and DELETE (D7)."""

    session = models.OneToOneField(
        RegisterSession, on_delete=models.PROTECT, primary_key=True, related_name="summary"
    )
    data = models.JSONField(help_text="The SessionReport at close; amounts as decimal strings.")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Closing summary of session {self.session_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise RuntimeError("Closing summaries are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Closing summaries are immutable.")

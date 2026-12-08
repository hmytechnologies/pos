from django.conf import settings
from django.db import models
from django.db.models import Q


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
    """One cashier's shift on one till, from opening float to close (M11).

    The database allows one open session per cashier and one per till.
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
        ]

    def __str__(self) -> str:
        return f"Session {self.pk} on {self.register_id} ({self.status})"

from django.db import models
from django.db.models import Q


class FiscalStatus(models.TextChoices):
    NOT_CONFIGURED = "not_configured", "Not configured"
    PENDING = "pending", "Pending"
    SUBMITTED = "submitted", "Submitted"
    FAILED = "failed", "Failed"


class SubmissionKind(models.TextChoices):
    SALE = "sale", "Sale"
    VOID = "void", "Void"


class FiscalSubmission(models.Model):
    """Outbox row (D9): written in the same transaction as the sale or void it reports.

    R1 ships only `NotConfiguredAdapter`, so rows stay `not_configured`. An R2 adapter
    writes `pending` rows that a sender picks up later; checkout never calls it.
    """

    kind = models.CharField(max_length=10, choices=SubmissionKind.choices)
    sale = models.ForeignKey(
        "sales.Sale", on_delete=models.PROTECT, related_name="fiscal_submissions"
    )
    adapter = models.CharField(max_length=30)
    status = models.CharField(max_length=20, choices=FiscalStatus.choices)
    payload = models.JSONField()
    response = models.JSONField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        indexes = [
            models.Index(fields=["id"], name="fiscalsub_pending", condition=Q(status="pending"))
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.sale_id} via {self.adapter} ({self.status})"

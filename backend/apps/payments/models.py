from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Payment(models.Model):
    """Immutable (D7): a Postgres trigger rejects UPDATE and DELETE.

    `amount` is what the payment applies to the sale; `tendered` is what the customer
    handed over, and `change_given` the difference.
    """

    sale = models.ForeignKey("sales.Sale", on_delete=models.PROTECT, related_name="payments")
    method = models.ForeignKey("store.PaymentMethod", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    tendered = models.DecimalField(max_digits=14, decimal_places=2)
    change_given = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reference = models.CharField(max_length=100, blank=True, default="")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    manually_recorded = models.BooleanField(default=False)
    is_reversal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(change_given__gte=0) & Q(tendered=F("amount") + F("change_given")),
                name="payment_tendered_is_amount_plus_change",
            )
        ]

    def __str__(self) -> str:
        return f"{self.method_id} {self.amount} for sale {self.sale_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise RuntimeError("Payments are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Payments are immutable.")

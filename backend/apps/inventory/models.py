from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class StockBalance(models.Model):
    """Current quantity per product and branch. Always equals the sum of its movements."""

    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, related_name="balances"
    )
    branch = models.ForeignKey("store.Branch", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "branch"], name="stockbalance_unique")
        ]

    def __str__(self) -> str:
        return f"{self.product_id}@{self.branch_id}: {self.qty}"


class MovementType(models.TextChoices):
    OPENING = "opening", "Opening"
    RECEIPT = "receipt", "Receipt"
    SALE = "sale", "Sale"
    VOID = "void", "Void"
    ADJUSTMENT = "adjustment", "Adjustment"


class StockMovement(models.Model):
    """Immutable ledger row (D7). A Postgres trigger rejects UPDATE and DELETE."""

    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, related_name="movements"
    )
    branch = models.ForeignKey("store.Branch", on_delete=models.PROTECT, related_name="+")
    type = models.CharField(max_length=20, choices=MovementType.choices)
    qty_delta = models.DecimalField(max_digits=12, decimal_places=3)
    qty_before = models.DecimalField(max_digits=12, decimal_places=3)
    qty_after = models.DecimalField(max_digits=12, decimal_places=3)
    reference_type = models.CharField(max_length=40, blank=True, default="")
    reference_id = models.CharField(max_length=40, blank=True, default="")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["product", "branch", "-id"]),
            models.Index(fields=["created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(qty_after=F("qty_before") + F("qty_delta")),
                name="stockmovement_after_is_before_plus_delta",
            )
        ]

    def __str__(self) -> str:
        return f"{self.type} {self.product_id} {self.qty_delta}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise RuntimeError("Stock movements are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Stock movements are immutable.")


class ReceiptStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    CONFIRMED = "confirmed", "Confirmed"


class GoodsReceipt(models.Model):
    """A draft changes no stock (BR-008); confirming it writes one movement per line."""

    branch = models.ForeignKey("store.Branch", on_delete=models.PROTECT, related_name="+")
    supplier_name = models.CharField(max_length=200)
    reference = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=10, choices=ReceiptStatus.choices, default=ReceiptStatus.DRAFT
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"Receipt {self.pk} {self.supplier_name}"


class GoodsReceiptLine(models.Model):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(qty__gt=0) & Q(unit_cost__gte=0), name="receiptline_amounts_valid"
            )
        ]

    def __str__(self) -> str:
        return f"{self.product_id} x {self.qty}"

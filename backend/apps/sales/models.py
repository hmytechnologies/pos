from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.catalog.models import PriceTier
from apps.fiscal.models import FiscalStatus
from apps.tax.models import TaxCategory

MONEY: dict[str, Any] = {"max_digits": 14, "decimal_places": 2}
QTY: dict[str, Any] = {"max_digits": 12, "decimal_places": 3}
RATE: dict[str, Any] = {"max_digits": 6, "decimal_places": 4}


class SaleCounter(models.Model):
    """Gap-free sale numbers per branch (D5). Locked FOR UPDATE inside the sale transaction,
    so a rolled-back sale rolls back its number too."""

    branch = models.OneToOneField(
        "store.Branch", on_delete=models.PROTECT, primary_key=True, related_name="+"
    )
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.branch_id}: {self.last_number}"


class SaleStatus(models.TextChoices):
    COMPLETED = "completed", "Completed"
    VOIDED = "voided", "Voided"


# The only columns a saved sale may change (D7); the database trigger lists them too.
MUTABLE_FIELDS = frozenset(
    {
        "status",
        "fiscal_status",
        "fiscal_receipt_number",
        "fiscal_verification_code",
        "fiscal_qr_data",
        "fiscal_response",
    }
)


class BuyerIdType(models.TextChoices):
    """What the buyer's ID number is. R2 maps these to the fiscal authority's codes."""

    TIN = "tin", "TIN"
    VRN = "vrn", "VRN"
    NATIONAL_ID = "national_id", "National ID"
    PASSPORT = "passport", "Passport"
    DRIVING_LICENCE = "driving_licence", "Driving licence"
    VOTERS_ID = "voters_id", "Voter's ID"


class Sale(models.Model):
    """A completed sale. A trigger rejects DELETE and any UPDATE other than
    completed → voided and the fiscal fields (D7)."""

    number = models.CharField(max_length=30, unique=True)
    seq = models.PositiveIntegerField()
    branch = models.ForeignKey("store.Branch", on_delete=models.PROTECT, related_name="+")
    register_session = models.ForeignKey(
        "registers.RegisterSession", on_delete=models.PROTECT, related_name="sales"
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    idempotency_key = models.UUIDField(unique=True)
    request_hash = models.CharField(max_length=64)
    status = models.CharField(
        max_length=10, choices=SaleStatus.choices, default=SaleStatus.COMPLETED
    )
    price_tier = models.CharField(
        max_length=10,
        choices=PriceTier.choices,
        default=PriceTier.RETAIL,
        help_text="The tier the cashier chose for the sale (FR-016).",
    )
    subtotal = models.DecimalField(**MONEY)
    discount_total = models.DecimalField(**MONEY, default=0)
    vat_breakdown = models.JSONField(
        default=list, help_text="[{tax_category, rate, gross, vat}] as decimal strings."
    )
    vat_total = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    # Optional buyer details for business customers (FR-036, NFR-009).
    buyer_name = models.CharField(max_length=200, blank=True, default="")
    buyer_id_type = models.CharField(
        max_length=20, choices=BuyerIdType.choices, blank=True, default=""
    )
    buyer_id_number = models.CharField(max_length=50, blank=True, default="")
    fiscal_status = models.CharField(max_length=20, choices=FiscalStatus.choices)
    fiscal_receipt_number = models.CharField(max_length=100, blank=True, default="")
    fiscal_verification_code = models.CharField(max_length=200, blank=True, default="")
    fiscal_qr_data = models.TextField(blank=True, default="")
    fiscal_response = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["created_at"])]
        constraints = [
            models.UniqueConstraint(fields=["branch", "seq"], name="sale_seq_unique_per_branch"),
            models.CheckConstraint(
                condition=Q(subtotal__gte=0)
                & Q(discount_total__gte=0)
                & Q(vat_total__gte=0)
                & Q(total=F("subtotal") - F("discount_total")),
                name="sale_totals_valid",
            ),
            models.CheckConstraint(
                condition=Q(buyer_id_type="", buyer_id_number="")
                | (~Q(buyer_id_type="") & ~Q(buyer_id_number="")),
                name="sale_buyer_id_type_with_number",
            ),
        ]

    def __str__(self) -> str:
        return self.number

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is None or not set(fields) <= MUTABLE_FIELDS:
                raise RuntimeError("A sale changes only its status and fiscal fields.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Sales are never deleted; void them.")

    @property
    def change_due(self) -> Decimal:
        return sum((p.change_given for p in self.payments.all()), Decimal("0.00"))


class SaleLine(models.Model):
    """Immutable snapshot of what was sold (BR-005, D7). Later product edits never touch it."""

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="lines")
    line_no = models.PositiveSmallIntegerField()
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    sku = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    unit_code = models.CharField(max_length=20)
    allows_fraction = models.BooleanField()
    qty = models.DecimalField(**QTY)
    price_tier = models.CharField(
        max_length=10,
        choices=PriceTier.choices,
        default=PriceTier.RETAIL,
        help_text="The tier whose price the line used: retail when a wholesale sale's "
        "product had no wholesale price.",
    )
    unit_price = models.DecimalField(**MONEY)
    unit_cost = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY, help_text="qty × unit price, before discounts.")
    line_discount = models.DecimalField(**MONEY, default=0, help_text="This line's own discount.")
    sale_discount_share = models.DecimalField(
        **MONEY, default=0, help_text="This line's share of the sale discount."
    )
    tax_category = models.CharField(max_length=20, choices=TaxCategory.choices)
    tax_rate = models.DecimalField(**RATE)

    class Meta:
        ordering = ["sale_id", "line_no"]
        constraints = [
            models.UniqueConstraint(fields=["sale", "line_no"], name="saleline_no_unique"),
            models.CheckConstraint(
                condition=Q(qty__gt=0)
                & Q(line_discount__gte=0)
                & Q(sale_discount_share__gte=0)
                & Q(line_total__gte=F("line_discount") + F("sale_discount_share")),
                name="saleline_amounts_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sale_id}#{self.line_no} {self.sku} x {self.qty}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise RuntimeError("Sale lines are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Sale lines are immutable.")

    @property
    def net_total(self) -> Decimal:
        """What the line costs after its own discount and its share of the sale discount."""
        net: Decimal = self.line_total - self.line_discount - self.sale_discount_share
        return net


class Void(models.Model):
    """A same-day void of a whole sale (FR-037, BR-004). Immutable: a trigger rejects
    UPDATE and DELETE (D7).

    `user` did the void; `manager` authorised it: the approver of the PIN approval, or
    `user` themselves when they hold `void_sale`. `register_session` is the voider's
    open session, which the cash paid back counts against, even when the sale was made
    in an earlier session (SPEC assumption "Void cash").
    """

    sale = models.OneToOneField(Sale, on_delete=models.PROTECT, related_name="void")
    reason = models.CharField(max_length=200)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approval = models.OneToOneField(
        "accounts.Approval", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    register_session = models.ForeignKey(
        "registers.RegisterSession", on_delete=models.PROTECT, related_name="voids"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=~Q(reason=""), name="void_has_reason")]

    def __str__(self) -> str:
        return f"Void of sale {self.sale_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise RuntimeError("Voids are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise RuntimeError("Voids are immutable.")


class HeldCart(models.Model):
    """A parked cart (FR-039). It holds products and quantities only: no prices, no
    discounts and no stock. Resuming re-quotes it at current prices and rates, and a cart
    is resumed at most once (`resumed_at` set under a row lock)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cart = models.JSONField(
        help_text='{"price_tier": ..., "lines": [{product, sku, name, qty}]}; sku and name '
        "as at hold time. Carts held before price tiers have no price_tier: retail."
    )
    item_count = models.PositiveSmallIntegerField()
    total = models.DecimalField(**MONEY, help_text="The quoted total when the cart was held.")
    created_at = models.DateTimeField(auto_now_add=True)
    resumed_at = models.DateTimeField(null=True, blank=True)
    resumed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(resumed_at__isnull=True, resumed_by__isnull=True)
                | Q(resumed_at__isnull=False, resumed_by__isnull=False),
                name="heldcart_resumed_with_user",
            )
        ]
        indexes = [
            models.Index(
                fields=["created_at"],
                condition=Q(resumed_at__isnull=True),
                name="heldcart_waiting",
            )
        ]

    def __str__(self) -> str:
        return f"Held cart {self.pk} ({self.item_count} lines)"

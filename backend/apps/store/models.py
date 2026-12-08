from typing import Self

from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Who did what to which record, with before and after values (FR-007, NFR-004)."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=64)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["object_type", "object_id"])]
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"{self.action} {self.object_type}:{self.object_id}"


class Jurisdiction(models.TextChoices):
    ZNZ = "ZNZ", "Zanzibar"
    TZ_MAINLAND = "TZ_MAINLAND", "Mainland"


class _Singleton(models.Model):
    """One row per table, always pk=1."""

    class Meta:
        abstract = True

    @classmethod
    def load(cls) -> Self:
        obj, _ = cls._default_manager.get_or_create(pk=1)
        return obj


class Store(_Singleton):
    legal_name = models.CharField(max_length=200, blank=True, default="")
    trading_name = models.CharField(max_length=200, blank=True, default="")
    address = models.TextField(blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    tin = models.CharField(max_length=9, blank=True, default="")
    vat_registered = models.BooleanField(default=False)
    vrn = models.CharField(max_length=30, blank=True, default="")
    zra_registration_number = models.CharField(max_length=50, blank=True, default="")
    jurisdiction = models.CharField(
        max_length=20, choices=Jurisdiction.choices, default=Jurisdiction.ZNZ
    )

    def __str__(self) -> str:
        return self.trading_name or self.legal_name or "Store"


class Branch(models.Model):
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="branches")
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self) -> str:
        return self.code


class Setting(_Singleton):
    receipt_header = models.TextField(blank=True, default="")
    receipt_footer = models.TextField(blank=True, default="")
    lipa_namba = models.CharField(max_length=30, blank=True, default="")
    variance_threshold = models.DecimalField(max_digits=14, decimal_places=2, default=1000)
    cashier_discount_limit_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    allow_negative_stock = models.BooleanField(default=False)

    def __str__(self) -> str:
        return "Settings"


class PaymentMethod(models.Model):
    class Type(models.TextChoices):
        CASH = "cash", "Cash"
        MOBILE_MONEY = "mobile_money", "Mobile money"
        CARD = "card", "Card"
        BANK_TRANSFER = "bank_transfer", "Bank transfer"

    type = models.CharField(max_length=20, choices=Type.choices, unique=True)
    name = models.CharField(max_length=50)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name


class FiscalProviderConfig(_Singleton):
    class Provider(models.TextChoices):
        NOT_CONFIGURED = "not_configured", "Not configured"

    provider = models.CharField(
        max_length=30, choices=Provider.choices, default=Provider.NOT_CONFIGURED
    )

    def __str__(self) -> str:
        return self.provider

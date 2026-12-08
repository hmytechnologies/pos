from django.db import models
from django.db.models import F, Q

from apps.store.models import Jurisdiction


class TaxCategory(models.TextChoices):
    STANDARD = "standard", "Standard"
    SPECIAL = "special", "Special"
    ZERO_RATED = "zero_rated", "Zero-rated"
    EXEMPT = "exempt", "Exempt"
    NON_VAT = "non_vat", "Non-VAT"


class Authority(models.TextChoices):
    ZRA = "ZRA", "Zanzibar Revenue Authority"
    TRA = "TRA", "Tanzania Revenue Authority"


class TaxRate(models.Model):
    """A VAT rate in percent (15.0000 = 15%), valid from `effective_from` to `effective_to`
    inclusive (EAT dates). `effective_to` null means open-ended."""

    jurisdiction = models.CharField(max_length=20, choices=Jurisdiction.choices)
    category = models.CharField(max_length=20, choices=TaxCategory.choices)
    rate = models.DecimalField(max_digits=6, decimal_places=4)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["jurisdiction", "category", "effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["jurisdiction", "category", "effective_from"], name="taxrate_start_unique"
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="taxrate_range_valid",
            ),
            models.CheckConstraint(
                condition=Q(rate__gte=0) & Q(rate__lte=100), name="taxrate_rate_pct"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.jurisdiction} {self.category} {self.rate}% from {self.effective_from}"


class FiscalTaxCodeMap(models.Model):
    """Fiscal tax code per authority and category. Placeholders until Release 2."""

    authority = models.CharField(max_length=3, choices=Authority.choices)
    category = models.CharField(max_length=20, choices=TaxCategory.choices)
    code = models.CharField(max_length=20)

    class Meta:
        ordering = ["authority", "id"]
        constraints = [
            models.UniqueConstraint(fields=["authority", "category"], name="fiscalcode_unique")
        ]

    def __str__(self) -> str:
        return f"{self.authority} {self.category} {self.code}"

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.tax.models import TaxCategory


class Category(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [models.UniqueConstraint(Lower("name"), name="category_name_unique")]

    def __str__(self) -> str:
        return self.name


class Unit(models.Model):
    code = models.CharField(max_length=20, unique=True)
    allows_fraction = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class Product(models.Model):
    sku = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.PROTECT, related_name="products"
    )
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="products")
    # Goods can be received in the purchase unit: 1 purchase unit = conversion_factor sale
    # units. Both are set or both are empty (FR-015).
    purchase_unit = models.ForeignKey(
        Unit, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    conversion_factor = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    retail_price = models.DecimalField(max_digits=14, decimal_places=2)
    # Empty: the product has no wholesale price and wholesale sales charge retail (FR-016).
    wholesale_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    last_cost = models.DecimalField(max_digits=14, decimal_places=2)
    min_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    tax_category = models.CharField(
        max_length=20, choices=TaxCategory.choices, default=TaxCategory.STANDARD
    )
    is_active = models.BooleanField(default=True)
    # Set and removed only through services.set_product_image / remove_product_image.
    image = models.ImageField(upload_to="products/", blank=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(Lower("sku"), name="product_sku_unique"),
            models.CheckConstraint(
                condition=Q(retail_price__gte=0) & Q(last_cost__gte=0) & Q(min_stock__gte=0),
                name="product_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(wholesale_price__isnull=True) | Q(wholesale_price__gte=0),
                name="product_wholesale_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(purchase_unit__isnull=True, conversion_factor__isnull=True)
                | Q(
                    purchase_unit__isnull=False,
                    conversion_factor__isnull=False,
                    conversion_factor__gt=0,
                ),
                name="product_conversion_complete",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sku} {self.name}"


class Barcode(models.Model):
    code = models.CharField(max_length=64, unique=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="barcodes")

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.code


class PriceTier(models.TextChoices):
    """Which price list a sale is charged from (FR-016). The cashier picks it per sale."""

    RETAIL = "retail", "Retail"
    WHOLESALE = "wholesale", "Wholesale"


def tier_price(product: Product, tier: str) -> tuple[Decimal, str]:
    """The price `product` sells at in `tier`, and the tier that price came from: a
    product without a wholesale price falls back to its retail price."""
    if tier == PriceTier.WHOLESALE and product.wholesale_price is not None:
        return product.wholesale_price, PriceTier.WHOLESALE
    return product.retail_price, PriceTier.RETAIL


class PriceField(models.TextChoices):
    RETAIL_PRICE = "retail_price", "Retail price"
    WHOLESALE_PRICE = "wholesale_price", "Wholesale price"
    LAST_COST = "last_cost", "Cost"


class PriceHistory(models.Model):
    """One row per change of a selling price or cost. A value is empty only for the
    wholesale price, when the product had none before or has none after."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_history")
    field = models.CharField(max_length=20, choices=PriceField.choices)
    old_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    new_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name_plural = "price history"

    def __str__(self) -> str:
        return f"{self.product_id} {self.field} {self.old_value} -> {self.new_value}"

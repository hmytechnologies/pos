"""Cart quote (D8): the only place the POS gets line totals, VAT and the total due."""

from dataclasses import dataclass
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.catalog.models import Product
from apps.core.dates import today_eat
from apps.inventory.services import qty_problem
from apps.store.models import Store
from apps.tax.services import rate_for

from .pricing import TaxedAmount, Totals, line_total, totals

MAX_LINES = 200
MAX_MONEY = Decimal("999999999999.99")  # numeric(14,2)


@dataclass(frozen=True)
class CartLineInput:
    product_id: int
    qty: Decimal


@dataclass(frozen=True)
class QuoteLine:
    product: Product
    qty: Decimal
    unit_price: Decimal
    tax_category: str
    tax_rate: Decimal
    line_total: Decimal


@dataclass(frozen=True)
class Quote:
    lines: list[QuoteLine]
    totals: Totals


def _line_errors(
    lines: list[CartLineInput], products: dict[int, Product]
) -> dict[int, dict[str, list[str]]]:
    """Errors keyed by line index, failing lines only: the shape DRF uses for list input."""
    errors: dict[int, dict[str, list[str]]] = {}
    for index, line in enumerate(lines):
        product = products.get(line.product_id)
        if product is None:
            errors[index] = {"product": ["Product not found."]}
        elif not product.is_active:
            errors[index] = {"product": [f"{product.name} is no longer sold."]}
        elif line.qty <= 0:
            errors[index] = {"qty": ["Quantity must be greater than zero."]}
        elif problem := qty_problem(product, line.qty):
            errors[index] = {"qty": [problem]}
    return errors


def quote(lines: list[CartLineInput]) -> Quote:
    """Price the cart at today's retail prices and the store's VAT rates (D6, D8).

    Line errors come back under `lines`, keyed by line index, so the till can mark the
    line at fault. A missing tax rate raises `NoTaxRateError`; it is never 0%.
    """
    if len(lines) > MAX_LINES:
        raise ValidationError({"lines": [f"A cart holds at most {MAX_LINES} lines."]})
    products = Product.objects.select_related("unit").in_bulk({line.product_id for line in lines})
    errors = _line_errors(lines, products)
    if errors:
        raise ValidationError({"lines": errors})

    jurisdiction = Store.load().jurisdiction if lines else ""
    on = today_eat()
    rates: dict[str, Decimal] = {}
    priced: list[QuoteLine] = []
    for line in lines:
        product = products[line.product_id]
        category = product.tax_category
        if category not in rates:
            rates[category] = rate_for(category, jurisdiction, on)
        amount = line_total(line.qty, product.retail_price)
        priced.append(
            QuoteLine(
                product=product,
                qty=line.qty,
                unit_price=product.retail_price,
                tax_category=category,
                tax_rate=rates[category],
                line_total=amount,
            )
        )
    result = totals(TaxedAmount(p.tax_category, p.tax_rate, p.line_total) for p in priced)
    if result.subtotal > MAX_MONEY:
        raise ValidationError({"lines": ["The cart total is too large."]})
    return Quote(lines=priced, totals=result)

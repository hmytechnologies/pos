"""NFR-001 at Release 1 scale (M18).

With 10,000 products and 20,000 sales on file, product search, barcode scans and the cart
quote answer in under 1 s at p95, and a 20-line checkout saves in under 3 s at p95.

The sales are bulk-inserted rather than sold through checkout, which would take minutes;
they still carry lines, payments and `sale` stock movements, and the ledger reconciles.
Timings are in-process through Django's test client, without gunicorn, Caddy or TLS.
Run with `-s` to see the measured p95s.
"""

import statistics
import time
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import make_user, owner  # noqa: F401
from apps.catalog.models import Barcode, Product, Unit
from apps.fiscal.models import FiscalStatus
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.inventory.testing import assert_ledger_balanced
from apps.payments.models import Payment
from apps.registers.services import current_session
from apps.sales.models import Sale, SaleCounter, SaleLine
from apps.sales.tests.conftest import body, pay, seller
from apps.store.models import Branch, PaymentMethod

N_PRODUCTS = 10_000
N_SALES = 20_000
LINES_PER_SALE = 2
STOCKED = 2_000  # the seeded sales sell these; the other products have no stock
OPENING = Decimal("1000")
PRICE = Decimal("1000.00")
BATCH = 2_000
ROUNDS = 20  # timed calls per measurement


def p95(call: Callable[[], Any], rounds: int = ROUNDS) -> float:
    timings = []
    for _ in range(rounds):
        start = time.perf_counter()
        call()
        timings.append(time.perf_counter() - start)
    return statistics.quantiles(timings, n=20)[-1]


def seed(actor: User, cashier: User) -> list[Product]:
    """10,000 products (2,000 stocked) and 20,000 two-line cash sales by `cashier`."""
    branch = Branch.objects.get(code="ZNZ1")
    piece = Unit.objects.get(code="piece")
    Product.objects.bulk_create(
        (
            Product(
                sku=f"SKU{i:06d}",
                name=f"Product {i} {'Sugar' if i % 7 == 0 else 'Item'}",
                unit=piece,
                retail_price=PRICE,
                last_cost=Decimal("800"),
            )
            for i in range(N_PRODUCTS)
        ),
        batch_size=BATCH,
    )
    products = list(Product.objects.order_by("id"))
    Barcode.objects.bulk_create(
        (Barcode(product=p, code=f"600{p.pk:09d}") for p in products), batch_size=BATCH
    )
    stocked = products[:STOCKED]
    qty = {p.pk: OPENING for p in stocked}
    StockMovement.objects.bulk_create(
        StockMovement(
            product=p,
            branch=branch,
            type=MovementType.OPENING,
            qty_delta=OPENING,
            qty_before=0,
            qty_after=OPENING,
            user=actor,
        )
        for p in stocked
    )

    session = current_session(cashier)
    assert session is not None
    total = PRICE * LINES_PER_SALE
    vat = (total * 15 / 115).quantize(Decimal("0.01"))
    sales = Sale.objects.bulk_create(
        (
            Sale(
                number=f"ZNZ1-{n:06d}",
                seq=n,
                branch=branch,
                register_session=session,
                cashier=cashier,
                idempotency_key=uuid.uuid4(),
                request_hash="0" * 64,
                subtotal=total,
                vat_breakdown=[
                    {
                        "tax_category": "standard",
                        "rate": "15.0000",
                        "gross": str(total),
                        "vat": str(vat),
                    }
                ],
                vat_total=vat,
                total=total,
                fiscal_status=FiscalStatus.NOT_CONFIGURED,
            )
            for n in range(1, N_SALES + 1)
        ),
        batch_size=BATCH,
    )
    SaleCounter.objects.update_or_create(branch=branch, defaults={"last_number": N_SALES})

    lines: list[list[SaleLine]] = []
    movements = []
    for i, sale in enumerate(sales):
        lines.append([])
        for j in range(LINES_PER_SALE):
            p = stocked[(i * LINES_PER_SALE + j) % STOCKED]
            lines[-1].append(
                SaleLine(
                    sale=sale,
                    line_no=j + 1,
                    product=p,
                    sku=p.sku,
                    name=p.name,
                    unit_code="piece",
                    allows_fraction=False,
                    qty=1,
                    unit_price=PRICE,
                    unit_cost=p.last_cost,
                    line_total=PRICE,
                    tax_category="standard",
                    tax_rate=Decimal("15"),
                )
            )
            movements.append(
                StockMovement(
                    product=p,
                    branch=branch,
                    type=MovementType.SALE,
                    qty_delta=-1,
                    qty_before=qty[p.pk],
                    qty_after=qty[p.pk] - 1,
                    reference_type="sale",
                    reference_id=str(sale.pk),
                    user=cashier,
                )
            )
            qty[p.pk] -= 1
    # A trigger accepts lines only for the sale its transaction is saving (D7), so mark
    # each sale in progress the way checkout does before adding its lines.
    with connection.cursor() as cur:
        for sale, sale_lines in zip(sales, lines, strict=True):
            cur.execute("SELECT set_config('pos.sale_in_progress', %s, true)", [str(sale.pk)])
            SaleLine.objects.bulk_create(sale_lines)
        cur.execute("SELECT set_config('pos.sale_in_progress', '', true)")
    StockMovement.objects.bulk_create(movements, batch_size=BATCH)
    StockBalance.objects.bulk_create(
        StockBalance(product_id=pk, branch=branch, qty=q) for pk, q in qty.items()
    )
    cash = PaymentMethod.objects.get(type="cash")
    Payment.objects.bulk_create(
        (Payment(sale=s, method=cash, amount=total, tendered=total, user=cashier) for s in sales),
        batch_size=BATCH,
    )
    # The rows are uncommitted, so autovacuum never sees them; plan with real statistics.
    with connection.cursor() as cur:
        cur.execute("ANALYZE")
    return stocked


@pytest.mark.django_db
def test_nfr_001_at_release_scale(owner, make_user):  # noqa: F811
    cashier = make_user("cashier")
    till: APIClient = seller(cashier)
    stocked = seed(owner, cashier)
    assert Sale.objects.count() == N_SALES
    assert Product.objects.count() >= N_PRODUCTS

    searches = iter(["sugar", "SKU004242", f"600{stocked[1500].pk:09d}", "Product 99", "zzz"] * 9)
    cart = stocked[:20]
    lines = {"lines": [{"product": p.pk, "qty": "1"} for p in cart]}

    def search() -> None:
        assert till.get("/api/products/search", {"q": next(searches)}).status_code == 200

    def scan() -> None:
        code = f"600{cart[3].pk:09d}"
        assert till.get("/api/products/by-barcode", {"code": code}).status_code == 200

    def quote() -> None:
        assert till.post("/api/cart/quote", lines, format="json").status_code == 200

    def checkout() -> None:
        resp = pay(till, body(*[(p, "1") for p in cart]))
        assert resp.status_code == 201, resp.content

    measured = {
        "search": (p95(search, rounds=40), 1.0),
        "barcode scan": (p95(scan), 1.0),
        "cart quote (20 lines)": (p95(quote), 1.0),
        "checkout (20 lines)": (p95(checkout), 3.0),
    }
    report = ", ".join(f"{k} p95 {v:.3f}s (limit {lim:.0f}s)" for k, (v, lim) in measured.items())
    print(f"\nNFR-001 with {N_PRODUCTS} products and {N_SALES} sales: {report}")
    assert all(v < limit for v, limit in measured.values()), report
    assert Sale.objects.count() == N_SALES + ROUNDS
    assert Sale.objects.order_by("-seq").first().seq == N_SALES + ROUNDS
    assert_ledger_balanced()

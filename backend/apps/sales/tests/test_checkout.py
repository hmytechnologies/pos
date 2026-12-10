import statistics
import time
import uuid
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from apps.fiscal.models import FiscalSubmission
from apps.inventory.models import StockBalance, StockMovement
from apps.payments.models import Payment
from apps.registers.models import RegisterSession
from apps.sales.models import Sale, SaleCounter, SaleLine
from apps.store.models import AuditLog, PaymentMethod, Setting
from apps.tax.models import TaxRate

from .conftest import body, close_till, pay, seller

pytestmark = pytest.mark.django_db


def nothing_sold() -> None:
    assert not Sale.objects.exists()
    assert not SaleLine.objects.exists()
    assert not Payment.objects.exists()
    assert not FiscalSubmission.objects.exists()
    assert not StockMovement.objects.filter(type="sale").exists()


def last_number() -> int:
    counter = SaleCounter.objects.first()
    return counter.last_number if counter else 0


def test_cash_sale_saves_sale_lines_payment_and_movements(till_client, cashier, stocked):
    std = stocked(retail_price=Decimal("1150"), last_cost=Decimal("800"), tax_category="standard")
    zero = stocked(retail_price=Decimal("500"), tax_category="zero_rated")

    resp = pay(till_client, body((std, "2"), (zero, "1"), tendered="5000"))

    assert resp.status_code == 201, resp.content
    out = resp.json()
    assert out["number"] == "ZNZ1-000001"
    assert out["status"] == "completed"
    assert out["cashier"] == cashier.pk
    assert out["register_session"] == RegisterSession.objects.get(cashier=cashier).pk
    assert (out["subtotal"], out["discount_total"], out["total"]) == ("2800.00", "0.00", "2800.00")
    assert out["vat"] == [
        {"tax_category": "standard", "rate": "15.0000", "gross": "2300.00", "vat": "300.00"},
        {"tax_category": "zero_rated", "rate": "0.0000", "gross": "500.00", "vat": "0.00"},
    ]
    assert out["vat_total"] == "300.00"
    assert out["payments"] == [
        {
            "method": "cash",
            "amount": "2800.00",
            "tendered": "5000.00",
            "change_given": "2200.00",
            "reference": "",
            "manually_recorded": False,
            "is_reversal": False,
        }
    ]
    assert out["change_due"] == "2200.00"
    assert out["fiscal_status"] == "not_configured"
    assert all("unit_cost" not in line for line in out["lines"])  # D14

    sale = Sale.objects.get()
    assert sale.register_session.cashier == cashier and sale.branch.code == "ZNZ1"
    movements = StockMovement.objects.filter(type="sale").order_by("product_id")
    assert [(m.product_id, m.qty_delta) for m in movements] == [
        (std.pk, Decimal("-2")),
        (zero.pk, Decimal("-1")),
    ]
    assert {(m.reference_type, m.reference_id) for m in movements} == {("Sale", str(sale.pk))}
    assert StockBalance.objects.get(product=std).qty == 8
    assert StockBalance.objects.get(product=zero).qty == 9
    payment = Payment.objects.get()
    assert payment.user == cashier and not payment.manually_recorded and not payment.is_reversal
    assert last_number() == 1


def test_line_snapshots_name_price_cost_discount_and_tax(till_client, stocked):
    p = stocked(
        retail_price=Decimal("1150"),
        last_cost=Decimal("800"),
        tax_category="standard",
        name="Sugar 1kg",
        sku="SUG1",
    )
    pay(till_client, body((p, "3")))
    line = SaleLine.objects.get()
    assert (line.line_no, line.product_id, line.sku, line.name) == (1, p.pk, "SUG1", "Sugar 1kg")
    assert (line.unit_code, line.allows_fraction, line.qty) == ("piece", False, Decimal(3))
    assert (line.unit_price, line.unit_cost, line.line_discount) == (
        Decimal("1150"),
        Decimal("800"),
        Decimal(0),
    )
    assert (line.tax_category, line.tax_rate, line.line_total) == (
        "standard",
        Decimal(15),
        Decimal("3450"),
    )


def test_price_change_after_sale_leaves_the_sale_unchanged(till_client, stocked):
    p = stocked(retail_price=Decimal("1150"), last_cost=Decimal("800"), name="Sugar")
    pay(till_client, body((p, "1")))
    type(p).objects.filter(pk=p.pk).update(
        retail_price=Decimal("2000"),
        last_cost=Decimal("1500"),
        name="Sugar NEW",
        tax_category="zero_rated",
    )
    TaxRate.objects.filter(jurisdiction="ZNZ", category="standard").update(rate=Decimal(18))

    line = SaleLine.objects.get()
    assert (line.name, line.unit_price, line.unit_cost) == ("Sugar", Decimal(1150), Decimal(800))
    assert (line.tax_category, line.tax_rate) == ("standard", Decimal(15))
    sale = Sale.objects.get()
    assert sale.total == Decimal(1150)
    assert sale.vat_breakdown[0]["vat"] == "150.00"


def test_numbers_are_gap_free_and_in_order(till_client, stocked):
    p = stocked("100")
    numbers = [pay(till_client, body((p, "1"))).json()["number"] for _ in range(3)]
    assert numbers == ["ZNZ1-000001", "ZNZ1-000002", "ZNZ1-000003"]
    assert last_number() == 3


def test_fiscal_outbox_row_written_through_not_configured_adapter(till_client, stocked):
    p = stocked()
    pay(till_client, body((p, "2")))
    sale = Sale.objects.get()
    sub = FiscalSubmission.objects.get()
    assert (sub.kind, sub.sale, sub.adapter, sub.status) == (
        "sale",
        sale,
        "not_configured",
        "not_configured",
    )
    assert sale.fiscal_status == "not_configured"
    assert sub.payload["number"] == sale.number
    assert sub.payload["total"] == "2000.00"
    assert [line["qty"] for line in sub.payload["lines"]] == ["2.000"]


# --- duplicate submits (FR-044) ---


def test_retry_with_same_key_and_body_returns_the_original_sale(till_client, stocked):
    p = stocked()
    data = body((p, "2"), tendered="5000")
    first = pay(till_client, data)
    second = pay(till_client, data)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json()
    assert Sale.objects.count() == 1 and Payment.objects.count() == 1
    assert StockBalance.objects.get(product=p).qty == 8


def test_retry_matches_on_normalised_numbers(till_client, stocked):
    p = stocked()
    key = uuid.uuid4()
    first = body((p, "2"), tendered="5000", key=key, total="2000")
    assert pay(till_client, first).status_code == 201
    resp = pay(till_client, body((p, "2.000"), tendered="5000.00", key=key, total="2000.00"))
    assert resp.status_code == 200
    assert Sale.objects.count() == 1


def test_same_key_with_different_body_is_409(till_client, stocked):
    p = stocked()
    key = uuid.uuid4()
    pay(till_client, body((p, "1"), key=key))
    resp = pay(till_client, body((p, "2"), key=key))
    assert resp.status_code == 409
    assert "different sale" in resp.json()["detail"]
    assert Sale.objects.count() == 1 and StockBalance.objects.get(product=p).qty == 9


def test_same_key_from_another_cashier_is_409(till_client, make_user, stocked):
    p = stocked()
    key = uuid.uuid4()
    pay(till_client, body((p, "1"), key=key))
    other = seller(make_user("cashier"), "TILL2")
    assert pay(other, body((p, "1"), key=key)).status_code == 409
    assert Sale.objects.count() == 1


def test_retry_after_session_closed_still_returns_the_sale(till_client, cashier, stocked):
    p = stocked()
    data = body((p, "1"))
    assert pay(till_client, data).status_code == 201
    close_till(cashier)
    assert pay(till_client, data).status_code == 200


# --- refusals: nothing is saved ---


def test_price_change_between_quote_and_pay_is_409(till_client, stocked):
    p = stocked(retail_price=Decimal("1150"))
    quoted = till_client.post(
        "/api/cart/quote", {"lines": [{"product": p.pk, "qty": "2"}]}, format="json"
    ).json()["total"]
    type(p).objects.filter(pk=p.pk).update(retail_price=Decimal("1200"))

    key = uuid.uuid4()
    resp = pay(till_client, body((p, "2"), total=quoted, key=key))
    assert resp.status_code == 409
    assert "TZS 2,400" in resp.json()["detail"]
    nothing_sold()
    # After re-quoting, the till retries with the same key and the new total.
    assert pay(till_client, body((p, "2"), total="2400", key=key)).status_code == 201


def test_expected_total_is_required(till_client, stocked):
    data = body((stocked(), "1"))
    del data["expected_total"]
    assert pay(till_client, data).status_code == 400
    nothing_sold()


def test_retry_after_success_ignores_later_price_change(till_client, stocked):
    p = stocked()
    data = body((p, "1"))
    assert pay(till_client, data).status_code == 201
    type(p).objects.filter(pk=p.pk).update(retail_price=Decimal("5000"))
    assert pay(till_client, data).status_code == 200


def test_qty_above_stock_is_refused_naming_the_product(till_client, stocked):
    ok = stocked("10")
    short = stocked("2", name="Rice 5kg")
    resp = pay(till_client, body((ok, "1"), (short, "3")))
    assert resp.status_code == 400
    [msg] = resp.json()["lines"]["1"]["qty"]
    assert "Rice 5kg" in msg
    nothing_sold()
    assert last_number() == 0
    assert StockBalance.objects.get(product=ok).qty == 10


def test_same_product_on_two_lines_is_checked_against_stock_together(till_client, stocked):
    p = stocked("3")
    resp = pay(till_client, body((p, "2"), (p, "2")))
    assert resp.status_code == 400
    assert "1" in resp.json()["lines"]
    nothing_sold()


def test_negative_stock_allowed_when_setting_is_on(till_client, stocked):
    s = Setting.load()
    s.allow_negative_stock = True
    s.save()
    p, q = stocked("1"), stocked("5")
    resp = pay(till_client, body((p, "3"), (q, "2")))
    assert resp.status_code == 201
    assert StockBalance.objects.get(product=p).qty == -2
    # FR-025: the override is audited for the product it took negative, and only that one.
    log = AuditLog.objects.get(action="stock.negative_override")
    assert (log.object_type, log.object_id, log.actor.username) == (
        "product",
        str(p.pk),
        resp.json()["cashier_username"],
    )
    assert log.after is not None
    assert (log.after["sku"], log.after["name"], log.after["qty"]) == (p.sku, p.name, "-2.000")
    assert (log.after["reference_type"], log.after["reference_id"]) == (
        "Sale",
        str(resp.json()["id"]),
    )


def test_negative_stock_blocked_writes_no_override_audit(till_client, stocked):
    p = stocked("1")
    assert pay(till_client, body((p, "3"))).status_code == 400
    assert not AuditLog.objects.filter(action="stock.negative_override").exists()


def test_tendered_below_total_is_refused(till_client, stocked):
    p = stocked()
    resp = pay(till_client, body((p, "2"), tendered="1999"))
    assert resp.status_code == 400
    assert "less than the TZS 2,000 still due" in resp.json()["payments"]["0"]["tendered"][0]
    nothing_sold()


def test_exact_tender_gives_no_change(till_client, stocked):
    p = stocked()
    out = pay(till_client, body((p, "2"), tendered="2000")).json()
    assert out["change_due"] == "0.00"


def test_empty_cart_is_refused(till_client):
    resp = pay(till_client, body())
    assert resp.status_code == 400
    assert resp.json() == {"lines": ["The cart is empty."]}
    nothing_sold()


def test_no_open_session_is_409(cashier_client, stocked):
    p = stocked()
    resp = pay(cashier_client, body((p, "1")))
    assert resp.status_code == 409
    nothing_sold()


def test_closed_session_is_409(till_client, cashier, stocked):
    p = stocked()
    close_till(cashier)
    assert pay(till_client, body((p, "1"))).status_code == 409
    nothing_sold()


@pytest.mark.parametrize(
    "payments",
    [
        [],
        [{"method": "cash", "tendered": "5000"}, {"method": "cash", "tendered": "5000"}],
        [{"method": "mobile_money", "tendered": "5000"}],  # no reference
    ],
)
def test_bad_payment_lists_are_refused(till_client, stocked, payments):
    p = stocked()
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_inactive_cash_method_is_refused(till_client, stocked):
    PaymentMethod.objects.filter(type="cash").update(is_active=False)
    p = stocked()
    resp = pay(till_client, body((p, "1")))
    assert resp.status_code == 400
    nothing_sold()


def test_inactive_or_unknown_product_is_refused(till_client, stocked):
    p = stocked(is_active=False)
    resp = pay(till_client, body((p, "1"), (999999, "1")))
    assert resp.status_code == 400
    assert set(resp.json()["lines"]) == {"0", "1"}
    nothing_sold()


def test_fractional_qty_of_whole_unit_is_refused(till_client, stocked):
    p = stocked()
    assert pay(till_client, body((p, "1.5"))).status_code == 400
    nothing_sold()


def test_missing_tax_rate_is_409(till_client, stocked):
    p = stocked(tax_category="special")
    TaxRate.objects.filter(jurisdiction="ZNZ", category="special").delete()
    assert pay(till_client, body((p, "1"))).status_code == 409
    nothing_sold()


def test_bad_idempotency_key_is_refused(till_client, stocked):
    p = stocked()
    assert pay(till_client, body((p, "1"), key="not-a-uuid")).status_code == 400


# --- rollback ---


def test_failure_after_lines_are_saved_leaves_nothing(till_client, stocked, monkeypatch):
    p = stocked()
    assert pay(till_client, body((p, "1"))).json()["number"] == "ZNZ1-000001"

    def boom(*args: object, **kwargs: object) -> None:
        # Lines, movements and the payment are already written at this point.
        assert SaleLine.objects.count() == 2 and Payment.objects.count() == 2
        assert StockMovement.objects.filter(type="sale").count() == 2
        raise RuntimeError("injected")

    monkeypatch.setattr("apps.fiscal.services.enqueue_sale", boom)
    with pytest.raises(RuntimeError, match="injected"):
        pay(till_client, body((p, "2")))
    monkeypatch.undo()

    assert Sale.objects.count() == 1 and SaleLine.objects.count() == 1
    assert Payment.objects.count() == 1 and FiscalSubmission.objects.count() == 1
    assert StockMovement.objects.filter(type="sale").count() == 1
    assert StockBalance.objects.get(product=p).qty == 9
    assert last_number() == 1
    assert pay(till_client, body((p, "1"))).json()["number"] == "ZNZ1-000002"


# --- immutability (D7) ---


def _sql(statement: str, *params: int) -> None:
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute(statement, params)


@pytest.fixture
def sale(till_client, stocked) -> Sale:
    pay(till_client, body((stocked(), "1")))
    return Sale.objects.get()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE sales_saleline SET unit_price = 1 WHERE sale_id = %s",
        "DELETE FROM sales_saleline WHERE sale_id = %s",
        "UPDATE payments_payment SET amount = 1, tendered = 1 WHERE sale_id = %s",
        "DELETE FROM payments_payment WHERE sale_id = %s",
        "UPDATE sales_sale SET total = 1, subtotal = 1 WHERE id = %s",
        "UPDATE sales_sale SET number = 'X' WHERE id = %s",
        "UPDATE sales_sale SET created_at = now() WHERE id = %s",
        "DELETE FROM sales_sale WHERE id = %s",
    ],
)
def test_database_rejects_changes_to_sold_rows(sale: Sale, statement: str):
    with pytest.raises(IntegrityError):
        _sql(statement, sale.pk)


def _insert_line(sale_id: int, product_id: int) -> None:
    _sql(
        "INSERT INTO sales_saleline (sale_id, line_no, product_id, sku, name, unit_code, "
        "allows_fraction, qty, unit_price, unit_cost, line_discount, tax_category, tax_rate, "
        "line_total) VALUES (%s, 99, %s, 'X', 'X', 'piece', false, 1, 1, 1, 0, 'standard', "
        "15, 1)",
        sale_id,
        product_id,
    )


def test_database_rejects_lines_added_to_another_sale(till_client, stocked):
    """Two sales in one test transaction: the marker names only the latest one."""
    p = stocked()
    pay(till_client, body((p, "1")))
    pay(till_client, body((p, "1")))
    first, second = Sale.objects.order_by("id")
    with pytest.raises(IntegrityError, match="while the sale is being saved"):
        _insert_line(first.pk, p.pk)
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SELECT set_config('pos.sale_in_progress', '', true)")
    with pytest.raises(IntegrityError, match="while the sale is being saved"):
        _insert_line(second.pk, p.pk)
    assert SaleLine.objects.count() == 2


def test_sale_accepts_void_and_fiscal_fields_only_forward(sale: Sale):
    _sql(
        "UPDATE sales_sale SET fiscal_status = 'submitted', fiscal_receipt_number = 'R1', "
        "fiscal_verification_code = 'V', fiscal_qr_data = 'Q', fiscal_response = '{}' "
        "WHERE id = %s",
        sale.pk,
    )
    _sql("UPDATE sales_sale SET status = 'voided' WHERE id = %s", sale.pk)
    with pytest.raises(IntegrityError):
        _sql("UPDATE sales_sale SET status = 'completed' WHERE id = %s", sale.pk)
    sale.refresh_from_db()
    assert (sale.status, sale.fiscal_status) == ("voided", "submitted")


def test_models_refuse_changes_to_sold_rows(sale: Sale):
    with pytest.raises(RuntimeError):
        sale.lines.get().save()
    with pytest.raises(RuntimeError):
        sale.lines.get().delete()
    with pytest.raises(RuntimeError):
        sale.payments.get().save()
    with pytest.raises(RuntimeError):
        sale.payments.get().delete()
    with pytest.raises(RuntimeError):
        sale.save()
    with pytest.raises(RuntimeError):
        sale.save(update_fields=["total"])
    with pytest.raises(RuntimeError):
        sale.delete()
    sale.status = "voided"
    sale.save(update_fields=["status"])


# --- speed ---


def test_checkout_p95_under_three_seconds_with_20_lines(till_client, stocked):
    products = [stocked("1000") for _ in range(20)]
    timings = []
    for _ in range(20):
        data = body(*[(p, "1") for p in products])
        start = time.perf_counter()
        assert pay(till_client, data).status_code == 201
        timings.append(time.perf_counter() - start)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 3.0, f"p95 was {p95:.3f}s"

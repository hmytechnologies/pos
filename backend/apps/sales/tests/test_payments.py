"""M8: non-cash and split payments."""

from decimal import Decimal

import pytest

from apps.payments.models import Payment
from apps.sales.models import Sale
from apps.store.models import PaymentMethod

from .conftest import body, pay

pytestmark = pytest.mark.django_db


def nothing_sold() -> None:
    assert not Sale.objects.exists() and not Payment.objects.exists()


def cash(amount: str) -> dict:
    return {"method": "cash", "tendered": amount}


def non_cash(method: str, amount: str, ref: str | None = "REF1") -> dict:
    out = {"method": method, "tendered": amount}
    if ref is not None:
        out["reference"] = ref
    return out


def test_mobile_money_alone_is_saved_manually_recorded(till_client, cashier, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("mobile_money", "10000", " MP123 ")]))
    assert resp.status_code == 201
    out = resp.json()
    assert out["payments"] == [
        {
            "method": "mobile_money",
            "amount": "10000.00",
            "tendered": "10000.00",
            "change_given": "0.00",
            "reference": "MP123",
            "manually_recorded": True,
            "is_reversal": False,
        }
    ]
    assert out["change_due"] == "0.00"
    payment = Payment.objects.get()
    assert payment.user == cashier and payment.manually_recorded and not payment.is_reversal


@pytest.mark.parametrize("method", ["card", "bank_transfer"])
def test_card_and_bank_transfer_need_a_reference(till_client, stocked, method):
    p = stocked(retail_price=Decimal("10000"))
    assert pay(till_client, body((p, "1"), payments=[non_cash(method, "10000")])).status_code == 201


@pytest.mark.parametrize("ref", [None, "", "   "])
def test_non_cash_without_reference_is_refused(till_client, stocked, ref):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("card", "10000", ref)]))
    assert resp.status_code == 400
    assert resp.json()["payments"]["0"]["reference"] == ["Enter the payment reference."]
    nothing_sold()


def test_split_cash_and_mobile_money_gives_change_on_cash_only(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(
        till_client,
        body((p, "1"), payments=[non_cash("mobile_money", "6000", "MP123"), cash("5000")]),
    )
    assert resp.status_code == 201
    out = resp.json()
    assert out["change_due"] == "1000.00"
    mm, cash_pay = out["payments"]
    assert (mm["amount"], mm["change_given"], mm["reference"]) == ("6000.00", "0.00", "MP123")
    assert mm["manually_recorded"] is True
    assert (cash_pay["amount"], cash_pay["tendered"], cash_pay["change_given"]) == (
        "4000.00",
        "5000.00",
        "1000.00",
    )
    assert cash_pay["manually_recorded"] is False and cash_pay["reference"] == ""
    assert sum(Decimal(x["amount"]) for x in out["payments"]) == Decimal(out["total"])


def test_cash_listed_first_still_covers_only_the_remainder(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    out = pay(
        till_client, body((p, "1"), payments=[cash("5000"), non_cash("card", "6000", "C1")])
    ).json()
    assert out["change_due"] == "1000.00"


def test_split_across_three_methods(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(
        till_client,
        body(
            (p, "1"),
            payments=[
                non_cash("mobile_money", "3000", "MP1"),
                non_cash("card", "2000", "CARD9"),
                cash("5000"),
            ],
        ),
    )
    assert resp.status_code == 201
    assert [x["amount"] for x in resp.json()["payments"]] == ["3000.00", "2000.00", "5000.00"]
    assert resp.json()["change_due"] == "0.00"
    assert Payment.objects.count() == 3


def test_non_cash_over_total_is_refused_because_change_is_cash_only(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("mobile_money", "10500")]))
    assert resp.status_code == 400
    assert "Only cash gives change" in resp.json()["payments"][0]
    nothing_sold()


def test_split_non_cash_over_total_is_refused(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    payments = [non_cash("mobile_money", "6000", "A"), non_cash("card", "5000", "B")]
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_non_cash_short_of_total_is_refused(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("mobile_money", "6000")]))
    assert resp.status_code == 400
    assert "Add a cash payment" in resp.json()["payments"][0]
    nothing_sold()


def test_cash_short_of_the_remainder_is_refused(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(
        till_client, body((p, "1"), payments=[non_cash("mobile_money", "6000"), cash("3999")])
    )
    assert resp.status_code == 400
    assert "still due" in resp.json()["payments"]["1"]["tendered"][0]
    nothing_sold()


def test_cash_is_refused_when_non_cash_already_covers_the_total(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("card", "10000", "C"), cash("5000")]))
    assert resp.status_code == 400
    nothing_sold()


@pytest.mark.parametrize("amount", ["0", "0.00"])
def test_zero_non_cash_amount_is_refused(till_client, stocked, amount):
    p = stocked(retail_price=Decimal("10000"))
    payments = [non_cash("card", amount, "C"), cash("10000")]
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_cash_with_a_reference_is_refused(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    payments = [{"method": "cash", "tendered": "10000", "reference": "x"}]
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_a_method_can_be_used_once_per_sale(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    payments = [non_cash("card", "5000", "A"), non_cash("card", "5000", "B")]
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_inactive_method_is_refused_but_others_still_work(till_client, stocked):
    PaymentMethod.objects.filter(type="mobile_money").update(is_active=False)
    p = stocked(retail_price=Decimal("10000"))
    resp = pay(till_client, body((p, "1"), payments=[non_cash("mobile_money", "10000")]))
    assert resp.status_code == 400
    assert pay(till_client, body((p, "1"), payments=[non_cash("card", "10000")])).status_code == 201


def test_over_long_reference_is_refused(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    payments = [non_cash("card", "10000", "x" * 101)]
    assert pay(till_client, body((p, "1"), payments=payments)).status_code == 400
    nothing_sold()


def test_retry_returns_same_sale_and_changed_reference_is_409(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    first = body((p, "1"), payments=[non_cash("card", "10000", "A")])
    assert pay(till_client, first).status_code == 201
    assert pay(till_client, first).status_code == 200
    other = body((p, "1"), payments=[non_cash("card", "10000", "B")], key=first["idempotency_key"])
    assert pay(till_client, other).status_code == 409
    assert Sale.objects.count() == 1 and Payment.objects.count() == 1


def test_receipt_flags_non_cash_lines_as_manually_recorded(till_client, stocked):
    p = stocked(retail_price=Decimal("10000"))
    sale = pay(
        till_client,
        body((p, "1"), payments=[non_cash("mobile_money", "6000", "MP123"), cash("5000")]),
    ).json()
    receipt = till_client.get(f"/api/sales/{sale['id']}/receipt").json()
    assert [(x["method"], x["reference"], x["manually_recorded"]) for x in receipt["payments"]] == [
        ("mobile_money", "MP123", True),
        ("cash", "", False),
    ]
    assert receipt["change_due"] == "1000.00"

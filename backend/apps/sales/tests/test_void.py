"""Voiding a sale (M10): one transaction, same EAT day, manager or manager PIN."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Approval, User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Unit
from apps.core.dates import EAT
from apps.fiscal.models import FiscalSubmission
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import reconcile
from apps.payments.models import Payment
from apps.registers.models import RegisterSession
from apps.sales.models import Sale, Void
from apps.store.models import AuditLog

from .conftest import body, pay, seller
from .test_checkout import _sql

pytestmark = pytest.mark.django_db

PIN = "4321"
REASON = "Customer changed their mind"


@pytest.fixture
def manager(make_user) -> User:
    m: User = make_user("manager")
    m.pin_hash = make_password(PIN)
    m.save(update_fields=["pin_hash"])
    return m


@pytest.fixture
def manager_client(manager: User) -> APIClient:
    """The manager with their own open session on another till."""
    return seller(manager, "TILL2")


def void(c: APIClient, sale_id: int, reason: str = REASON, approval: str = "") -> Any:
    data = {"reason": reason}
    if approval:
        data["approval"] = approval
    return c.post(f"/api/sales/{sale_id}/void", data, format="json")


def approve_void(c: APIClient, manager: User, sale_id: int, reason: str = REASON) -> str:
    resp = c.post(
        "/api/approvals",
        {
            "approver": manager.pk,
            "pin": PIN,
            "action": "void_sale",
            "void": {"sale": sale_id, "reason": reason},
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    return str(resp.json()["token"])


def sell(c: APIClient, *lines: Any, **kwargs: Any) -> dict[str, Any]:
    resp = pay(c, body(*lines, **kwargs))
    assert resp.status_code == 201, resp.content
    out: dict[str, Any] = resp.json()
    return out


def at(monkeypatch: pytest.MonkeyPatch, when: dt.datetime) -> None:
    monkeypatch.setattr(timezone, "now", lambda: when)


def nothing_voided(sale_id: int) -> None:
    assert Sale.objects.get(pk=sale_id).status == "completed"
    assert not Void.objects.exists()
    assert not StockMovement.objects.filter(type="void").exists()
    assert not Payment.objects.filter(is_reversal=True).exists()
    assert not FiscalSubmission.objects.filter(kind="void").exists()
    assert not AuditLog.objects.filter(action="sale.void").exists()


# --- the spec's void ---


def test_manager_void_returns_stock_reverses_payments_and_marks_voided(
    till_client, cashier, manager, manager_client, stocked
):
    a = stocked(retail_price=Decimal("3000"))
    b = stocked(retail_price=Decimal("2000"))
    # Total 8,000: mobile money 5,000, cash 3,000 kept of 5,000 tendered.
    sale = sell(
        till_client,
        (a, "2"),
        (b, "1"),
        payments=[
            {"method": "mobile_money", "tendered": "5000", "reference": "MP123"},
            {"method": "cash", "tendered": "5000"},
        ],
    )

    resp = void(manager_client, sale["id"])

    assert resp.status_code == 200, resp.content
    out = resp.json()
    assert out["status"] == "voided"
    session = RegisterSession.objects.get(cashier=manager)
    v = Void.objects.get()
    assert out["void"] == {
        "reason": REASON,
        "user": manager.pk,
        "user_username": manager.username,
        "manager": manager.pk,
        "manager_username": manager.username,
        "register_session": session.pk,
        "created_at": out["void"]["created_at"],
    }
    assert (v.sale_id, v.user, v.manager, v.approval, v.register_session) == (
        sale["id"],
        manager,
        manager,
        None,
        session,
    )

    # Stock returns, one `void` movement per line.
    assert StockBalance.objects.get(product=a).qty == 10
    assert StockBalance.objects.get(product=b).qty == 10
    movements = StockMovement.objects.filter(type="void").order_by("product_id")
    assert [(m.product_id, m.qty_delta, m.user) for m in movements] == [
        (a.pk, Decimal("2"), manager),
        (b.pk, Decimal("1"), manager),
    ]
    assert {(m.reference_type, m.reference_id) for m in movements} == {("Void", str(v.pk))}
    assert reconcile() == []

    # One reversal per payment, of what the payment applied, by the voider.
    reversals = Payment.objects.filter(is_reversal=True).order_by("id")
    assert [
        (
            p.method.type,
            p.amount,
            p.tendered,
            p.change_given,
            p.reference,
            p.manually_recorded,
            p.user,
        )
        for p in reversals
    ] == [
        ("mobile_money", Decimal("5000"), Decimal("5000"), Decimal(0), "MP123", True, manager),
        ("cash", Decimal("3000"), Decimal("3000"), Decimal(0), "", False, manager),
    ]
    assert Payment.objects.filter(is_reversal=False).count() == 2
    assert [p["is_reversal"] for p in out["payments"]] == [False, False, True, True]

    # The cash paid back counts against the voider's session, not the sale's.
    assert session.pk != out["register_session"]
    cash_back = Payment.objects.filter(
        is_reversal=True, method__type="cash", sale__void__register_session=session
    )
    assert [p.amount for p in cash_back] == [Decimal("3000")]

    log = AuditLog.objects.get(action="sale.void")
    assert (log.actor, log.approver, log.object_id) == (manager, None, str(sale["id"]))
    assert log.before == {"number": sale["number"], "status": "completed", "total": "8000.00"}
    assert log.after == {"number": sale["number"], "status": "voided", "reason": REASON}

    outbox = FiscalSubmission.objects.get(kind="void")
    assert (outbox.sale_id, outbox.status) == (sale["id"], "not_configured")
    assert outbox.payload["number"] == sale["number"]
    assert outbox.payload["reason"] == REASON


def test_voided_sale_stays_visible_with_its_status(till_client, manager_client, stocked):
    sale = sell(till_client, (stocked(), "1"), tendered="5000")
    void(manager_client, sale["id"])

    detail = manager_client.get(f"/api/sales/{sale['id']}").json()
    assert detail["status"] == "voided" and detail["void"]["reason"] == REASON
    history = manager_client.get("/api/sales").json()["results"]
    assert [(r["number"], r["status"]) for r in history] == [(sale["number"], "voided")]
    receipt = till_client.get(f"/api/sales/{sale['id']}/receipt").json()
    assert receipt["status"] == "voided"
    assert [p["amount"] for p in receipt["payments"]] == [sale["total"]]  # not the reversal


# --- who can void ---


def test_cashier_needs_a_manager_pin_to_void(till_client, cashier, manager, stocked):
    p = stocked()
    sale = sell(till_client, (p, "1"))

    resp = void(till_client, sale["id"])
    assert resp.status_code == 403
    assert resp.json() == {
        "detail": "Manager approval needed: void sale",
        "code": "approval_required",
        "approvals": [
            {
                "action": "void_sale",
                "line": None,
                "product": None,
                "qty": None,
                "sale_total": None,
                "price_tier": None,
            }
        ],
    }
    nothing_voided(sale["id"])

    token = approve_void(till_client, manager, sale["id"])
    resp = void(till_client, sale["id"], approval=token)

    assert resp.status_code == 200, resp.content
    v = Void.objects.get()
    assert (v.user, v.manager) == (cashier, manager)
    assert v.register_session == RegisterSession.objects.get(cashier=cashier)
    approval = Approval.objects.get()
    assert v.approval == approval
    assert approval.used_at is not None
    assert (approval.used_for_type, approval.used_for_id) == ("void", str(v.pk))
    log = AuditLog.objects.get(action="sale.void")
    assert (log.actor, log.approver) == (cashier, manager)
    assert StockBalance.objects.get(product=p).qty == 10


def test_manager_without_void_sale_needs_approval_too(till_client, make_user, manager, stocked):
    sale = sell(till_client, (stocked(), "1"))
    other = make_user("manager", permission_revokes=["void_sale"])
    c = seller(other, "TILL2")
    resp = void(c, sale["id"])
    assert resp.status_code == 403 and resp.json()["code"] == "approval_required"
    nothing_voided(sale["id"])


def test_void_approval_is_for_that_sale_and_reason_only(till_client, manager, stocked):
    p = stocked()
    first = sell(till_client, (p, "1"))
    second = sell(till_client, (p, "1"))

    for_first = approve_void(till_client, manager, first["id"])
    resp = void(till_client, second["id"], approval=for_first)
    assert resp.status_code == 403
    assert resp.json()["code"] == "approval_invalid"
    assert resp.json()["detail"] == "This approval is for a different void sale."

    resp = void(till_client, first["id"], reason="Another reason", approval=for_first)
    assert resp.status_code == 403 and resp.json()["code"] == "approval_invalid"
    nothing_voided(first["id"])

    assert void(till_client, first["id"], approval=for_first).status_code == 200
    resp = void(till_client, second["id"], approval=for_first)  # single use
    assert resp.status_code == 403
    assert "already used" in resp.json()["detail"]
    assert Sale.objects.get(pk=second["id"]).status == "completed"


def test_discount_approval_cannot_void(till_client, manager, stocked):
    sale = sell(till_client, (stocked(), "1"))
    resp = till_client.post(
        "/api/approvals",
        {
            "approver": manager.pk,
            "pin": PIN,
            "action": "discount_above_limit",
            "sale_total": "1000",
            "discount": {"kind": "percent", "value": "10", "reason": REASON},
        },
        format="json",
    )
    resp = void(till_client, sale["id"], approval=resp.json()["token"])
    assert resp.status_code == 403
    assert resp.json()["detail"] == (
        "This approval is for a discount above limit, not a void sale."
    )
    nothing_voided(sale["id"])


def test_cashier_cannot_void_someone_elses_sale(till_client, make_user, manager, stocked):
    sale = sell(till_client, (stocked(), "1"))
    other = seller(make_user("cashier"), "TILL2")
    assert void(other, sale["id"]).status_code == 404
    nothing_voided(sale["id"])


# --- refusals ---


def test_void_twice_is_refused(till_client, manager_client, stocked):
    p = stocked()
    sale = sell(till_client, (p, "1"))
    assert void(manager_client, sale["id"]).status_code == 200

    resp = void(manager_client, sale["id"])

    assert resp.status_code == 409
    assert resp.json()["detail"] == f"Sale {sale['number']} is already voided."
    assert Void.objects.count() == 1
    assert Payment.objects.filter(is_reversal=True).count() == 1
    assert StockBalance.objects.get(product=p).qty == 10


def test_void_needs_an_open_register_session(till_client, manager, stocked):
    sale = sell(till_client, (stocked(), "1"))
    resp = void(login_client(manager), sale["id"])
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Open the register before voiding a sale."
    nothing_voided(sale["id"])


def test_sale_from_an_earlier_eat_day_is_refused(monkeypatch, till_client, manager_client, stocked):
    p = stocked()
    at(monkeypatch, dt.datetime(2026, 12, 7, 23, 50, tzinfo=EAT))
    sale = sell(till_client, (p, "1"))
    # Ten past midnight EAT: still 7 December in UTC, but a new business day.
    at(monkeypatch, dt.datetime(2026, 12, 8, 0, 10, tzinfo=EAT))

    resp = void(manager_client, sale["id"])

    assert resp.status_code == 409
    assert resp.json()["detail"] == (
        f"Sale {sale['number']} was made on 07/12/2026. Only today's sales can be voided."
    )
    nothing_voided(sale["id"])
    assert StockBalance.objects.get(product=p).qty == 9


def test_same_eat_day_counts_even_across_utc_dates(
    monkeypatch, till_client, manager_client, stocked
):
    at(monkeypatch, dt.datetime(2026, 12, 7, 0, 10, tzinfo=EAT))  # 6 December in UTC
    sale = sell(till_client, (stocked(), "1"))
    at(monkeypatch, dt.datetime(2026, 12, 7, 23, 55, tzinfo=EAT))
    assert void(manager_client, sale["id"]).status_code == 200


@pytest.mark.parametrize("reason", ["", "   "])
def test_void_needs_a_reason(till_client, manager_client, stocked, reason):
    sale = sell(till_client, (stocked(), "1"))
    resp = void(manager_client, sale["id"], reason=reason)
    assert resp.status_code == 400
    assert "reason" in resp.json()
    nothing_voided(sale["id"])


def test_unknown_sale_is_404(manager_client):
    assert void(manager_client, 999_999).status_code == 404


def test_failure_mid_void_saves_nothing(monkeypatch, till_client, manager_client, stocked):
    p = stocked()
    sale = sell(till_client, (p, "1"))

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected")

    monkeypatch.setattr("apps.payments.services.reverse", boom)  # after the stock returned
    with pytest.raises(RuntimeError, match="injected"):
        void(manager_client, sale["id"])

    nothing_voided(sale["id"])
    assert StockBalance.objects.get(product=p).qty == 9


# --- immutability (D7) ---


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE sales_void SET reason = 'x' WHERE sale_id = %s",
        "DELETE FROM sales_void WHERE sale_id = %s",
        "UPDATE sales_sale SET status = 'completed' WHERE id = %s",
    ],
)
def test_database_rejects_changes_to_a_void(till_client, manager_client, stocked, statement):
    sale = sell(till_client, (stocked(), "1"))
    void(manager_client, sale["id"])
    with pytest.raises(IntegrityError):
        _sql(statement, sale["id"])


def test_void_model_refuses_changes(till_client, manager_client, stocked):
    sale = sell(till_client, (stocked(), "1"))
    void(manager_client, sale["id"])
    v = Void.objects.get()
    v.reason = "x"
    with pytest.raises(RuntimeError):
        v.save()
    with pytest.raises(RuntimeError):
        v.delete()


def test_void_returns_a_fraction_after_the_unit_became_whole(
    till_client, manager_client, owner, stocked
):
    """The void returns what the sale line recorded, whatever the product's unit is now."""
    p = stocked(qty="11.5", unit="kg")
    sale = sell(till_client, (p, "1.5"))  # leaves 10 kg, so the unit may change
    p.unit = Unit.objects.get(code="piece")
    p.save(update_fields=["unit"])

    resp = void(manager_client, sale["id"])

    assert resp.status_code == 200, resp.content
    assert StockBalance.objects.get(product=p).qty == Decimal("11.5")

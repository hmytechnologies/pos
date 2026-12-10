"""Register close, X-report, closing summary and session history (M11)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, connection, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Approval, User
from apps.registers.models import ClosingSummary, RegisterSession, SessionStatus
from apps.registers.reports import expected_cash
from apps.sales.models import Sale, Void
from apps.sales.tests.conftest import body, pay, seller
from apps.store.models import AuditLog, Setting, Store

pytestmark = pytest.mark.django_db

PIN = "4321"


# --- expected cash: the formula, as a table ---


@pytest.mark.parametrize(
    ("opening_float", "received", "change", "voided", "expected"),
    [
        ("50000", "120000", "8000", "2000", "160000"),  # the spec's example
        ("50000", "0", "0", "0", "50000"),  # no sales: expected = float
        ("0", "0", "0", "0", "0"),
        ("0", "15000", "5000", "0", "10000"),
        ("20000", "0", "0", "3000", "17000"),  # only a void of an earlier session's sale
        ("10000", "1000.50", "0.50", "0", "11000.00"),
        ("1000", "0", "0", "5000", "-4000"),  # paid back more than the drawer held
    ],
)
def test_expected_cash_formula(opening_float, received, change, voided, expected):
    got = expected_cash(Decimal(opening_float), Decimal(received), Decimal(change), Decimal(voided))
    assert got == Decimal(expected)


# --- helpers ---


def session_of(user: User) -> RegisterSession:
    return RegisterSession.objects.get(cashier=user, status=SessionStatus.OPEN)


def x_report(c: APIClient, session: RegisterSession, counted: str | None = None) -> Any:
    query = {} if counted is None else {"counted_cash": counted}
    return c.get(f"/api/register-sessions/{session.pk}/x-report", query)


def close(
    c: APIClient, session: RegisterSession, counted: str, note: str = "", approval: str = ""
) -> Any:
    data = {"counted_cash": counted, "note": note}
    if approval:
        data["approval"] = approval
    return c.post(f"/api/register-sessions/{session.pk}/close", data, format="json")


def sell(c: APIClient, *lines: Any, **kwargs: Any) -> dict[str, Any]:
    resp = pay(c, body(*lines, **kwargs))
    assert resp.status_code == 201, resp.content
    out: dict[str, Any] = resp.json()
    return out


def void(c: APIClient, sale_id: int, approval: str = "") -> Any:
    data = {"reason": "Wrong item"}
    if approval:
        data["approval"] = approval
    return c.post(f"/api/sales/{sale_id}/void", data, format="json")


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


def approve_variance(
    c: APIClient, manager: User, session: RegisterSession, counted: str, note: str
) -> str:
    resp = c.post(
        "/api/approvals",
        {
            "approver": manager.pk,
            "pin": PIN,
            "action": "register_variance",
            "variance": {"session": session.pk, "counted_cash": counted, "note": note},
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    return str(resp.json()["token"])


@pytest.fixture
def spec_example(till_client, cashier, manager, stocked) -> RegisterSession:
    """The spec's example: float 50,000; cash received 120,000; change 8,000; and a
    2,000 sale voided on this till with a manager's PIN, so cash voided 2,000."""
    small, big = stocked(retail_price=Decimal("2000")), stocked(retail_price=Decimal("108000"))
    sell(till_client, (small, "1"), tendered="2000")
    sell(till_client, (big, "1"), tendered="116000")  # change 8,000
    to_void = sell(till_client, (small, "1"), tendered="2000")
    resp = till_client.post(
        "/api/approvals",
        {
            "approver": manager.pk,
            "pin": PIN,
            "action": "void_sale",
            "void": {"sale": to_void["id"], "reason": "Wrong item"},
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    assert void(till_client, to_void["id"], resp.json()["token"]).status_code == 200
    return session_of(cashier)


# --- X-report ---


def test_x_report_shows_running_totals_and_keeps_session_open(till_client, spec_example):
    resp = x_report(till_client, spec_example)
    assert resp.status_code == 200, resp.content
    r = resp.json()
    assert r["session"] == spec_example.pk
    assert r["opening_float"] == "50000.00"
    assert r["cash_received"] == "120000.00"
    assert r["change_given"] == "8000.00"
    assert r["cash_voided"] == "2000.00"
    assert r["expected_cash"] == "160000.00"
    assert r["sale_count"] == 3 and r["void_count"] == 1
    assert r["sales_total"] == "112000.00" and r["voids_total"] == "2000.00"
    assert r["net_total"] == "110000.00"
    cash = next(m for m in r["by_method"] if m["method"] == "cash")
    assert (cash["received"], cash["reversed"], cash["net"]) == (
        "112000.00",
        "2000.00",
        "110000.00",
    )
    assert r["counted_cash"] is None and r["variance"] is None and r["needs_note"] is None
    assert RegisterSession.objects.get(pk=spec_example.pk).status == SessionStatus.OPEN


def test_spec_example_counted_159500_gives_variance_minus_500(till_client, spec_example):
    r = x_report(till_client, spec_example, counted="159500").json()
    assert r["expected_cash"] == "160000.00" and r["variance"] == "-500.00"
    assert r["needs_note"] is False and r["needs_approval"] is False

    resp = close(till_client, spec_example, "159500")
    assert resp.status_code == 200, resp.content
    s = resp.json()
    assert s["status"] == "closed" and s["closed_at"]
    assert (s["expected_cash"], s["counted_cash"], s["variance"]) == (
        "160000.00",
        "159500.00",
        "-500.00",
    )
    assert s["close_note"] == "" and s["variance_approver_username"] is None
    assert s["summary"]["expected_cash"] == "160000.00"
    assert s["summary"]["cash_voided"] == "2000.00"
    assert s["summary"]["variance"] == "-500.00"


def test_closing_with_no_sales_expects_the_float(till_client, cashier):
    session = session_of(cashier)
    assert x_report(till_client, session).json()["expected_cash"] == "50000.00"
    resp = close(till_client, session, "50000")
    assert resp.status_code == 200, resp.content
    assert resp.json()["variance"] == "0.00"
    assert resp.json()["summary"]["sale_count"] == 0


def test_x_report_of_a_closed_session_is_409(till_client, cashier):
    session = session_of(cashier)
    close(till_client, session, "50000")
    assert x_report(till_client, session).status_code == 409


def test_x_report_with_count_says_whether_a_note_and_approval_are_needed(
    till_client, cashier, manager, manager_client
):
    r = x_report(till_client, session_of(cashier), counted="48000").json()
    assert r["variance"] == "-2000.00" and r["variance_threshold"] == "1000.00"
    assert r["needs_note"] is True and r["needs_approval"] is True
    mine = x_report(manager_client, session_of(manager), counted="48000").json()
    assert mine["needs_note"] is True and mine["needs_approval"] is False


# --- voids across sessions ---


def test_void_of_an_earlier_sessions_sale_counts_in_the_voiders_session(
    manager, manager_client, stocked
):
    p = stocked(retail_price=Decimal("3000"))
    sold = sell(manager_client, (p, "1"), tendered="5000")  # change 2,000
    first = session_of(manager)
    assert close(manager_client, first, "53000").status_code == 200
    summary_before = ClosingSummary.objects.get(session=first).data

    second = RegisterSession.objects.get(
        pk=manager_client.post(
            "/api/register-sessions",
            {"register": first.register_id, "opening_float": "20000"},
            format="json",
        ).json()["id"]
    )
    assert void(manager_client, sold["id"]).status_code == 200

    r = x_report(manager_client, second).json()
    assert r["cash_voided"] == "3000.00"
    assert r["expected_cash"] == "17000.00"
    assert r["sale_count"] == 0 and r["void_count"] == 1
    assert r["voids_total"] == "3000.00" and r["net_total"] == "-3000.00"
    # The earlier session and its summary are untouched.
    first.refresh_from_db()
    assert first.expected_cash == Decimal("53000") and first.status == SessionStatus.CLOSED
    assert ClosingSummary.objects.get(session=first).data == summary_before


def test_void_on_another_till_counts_there_not_in_the_sellers_session(
    till_client, cashier, manager, manager_client, stocked
):
    p = stocked(retail_price=Decimal("4000"))
    sold = sell(till_client, (p, "1"), tendered="4000")
    assert void(manager_client, sold["id"]).status_code == 200

    sellers = x_report(till_client, session_of(cashier)).json()
    assert sellers["cash_received"] == "4000.00" and sellers["cash_voided"] == "0.00"
    assert sellers["expected_cash"] == "54000.00"
    voiders = x_report(manager_client, session_of(manager)).json()
    assert voiders["cash_voided"] == "4000.00" and voiders["expected_cash"] == "46000.00"


# --- variance threshold ---


@pytest.mark.parametrize("counted", ["49000", "51000"])
def test_variance_exactly_at_threshold_needs_no_note(till_client, cashier, counted):
    resp = close(till_client, session_of(cashier), counted)
    assert resp.status_code == 200, resp.content


@pytest.mark.parametrize("counted", ["48999.99", "51000.01"])
def test_variance_above_threshold_needs_a_note(till_client, cashier, counted):
    session = session_of(cashier)
    resp = close(till_client, session, counted)
    assert resp.status_code == 400
    assert "note" in resp.json()
    assert session_of(cashier).pk == session.pk  # still open


def test_threshold_comes_from_settings(till_client, cashier):
    Setting.objects.update(variance_threshold=Decimal("5000"))
    assert close(till_client, session_of(cashier), "46000").status_code == 200


def test_cashier_needs_a_manager_pin_for_a_large_variance(till_client, cashier, manager):
    session = session_of(cashier)
    note = "Gave too much change"
    resp = close(till_client, session, "48000", note)
    assert resp.status_code == 403
    assert resp.json()["code"] == "approval_required"
    assert resp.json()["approvals"][0]["action"] == "register_variance"

    token = approve_variance(till_client, manager, session, "48000", note)
    resp = close(till_client, session, "48000", note, token)
    assert resp.status_code == 200, resp.content
    body_ = resp.json()
    assert body_["variance"] == "-2000.00" and body_["close_note"] == note
    assert body_["variance_approver_username"] == manager.username
    assert body_["summary"]["variance_approver"] == manager.username
    approval = Approval.objects.get()
    assert approval.used_at is not None and approval.used_for_id == str(session.pk)
    log = AuditLog.objects.get(action="register_session.close")
    assert log.actor == cashier and log.approver == manager
    assert log.after["variance"] == "-2000.00"


def test_variance_approval_is_bound_to_the_count_and_note(till_client, cashier, manager):
    session = session_of(cashier)
    token = approve_variance(till_client, manager, session, "48000", "Short")
    resp = close(till_client, session, "45000", "Short", token)
    assert resp.status_code == 403 and resp.json()["code"] == "approval_invalid"
    resp = close(till_client, session, "48000", "Something else", token)
    assert resp.status_code == 403 and resp.json()["code"] == "approval_invalid"
    assert session_of(cashier).pk == session.pk


def test_variance_approver_needs_approve(till_client, cashier, make_user):
    clerk = make_user("manager", permission_revokes=["approve"])
    clerk.pin_hash = make_password(PIN)
    clerk.save(update_fields=["pin_hash"])
    resp = till_client.post(
        "/api/approvals",
        {
            "approver": clerk.pk,
            "pin": PIN,
            "action": "register_variance",
            "variance": {"session": session_of(cashier).pk, "counted_cash": "1", "note": "x"},
        },
        format="json",
    )
    assert resp.status_code == 403


def test_manager_closes_own_large_variance_with_a_note_only(manager, manager_client):
    session = session_of(manager)
    assert close(manager_client, session, "40000").status_code == 400
    resp = close(manager_client, session, "40000", "Float was short at open")
    assert resp.status_code == 200, resp.content
    assert resp.json()["variance_approver_username"] == manager.username


# --- who can close, and only once ---


def test_closing_twice_is_409(till_client, cashier):
    session = session_of(cashier)
    assert close(till_client, session, "50000").status_code == 200
    assert close(till_client, session, "50000").status_code == 409


def test_only_the_sessions_cashier_closes_it(till_client, cashier, manager_client, make_user):
    session = session_of(cashier)
    assert close(manager_client, session, "50000").status_code == 403
    other = seller(make_user("cashier"), "TILL3")
    assert close(other, session, "50000").status_code == 404
    assert session_of(cashier).pk == session.pk


def test_negative_count_is_400(till_client, cashier):
    assert close(till_client, session_of(cashier), "-1").status_code == 400


# --- after close ---


def test_selling_against_a_closed_session_is_refused(till_client, cashier, stocked):
    p = stocked()
    close(till_client, session_of(cashier), "50000")
    resp = pay(till_client, body((p, "1")))
    assert resp.status_code == 409
    assert Sale.objects.count() == 0


def test_closing_summary_by_tax_category_and_payment_method(till_client, cashier, stocked):
    std = stocked(retail_price=Decimal("1150"))
    zero = stocked(retail_price=Decimal("500"), tax_category="zero_rated")
    sell(
        till_client,
        (std, "2"),
        (zero, "1"),
        payments=[
            {"method": "mobile_money", "tendered": "1000", "reference": "MP123"},
            {"method": "cash", "tendered": "2000"},
        ],
    )
    Store.objects.update(trading_name="Duka la Mfano")
    resp = close(till_client, session_of(cashier), "51800")
    assert resp.status_code == 200, resp.content
    summary = resp.json()["summary"]
    by_method = {m["method"]: m for m in summary["by_method"]}
    assert by_method["cash"]["received"] == "1800.00"
    assert by_method["mobile_money"]["received"] == "1000.00"
    by_tax = {(t["tax_category"], t["rate"]): t for t in summary["by_tax"]}
    standard = by_tax[("standard", "15.0000")]
    assert standard["gross"] == "2300.00" and standard["vat"] == "300.00"
    assert standard["net_gross"] == "2300.00" and standard["voided_gross"] == "0.00"
    assert by_tax[("zero_rated", "0.0000")]["vat"] == "0.00"
    assert summary["sales_total"] == "2800.00"
    assert summary["cashier"] == cashier.username and summary["register_code"] == "TILL1"
    assert summary["store_name"] == "Duka la Mfano"
    assert ClosingSummary.objects.get().data["expected_cash"] == "51800.00"


# --- database: closed sessions and summaries are read-only ---


@pytest.fixture
def closed(till_client, cashier, stocked) -> RegisterSession:
    sell(till_client, (stocked(), "1"), tendered="1000")
    session = session_of(cashier)
    assert close(till_client, session, "51000").status_code == 200
    return RegisterSession.objects.get(pk=session.pk)


def test_trigger_rejects_update_and_delete_of_a_closed_session(closed):
    for change in (
        {"counted_cash": Decimal("1")},
        {"close_note": "edited"},
        {"status": SessionStatus.OPEN, "closed_at": None},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            RegisterSession.objects.filter(pk=closed.pk).update(**change)
    with pytest.raises(IntegrityError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("DELETE FROM registers_registersession WHERE id = %s", [closed.pk])


def test_trigger_keeps_an_open_sessions_till_cashier_and_float(till_client, cashier):
    session = session_of(cashier)
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.filter(pk=session.pk).update(opening_float=Decimal("1"))


def test_closed_session_needs_its_figures(till_client, cashier):
    session = session_of(cashier)
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.filter(pk=session.pk).update(
            status=SessionStatus.CLOSED, closed_at=session.opened_at
        )


def test_trigger_rejects_changing_a_closing_summary(closed):
    with pytest.raises(IntegrityError), transaction.atomic():
        ClosingSummary.objects.filter(session=closed).update(data={})
    with pytest.raises(IntegrityError), transaction.atomic():
        ClosingSummary.objects.filter(session=closed).delete()


def test_trigger_rejects_a_sale_or_void_in_a_closed_session(closed):
    sale = Sale.objects.get()
    copy = Sale.objects.get(pk=sale.pk)
    copy.pk = None
    copy._state.adding = True
    copy.number, copy.seq = "ZNZ1-999999", 999999
    copy.idempotency_key = uuid.uuid4()
    with pytest.raises(IntegrityError, match="open register session"), transaction.atomic():
        copy.save()
    with pytest.raises(IntegrityError, match="open register session"), transaction.atomic():
        Void.objects.create(
            sale=sale,
            reason="x",
            user=closed.cashier,
            manager=closed.cashier,
            register_session=closed,
        )


# --- session history ---


def test_session_history_cashier_sees_own_manager_sees_all(
    till_client, cashier, manager, manager_client
):
    mine = session_of(cashier)
    close(till_client, mine, "50000")
    theirs = session_of(manager)

    rows = till_client.get("/api/register-sessions").json()
    assert [r["id"] for r in rows["results"]] == [mine.pk]
    assert till_client.get(f"/api/register-sessions/{theirs.pk}").status_code == 404

    rows = manager_client.get("/api/register-sessions").json()
    assert {r["id"] for r in rows["results"]} == {mine.pk, theirs.pk}
    closed_only = manager_client.get("/api/register-sessions", {"status": "closed"}).json()
    assert [r["id"] for r in closed_only["results"]] == [mine.pk]
    by_cashier = manager_client.get("/api/register-sessions", {"cashier": manager.pk}).json()
    assert [r["id"] for r in by_cashier["results"]] == [theirs.pk]


def test_session_detail_has_summary_only_when_closed(till_client, cashier, manager_client):
    session = session_of(cashier)
    assert till_client.get(f"/api/register-sessions/{session.pk}").json()["summary"] is None
    close(till_client, session, "50000")
    detail = manager_client.get(f"/api/register-sessions/{session.pk}").json()
    assert detail["summary"]["expected_cash"] == "50000.00"
    assert detail["summary"]["counted_cash"] == "50000.00"


def test_session_history_bad_date_range_is_400(till_client):
    resp = till_client.get(
        "/api/register-sessions", {"date_from": "2026-12-08", "date_to": "2026-12-01"}
    )
    assert resp.status_code == 400


@pytest.mark.parametrize(
    "extra",
    [
        {},  # no variance given
        {
            "variance": {"session": 1, "counted_cash": "1", "note": "x"},
            "void": {"sale": 1, "reason": "x"},
        },
    ],
)
def test_variance_approval_request_names_only_the_variance(till_client, manager, extra):
    resp = till_client.post(
        "/api/approvals",
        {"approver": manager.pk, "pin": PIN, "action": "register_variance", **extra},
        format="json",
    )
    assert resp.status_code == 400


def test_void_approval_cannot_carry_a_variance(till_client, manager):
    resp = till_client.post(
        "/api/approvals",
        {
            "approver": manager.pk,
            "pin": PIN,
            "action": "void_sale",
            "void": {"sale": 1, "reason": "x"},
            "variance": {"session": 1, "counted_cash": "1", "note": "x"},
        },
        format="json",
    )
    assert resp.status_code == 400


def test_variance_approval_fails_if_expected_cash_changes_after_it(
    till_client, cashier, manager, stocked
):
    """The manager approved a shortfall against the expected cash they saw. A sale rung
    up afterwards (cash pocketed) must not ride on that approval."""
    session = session_of(cashier)
    token = approve_variance(till_client, manager, session, "48000", "Short")
    sell(till_client, (stocked(retail_price=Decimal("50000")), "1"), tendered="50000")
    resp = close(till_client, session, "48000", "Short", token)
    assert resp.status_code == 403 and resp.json()["code"] == "approval_invalid"
    assert session_of(cashier).pk == session.pk
    assert Approval.objects.get().used_at is None


def test_variance_approval_only_for_your_open_session(till_client, cashier, manager, make_user):
    other = make_user("cashier")
    seller(other, "TILL3")
    for session in (session_of(other), None):
        target = session.pk if session else 999999
        resp = till_client.post(
            "/api/approvals",
            {
                "approver": manager.pk,
                "pin": PIN,
                "action": "register_variance",
                "variance": {"session": target, "counted_cash": "1", "note": "x"},
            },
            format="json",
        )
        assert resp.status_code == 400
    assert not Approval.objects.exists()


def test_needs_approval_is_about_the_sessions_cashier_not_the_viewer(
    till_client, cashier, manager_client
):
    r = x_report(manager_client, session_of(cashier), counted="40000").json()
    assert r["needs_note"] is True and r["needs_approval"] is True

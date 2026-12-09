"""Reports and dashboard (M14) on a fixed seeded day, 09/12/2026 (EAT).

Sales seeded by `day`:
- 08/12 20:00 EAT, cashier: 2 × A (1,000 each), cash.
- 09/12 01:30 EAT (22:30 UTC on 08/12), cashier: 1 × A, cash.
- 09/12 10:00, manager: 3 × A with a 100 line discount, 2 × B (2,500 each, zero-rated),
  and a 200 sale discount; total 7,700, paid 5,000 cash and 2,700 mobile money.
- 09/12 11:00, manager: 1 × B, cash, voided at 11:05.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Product
from apps.core.dates import EAT
from apps.sales.tests.conftest import body, pay, seller

pytestmark = pytest.mark.django_db

DAY = "2026-12-09"
EVE = "2026-12-08"


def at(monkeypatch: pytest.MonkeyPatch, day: int, hour: int, minute: int = 0) -> None:
    """Pretend it is now `hour`:`minute` EAT on `day` December 2026."""
    when = dt.datetime(2026, 12, day, hour, minute, tzinfo=EAT)
    monkeypatch.setattr(timezone, "now", lambda: when)


def sold(resp: Any) -> int:
    assert resp.status_code == 201, resp.content
    return int(resp.json()["id"])


@pytest.fixture
def people(make_user) -> dict[str, User]:
    return {
        "cashier": make_user("cashier"),
        "manager": make_user("manager"),
        "keeper": make_user("stock_keeper"),
    }


@pytest.fixture
def day(monkeypatch, owner, people, stocked) -> dict[str, Any]:
    """Seed the sales above. Leaves the clock at 09/12 12:00 EAT."""
    a: Product = stocked(qty="100", retail_price=Decimal("1000"), min_stock=Decimal("500"))
    b: Product = stocked(qty="100", retail_price=Decimal("2500"), tax_category="zero_rated")
    cashier, manager = people["cashier"], people["manager"]

    at(monkeypatch, 8, 20)
    till = seller(cashier)
    sold(pay(till, body((a, "2"))))

    at(monkeypatch, 9, 1, 30)
    first = sold(pay(login_client(cashier), body((a, "1"))))
    assert dt.datetime(2026, 12, 8, 22, 30, tzinfo=dt.UTC) == timezone.now()

    at(monkeypatch, 9, 10)
    boss = seller(manager, "TILL2")
    sale = {
        "idempotency_key": "6f1c4b0e-1d7a-4c55-9d43-0a6c1f6f7a01",
        "lines": [
            {
                "product": a.pk,
                "qty": "3",
                "discount": {"kind": "amount", "value": "100", "reason": "Dented"},
            },
            {"product": b.pk, "qty": "2"},
        ],
        "sale_discount": {"kind": "amount", "value": "200", "reason": "Regular"},
        "payments": [
            {"method": "cash", "tendered": "5000"},
            {"method": "mobile_money", "tendered": "2700", "reference": "MP1"},
        ],
        "expected_total": "7700.00",
    }
    big = sold(boss.post("/api/sales/checkout", sale, format="json"))

    at(monkeypatch, 9, 11)
    boss = login_client(manager)  # signed out after 30 idle minutes
    gone = sold(pay(boss, body((b, "1"))))
    at(monkeypatch, 9, 11, 5)
    resp = boss.post(f"/api/sales/{gone}/void", {"reason": "Wrong item"}, format="json")
    assert resp.status_code == 200, resp.content

    at(monkeypatch, 9, 12)
    return {"a": a, "b": b, "first": first, "big": big, "gone": gone}


@pytest.fixture
def reports(people) -> APIClient:
    return login_client(people["manager"])


def get(c: APIClient, url: str, **params: Any) -> Any:
    resp = c.get(url, params)
    assert resp.status_code == 200, resp.content
    return resp.json()


def daily(c: APIClient, **params: Any) -> dict[str, Any]:
    out: dict[str, Any] = get(c, "/api/reports/daily-sales", **params)
    return out


def detail_rows(c: APIClient, **params: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every row of the sales detail, page by page, and its totals."""
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = get(c, "/api/reports/sales-detail", limit=2, offset=offset, **params)
        rows += page["results"]
        if page["next"] is None:
            return rows, page["totals"]
        offset += 2


ZERO_TOTALS = {
    "sale_count": 0,
    "void_count": 0,
    "transaction_count": 0,
    "gross": "0.00",
    "discounts": "0.00",
    "voids": "0.00",
    "net": "0.00",
    "vat": "0.00",
}


# Report definitions


def test_daily_summary_of_the_seeded_day(day, reports):
    out = daily(reports, date_from=DAY, date_to=DAY)
    assert out["totals"] == {
        "sale_count": 3,
        "void_count": 1,
        "transaction_count": 2,
        "gross": "11500.00",  # 1,000 + 8,000 + 2,500, before discounts and voids
        "discounts": "300.00",
        "voids": "2500.00",
        "net": "8700.00",  # 1,000 + 7,700
        # 15% out of 1,000 and of A's 2,827 after discounts; B is zero-rated.
        "vat": "499.17",
    }
    assert out["days"] == [{"date": DAY, **out["totals"]}]


def test_net_is_gross_less_discounts_and_voids(day, reports):
    t = daily(reports, date_from=EVE, date_to=DAY)["totals"]
    assert Decimal(t["net"]) == Decimal(t["gross"]) - Decimal(t["discounts"]) - Decimal(t["voids"])


def test_a_sale_at_0130_eat_counts_on_that_eat_day(day, reports):
    """22:30 UTC on 08/12 is 01:30 EAT on 09/12."""
    out = daily(reports, date_from=EVE, date_to=DAY)
    by_day = {d["date"]: d for d in out["days"]}
    assert by_day[EVE]["sale_count"] == 1
    assert by_day[EVE]["gross"] == "2000.00"
    assert by_day[DAY]["sale_count"] == 3
    first = [
        r for r in detail_rows(reports, date_from=DAY, date_to=DAY)[0] if r["id"] == day["first"]
    ]
    assert len(first) == 1


def test_filtered_by_cashier(day, reports, people):
    out = daily(reports, date_from=EVE, date_to=DAY, cashier=people["cashier"].pk)
    assert [d["gross"] for d in out["days"]] == ["2000.00", "1000.00"]
    assert out["totals"]["net"] == "3000.00"
    rows, _ = detail_rows(reports, date_from=EVE, date_to=DAY, cashier=people["cashier"].pk)
    assert {r["cashier"] for r in rows} == {people["cashier"].pk}


def test_voided_sale_is_listed_as_voided_and_left_out_of_net(day, reports):
    rows, totals = detail_rows(reports, date_from=DAY, date_to=DAY)
    gone = next(r for r in rows if r["id"] == day["gone"])
    assert gone["status"] == "voided"
    assert gone["gross"] == gone["total"] == "2500.00"
    assert gone["net"] == "0.00"
    assert totals["net"] == "8700.00"


def test_sales_detail_is_oldest_first(day, reports):
    rows, _ = detail_rows(reports, date_from=EVE, date_to=DAY)
    assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)
    assert len(rows) == 4


def test_payment_summary(day, reports):
    rows = get(reports, "/api/reports/payments", date_from=DAY, date_to=DAY)
    by_method = {r["method"]: r for r in rows}
    assert by_method["cash"] == {
        "method": "cash",
        "name": by_method["cash"]["name"],
        "sale_count": 3,
        "received": "8500.00",  # 1,000 + 5,000 + 2,500; change is not received
        "reversed": "2500.00",
        "net": "6000.00",
    }
    assert by_method["mobile_money"]["net"] == "2700.00"
    assert sum(Decimal(r["net"]) for r in rows) == Decimal("8700.00")


def test_default_range_is_today(day, reports):
    assert daily(reports)["days"] == daily(reports, date_from=DAY, date_to=DAY)["days"]


# Consistency


@pytest.mark.parametrize(
    "filters",
    [
        {"date_from": DAY, "date_to": DAY},
        {"date_from": EVE, "date_to": DAY},
        {"date_from": EVE, "date_to": EVE},
        {"date_from": EVE, "date_to": DAY, "cashier": "cashier"},
        {"date_from": DAY, "date_to": DAY, "cashier": "manager"},
    ],
)
def test_daily_summary_equals_the_sum_of_the_sales_detail(day, reports, people, filters):
    if "cashier" in filters:
        filters = {**filters, "cashier": people[filters["cashier"]].pk}
    summary = daily(reports, **filters)
    rows, totals = detail_rows(reports, **filters)
    assert totals == summary["totals"]

    def total(field: str) -> str:
        return str(sum((Decimal(r[field]) for r in rows), Decimal("0.00")))

    t = summary["totals"]
    assert t["sale_count"] == len(rows)
    assert t["void_count"] == sum(r["status"] == "voided" for r in rows)
    assert t["gross"] == total("gross")
    assert t["discounts"] == total("discount")
    assert t["net"] == total("net")
    assert t["vat"] == str(
        sum((Decimal(r["vat"]) for r in rows if r["status"] == "completed"), Decimal("0.00"))
    )
    by_day: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        on = dt.datetime.fromisoformat(r["created_at"]).astimezone(EAT).date().isoformat()
        by_day.setdefault(on, {"gross": Decimal(0), "net": Decimal(0)})
        by_day[on]["gross"] += Decimal(r["gross"])
        by_day[on]["net"] += Decimal(r["net"])
    for d in summary["days"]:
        expected = by_day.get(d["date"], {"gross": Decimal(0), "net": Decimal(0)})
        assert Decimal(d["gross"]) == expected["gross"]
        assert Decimal(d["net"]) == expected["net"]
    payments = get(reports, "/api/reports/payments", **filters)
    assert sum(Decimal(r["net"]) for r in payments) == Decimal(t["net"])


def test_dashboard_equals_the_daily_summary_for_today(day, reports):
    dash = get(reports, "/api/reports/dashboard")
    assert dash["date"] == DAY
    assert dash["totals"] == daily(reports, date_from=DAY, date_to=DAY)["totals"]
    assert dash["payment_mix"] == get(reports, "/api/reports/payments", date_from=DAY, date_to=DAY)


# Dashboard


def test_dashboard_top_products_and_low_stock(day, reports):
    dash = get(reports, "/api/reports/dashboard")
    a, b = day["a"], day["b"]
    # A: 1 + 3 sold, 1,000 + 2,900 − 73 sale-discount share. B: 2 sold (the voided one
    # is left out), 5,000 − 127.
    assert [(r["product"], r["qty"], r["value"]) for r in dash["top_by_qty"]] == [
        (a.pk, "4.000", "3827.00"),
        (b.pk, "2.000", "4873.00"),
    ]
    assert [r["product"] for r in dash["top_by_value"]] == [b.pk, a.pk]
    assert dash["top_by_qty"][0]["sku"] == a.sku
    assert dash["low_stock_count"] == 1  # A: 96 left, minimum 500


def test_top_products_show_what_the_receipt_said(day, reports):
    a = day["a"]
    old_name = a.name
    Product.objects.filter(pk=a.pk).update(name="Renamed", sku="NEW-SKU")
    top = get(reports, "/api/reports/dashboard")["top_by_qty"][0]
    assert (top["name"], top["sku"]) == (old_name, a.sku)


def test_dashboard_lists_at_most_ten_products(monkeypatch, people, stocked):
    at(monkeypatch, 9, 10)
    products = [stocked(qty="50") for _ in range(12)]
    till = seller(people["manager"])
    sold(pay(till, body(*((p, str(i + 1)) for i, p in enumerate(products)))))
    dash = get(login_client(people["manager"]), "/api/reports/dashboard")
    assert len(dash["top_by_qty"]) == len(dash["top_by_value"]) == 10
    assert dash["top_by_qty"][0]["product"] == products[-1].pk
    assert dash["top_by_qty"][0]["qty"] == "12.000"


def test_dashboard_with_no_sales_shows_zeros(monkeypatch, reports):
    at(monkeypatch, 9, 8)
    dash = get(reports, "/api/reports/dashboard")
    assert dash["totals"] == ZERO_TOTALS
    assert dash["top_by_qty"] == dash["top_by_value"] == []
    assert all(r["net"] == "0.00" for r in dash["payment_mix"])
    assert dash["low_stock_count"] == 0


# Empty ranges and validation


def test_a_range_without_sales_returns_zeros(day, reports):
    out = daily(reports, date_from="2026-11-01", date_to="2026-11-03")
    assert out["totals"] == ZERO_TOTALS
    assert [d["date"] for d in out["days"]] == ["2026-11-01", "2026-11-02", "2026-11-03"]
    assert all({k: v for k, v in d.items() if k != "date"} == ZERO_TOTALS for d in out["days"])
    rows, totals = detail_rows(reports, date_from="2026-11-01", date_to="2026-11-03")
    assert rows == [] and totals == ZERO_TOTALS
    payments = get(reports, "/api/reports/payments", date_from="2026-11-01", date_to="2026-11-01")
    assert all(r["received"] == r["reversed"] == r["net"] == "0.00" for r in payments)


@pytest.mark.parametrize(
    "params",
    [
        {"date_from": DAY, "date_to": EVE},
        {"date_from": "2025-01-01", "date_to": "2026-12-09"},
        {"date_from": "09/12/2026"},
        {"cashier": "0"},
    ],
)
@pytest.mark.parametrize(
    "url", ["/api/reports/daily-sales", "/api/reports/sales-detail", "/api/reports/payments"]
)
def test_bad_filters_are_refused(reports, url, params):
    assert reports.get(url, params).status_code == 400


# Access


@pytest.mark.parametrize("role", ["cashier", "keeper"])
@pytest.mark.parametrize(
    "url",
    [
        "/api/reports/dashboard",
        "/api/reports/daily-sales",
        "/api/reports/sales-detail",
        "/api/reports/payments",
    ],
)
def test_cashiers_and_stock_keepers_see_no_financial_reports(people, role, url):
    assert login_client(people[role]).get(url).status_code == 403


def test_owner_sees_reports(owner_client):
    assert owner_client.get("/api/reports/dashboard").status_code == 200

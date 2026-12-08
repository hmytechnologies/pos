import datetime as dt
import threading
from collections.abc import Callable
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Product, Unit
from apps.core.dates import EAT
from apps.inventory.models import StockBalance, StockMovement
from apps.store.models import Branch, Store

# Real Postgres, real threads. A transactional test flushes the migration-seeded rows, so
# `seeded` recreates the few these tests need. pytest-django runs transactional tests last.
concurrent = pytest.mark.django_db(transaction=True)


@pytest.fixture
def seeded(transactional_db: None) -> None:
    Unit.objects.get_or_create(code="piece")
    store = Store.load()
    Branch.objects.get_or_create(code="MAIN", defaults={"store": store, "name": "Main branch"})


def race(user: User, call: Callable[[APIClient], int], n: int = 2) -> list[int]:
    barrier = threading.Barrier(n, timeout=10)  # a thread failing early must not hang CI
    out: list[int] = []

    def work() -> None:
        try:
            c = login_client(user)
            barrier.wait()
            out.append(call(c))
        finally:
            connection.close()

    threads = [threading.Thread(target=work) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(out)


@concurrent
def test_two_simultaneous_opening_stocks_write_exactly_one(seeded: None, owner: User, make_product):
    p: Product = make_product()
    # With the balance row already there, get_or_create no longer blocks on the unique
    # index, so only the explicit balance lock keeps the second opening out.
    StockBalance.objects.create(product=p, branch=Branch.objects.get(code="MAIN"))
    codes = race(
        owner,
        lambda c: (
            c.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "50"}).status_code
        ),
    )
    assert codes == [201, 400]
    assert StockBalance.objects.get(product=p).qty == 50
    m = StockMovement.objects.get()
    assert (m.type, m.qty_before, m.qty_after) == ("opening", Decimal(0), Decimal(50))


@concurrent
def test_two_simultaneous_confirms_raise_stock_once(seeded: None, owner: User, make_product):
    p: Product = make_product()
    rid = (
        login_client(owner)
        .post(
            "/api/inventory/receipts",
            {"supplier_name": "S", "lines": [{"product": p.pk, "qty": "10", "unit_cost": "5"}]},
            format="json",
        )
        .json()["id"]
    )
    codes = race(owner, lambda c: c.post(f"/api/inventory/receipts/{rid}/confirm").status_code)
    assert codes == [200, 409]
    assert StockBalance.objects.get(product=p).qty == Decimal(10)
    assert StockMovement.objects.filter(type="receipt").count() == 1


@pytest.mark.django_db
def test_movement_date_filter_uses_eat_days(owner_client: APIClient, make_product, monkeypatch):
    """00:30 EAT on 08/12 is 21:30 UTC on 07/12; it belongs to the EAT day 08/12."""
    p = make_product()
    at = dt.datetime(2026, 12, 7, 21, 30, tzinfo=dt.UTC)
    assert at.astimezone(EAT).date() == dt.date(2026, 12, 8)
    monkeypatch.setattr(timezone, "now", lambda: at)
    # auto_now_add reads timezone.now() on the field, so patch the field's source too.
    monkeypatch.setattr("django.db.models.fields.timezone.now", lambda: at)
    owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "1"})
    assert StockMovement.objects.get().created_at == at

    def count(day: str) -> int:
        resp = owner_client.get("/api/inventory/movements", {"date_from": day, "date_to": day})
        count: int = resp.json()["count"]
        return count

    assert count("2026-12-08") == 1
    assert count("2026-12-07") == 0


@pytest.mark.django_db
def test_movement_model_refuses_save_and_delete_of_existing_rows(
    owner_client: APIClient, make_product
):
    p = make_product()
    owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "1"})
    m = StockMovement.objects.get()
    with pytest.raises(RuntimeError):
        m.save()
    with pytest.raises(RuntimeError):
        m.delete()

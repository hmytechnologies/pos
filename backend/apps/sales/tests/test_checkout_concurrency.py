"""Two tills selling at once, on real Postgres with real threads (D5).

A transactional test flushes the migration-seeded rows, so `seeded` recreates the ones
checkout needs. pytest-django runs transactional tests last.
"""

import datetime as dt
import threading
import time
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Product, Unit
from apps.inventory.models import StockBalance
from apps.inventory.services import apply_movement, reconcile
from apps.payments.models import Payment
from apps.registers.models import Register, RegisterSession
from apps.registers.services import close_session, lock_open_session
from apps.sales.models import Sale, SaleCounter, SaleLine, Void
from apps.store.models import Branch, PaymentMethod, Store
from apps.tax.models import TaxRate

from .conftest import body, pay, seller, stock

concurrent = pytest.mark.django_db(transaction=True)

Call = Callable[[APIClient], int]


@pytest.fixture
def seeded(transactional_db: None) -> None:
    Unit.objects.get_or_create(code="piece")
    branch, _ = Branch.objects.get_or_create(
        code="ZNZ1", defaults={"store": Store.load(), "name": "Main branch"}
    )
    PaymentMethod.objects.get_or_create(type="cash", defaults={"name": "Cash"})
    TaxRate.objects.get_or_create(
        jurisdiction="ZNZ",
        category="standard",
        effective_from=dt.date(2020, 1, 1),
        defaults={"rate": Decimal(15)},
    )
    for code in ("TILL1", "TILL2"):
        Register.objects.get_or_create(code=code, defaults={"branch": branch, "name": code})


@pytest.fixture
def two_tills(seeded: None, make_user) -> tuple[User, User]:
    a, b = make_user("cashier"), make_user("cashier")
    seller(a, "TILL1")
    seller(b, "TILL2")
    return a, b


def race(calls: list[tuple[User, Call]]) -> list[int]:
    """Run every call in its own thread and connection, released together."""
    barrier = threading.Barrier(len(calls), timeout=20)  # a thread failing early must not hang CI
    out: list[int] = []
    errors: list[BaseException] = []

    def work(user: User, call: Call) -> None:
        try:
            c = login_client(user)
            barrier.wait()
            out.append(call(c))
        except BaseException as exc:  # a deadlock surfaces here as OperationalError
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=work, args=pair) for pair in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    return sorted(out)


def sell(data: dict[str, Any]) -> Call:
    return lambda c: pay(c, data).status_code


@concurrent
def test_two_tills_selling_the_last_unit_exactly_one_succeeds(two_tills, owner, make_product):
    a, b = two_tills
    p: Product = make_product()
    stock(owner, p, "1")
    codes = race([(a, sell(body((p, "1")))), (b, sell(body((p, "1"))))])
    assert codes == [201, 400]
    assert Sale.objects.count() == 1
    assert StockBalance.objects.get(product=p).qty == 0
    assert SaleCounter.objects.get().last_number == 1


@concurrent
def test_fifty_parallel_sales_get_numbers_one_to_fifty(two_tills, owner, make_product):
    a, b = two_tills
    x: Product = make_product()
    y: Product = make_product()
    stock(owner, x, "1000")
    stock(owner, y, "1000")
    calls: list[tuple[User, Call]] = []
    for i in range(50):
        # Opposite line orders on alternate sales. The counter lock already serialises
        # checkouts; the receipt test below covers balance lock order.
        lines = [(x, "1"), (y, "2")] if i % 2 else [(y, "2"), (x, "1")]
        calls.append((a if i < 25 else b, sell(body(*lines))))

    codes = race(calls)

    assert codes == [201] * 50  # no deadlock, no lost sale
    seqs = sorted(Sale.objects.values_list("seq", flat=True))
    assert seqs == list(range(1, 51))
    numbers = set(Sale.objects.values_list("number", flat=True))
    assert numbers == {f"ZNZ1-{n:06d}" for n in range(1, 51)}
    assert SaleCounter.objects.get().last_number == 50
    assert StockBalance.objects.get(product=x).qty == 950
    assert StockBalance.objects.get(product=y).qty == 900


@concurrent
def test_double_click_pay_makes_one_sale(two_tills, owner, make_product):
    a, _ = two_tills
    p: Product = make_product()
    stock(owner, p, "10")
    data = body((p, "1"))
    codes = race([(a, sell(data)), (a, sell(data))])
    assert codes == [200, 201]
    assert Sale.objects.count() == 1
    assert StockBalance.objects.get(product=p).qty == 9


@concurrent
def test_one_key_raced_from_two_tills_makes_one_sale(two_tills, owner, make_product):
    a, b = two_tills
    p: Product = make_product()
    stock(owner, p, "10")
    key = uuid.uuid4()
    codes = race([(a, sell(body((p, "1"), key=key))), (b, sell(body((p, "1"), key=key)))])
    assert codes == [201, 409]
    assert Sale.objects.count() == 1
    assert SaleCounter.objects.get().last_number == 1


def _wait_for_lock_waiter(timeout: float = 10.0) -> None:
    """Block until another connection to this database is waiting on a row lock."""
    deadline = time.monotonic() + timeout
    with connection.cursor() as cur:
        while time.monotonic() < deadline:
            # pg_locks, not pg_stat_activity: the latter is a snapshot frozen per transaction.
            cur.execute("SELECT count(*) FROM pg_locks WHERE NOT granted")
            if cur.fetchone()[0]:
                return
            time.sleep(0.02)
    raise AssertionError("checkout never waited on the balance lock")


@concurrent
def test_checkout_and_receipt_on_a_new_product_do_not_deadlock(two_tills, owner, make_product):
    """A receipt holds the lower product's balance while checkout wants both. Checkout
    must not create the higher, never-stocked product's balance row before it has the
    lower one, or the receipt then waits on that row: a deadlock (D5)."""
    a, _ = two_tills
    low: Product = make_product()
    high: Product = make_product()  # no balance row yet
    stock(owner, low, "5")
    branch = Branch.objects.get(code="ZNZ1")
    holding = threading.Event()
    errors: list[BaseException] = []

    def receipt() -> None:
        try:
            with transaction.atomic():
                apply_movement(
                    product=low, branch=branch, type="receipt", delta=Decimal(5), user=owner
                )
                holding.set()
                _wait_for_lock_waiter()
                apply_movement(
                    product=high, branch=branch, type="receipt", delta=Decimal(5), user=owner
                )
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    codes: list[int] = []

    def sale() -> None:
        try:
            holding.wait(10)
            codes.append(pay(login_client(a), body((low, "1"), (high, "1"))).status_code)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=receipt), threading.Thread(target=sale)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, (errors, codes)
    assert codes == [201]
    assert StockBalance.objects.get(product=low).qty == 9
    assert StockBalance.objects.get(product=high).qty == 4


@concurrent
def test_committed_sale_never_gains_lines(two_tills, owner, make_product):
    """Real commits: a later transaction cannot add a line to a saved sale (D7)."""
    a, _ = two_tills
    p: Product = make_product()
    stock(owner, p, "5")
    assert pay(login_client(a), body((p, "1"))).status_code == 201
    sale = Sale.objects.get()
    with pytest.raises(IntegrityError, match="while the sale is being saved"):
        SaleLine.objects.create(
            sale=sale,
            line_no=2,
            product=p,
            sku=p.sku,
            name=p.name,
            unit_code="piece",
            allows_fraction=False,
            qty=Decimal(1),
            unit_price=Decimal(1),
            unit_cost=Decimal(1),
            tax_category="standard",
            tax_rate=Decimal(15),
            line_total=Decimal(1),
        )
    assert SaleLine.objects.filter(sale=sale).count() == 1


# --- voids (M10) ---


def void_call(sale_id: int) -> Call:
    return lambda c: (
        c.post(f"/api/sales/{sale_id}/void", {"reason": "Wrong item"}, format="json").status_code
    )


@concurrent
def test_two_managers_voiding_one_sale_exactly_one_succeeds(
    two_tills, owner, make_user, make_product
):
    a, _ = two_tills
    p: Product = make_product()
    stock(owner, p, "5")
    resp = pay(login_client(a), body((p, "2")))
    assert resp.status_code == 201, resp.content
    sale_id = resp.json()["id"]
    m1, m2 = make_user("manager"), make_user("manager")
    seller(m1, "TILL3")
    seller(m2, "TILL4")

    codes = race([(m1, void_call(sale_id)), (m2, void_call(sale_id))])

    assert codes == [200, 409]
    assert Void.objects.count() == 1
    assert Payment.objects.filter(is_reversal=True).count() == 1
    assert StockBalance.objects.get(product=p).qty == 5
    assert reconcile() == []


@concurrent
def test_voids_and_sales_on_the_same_products_do_not_deadlock(
    two_tills, owner, make_user, make_product
):
    a, b = two_tills
    x: Product = make_product()
    y: Product = make_product()
    stock(owner, x, "100")
    stock(owner, y, "100")
    sold = []
    for _ in range(10):
        resp = pay(login_client(a), body((y, "1"), (x, "1")))
        assert resp.status_code == 201, resp.content
        sold.append(resp.json()["id"])
    manager = make_user("manager")
    seller(manager, "TILL3")

    calls: list[tuple[User, Call]] = [(manager, void_call(s)) for s in sold]
    calls += [(b, sell(body((x, "1"), (y, "1")))) for _ in range(10)]
    codes = race(calls)

    assert codes == [200] * 10 + [201] * 10
    assert Sale.objects.filter(status="voided").count() == 10
    assert StockBalance.objects.get(product=x).qty == 90
    assert StockBalance.objects.get(product=y).qty == 90
    assert reconcile() == []


@concurrent
def test_checkout_waiting_on_a_closing_session_sells_nothing(two_tills, owner, make_product):
    """Close holds the session row while it takes the figures. A checkout on that till
    waits for it, then finds the session closed and is refused (D5, FR-055)."""
    a, _ = two_tills
    p: Product = make_product()
    stock(owner, p, "5")
    session = RegisterSession.objects.get(cashier=a, status="open")
    holding = threading.Event()
    errors: list[BaseException] = []
    codes: list[int] = []

    def closer() -> None:
        try:
            with transaction.atomic():
                assert lock_open_session(a) is not None
                holding.set()
                _wait_for_lock_waiter()
                close_session(a, session.pk, Decimal("50000"))
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    def sale() -> None:
        try:
            holding.wait(10)
            codes.append(pay(login_client(a), body((p, "1"))).status_code)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=closer), threading.Thread(target=sale)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, (errors, codes)
    assert codes == [409]
    assert not Sale.objects.exists()
    session.refresh_from_db()
    assert session.status == "closed" and session.expected_cash == Decimal("50000")


@concurrent
def test_sale_insert_racing_a_close_is_rejected_by_the_database(two_tills, owner, make_product):
    """Code that skips the service's session lock still cannot add a sale to a session
    whose close is in flight: the insert trigger waits for the close, then refuses (D7)."""
    a, _ = two_tills
    p: Product = make_product()
    stock(owner, p, "5")
    assert pay(login_client(a), body((p, "1"))).status_code == 201
    session = RegisterSession.objects.get(cashier=a, status="open")
    expected = Decimal("51000")
    holding = threading.Event()
    errors: list[BaseException] = []
    inserted: list[BaseException | None] = []

    def closer() -> None:
        try:
            with transaction.atomic():
                assert lock_open_session(a) is not None
                holding.set()
                _wait_for_lock_waiter()
                close_session(a, session.pk, expected)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    def raw_insert() -> None:
        try:
            holding.wait(10)
            copy = Sale.objects.get()
            copy.pk = None
            copy._state.adding = True
            copy.number, copy.seq, copy.idempotency_key = "ZNZ1-999999", 999999, uuid.uuid4()
            try:
                with transaction.atomic():
                    copy.save()
                inserted.append(None)
            except IntegrityError as exc:
                inserted.append(exc)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=closer), threading.Thread(target=raw_insert)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert len(inserted) == 1 and inserted[0] is not None
    assert "open register session" in str(inserted[0])
    assert Sale.objects.count() == 1

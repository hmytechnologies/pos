import uuid
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import (  # noqa: F401
    UserFactory,
    client,
    login_client,
    make_user,
    owner,
    owner_client,
)
from apps.catalog.models import Product
from apps.inventory.services import record_opening_stock
from apps.inventory.testing import assert_ledger_balanced
from apps.inventory.tests.conftest import cashier_client, make_product  # noqa: F401
from apps.registers.models import Register
from apps.registers.reports import session_report
from apps.registers.services import close_session, current_session, open_session
from apps.sales.pricing import line_total
from apps.store.models import Branch

CHECKOUT = "/api/sales/checkout"


@pytest.fixture(autouse=True)
def ledger_balanced(db: None) -> Iterator[None]:
    """After every test that sells: balance == sum of movements."""
    yield
    assert_ledger_balanced()


def till(code: str = "TILL1") -> Register:
    register, _ = Register.objects.get_or_create(
        code=code, defaults={"branch": Branch.objects.get(code="ZNZ1"), "name": code}
    )
    return register


def seller(user: User, register_code: str = "TILL1") -> APIClient:
    """`user` signed in with an open session on the till."""
    open_session(user, till(register_code).pk, Decimal("50000"))
    return login_client(user)


def close_till(user: User) -> None:
    """Close `user`'s open session, counting exactly the expected cash."""
    session = current_session(user)
    assert session is not None
    close_session(user, session.pk, session_report(session).expected_cash)


def stock(actor: User, product: Product, qty: str) -> None:
    record_opening_stock(actor, product, Decimal(qty))


def body(
    *lines: tuple[Product | int, str],
    tendered: str = "1000000",
    key: uuid.UUID | str | None = None,
    payments: list[dict[str, Any]] | None = None,
    total: str | None = None,
) -> dict[str, Any]:
    """A checkout request. `total` defaults to what the quote would show for these
    products at their current price (unknown product ids count as 0)."""
    if total is None:
        total = str(
            sum(
                (
                    line_total(Decimal(q), p.retail_price)
                    for p, q in lines
                    if isinstance(p, Product)
                ),
                Decimal("0.00"),
            )
        )
    return {
        "idempotency_key": str(key or uuid.uuid4()),
        "lines": [{"product": getattr(p, "pk", p), "qty": q} for p, q in lines],
        "payments": payments
        if payments is not None
        else [{"method": "cash", "tendered": tendered}],
        "expected_total": total,
    }


def pay(c: APIClient, data: dict[str, Any]) -> Any:
    return c.post(CHECKOUT, data, format="json")


@pytest.fixture
def cashier(make_user: UserFactory) -> User:  # noqa: F811
    return make_user("cashier")


@pytest.fixture
def till_client(cashier: User) -> APIClient:
    return seller(cashier)


@pytest.fixture
def stocked(owner: User, make_product: Callable[..., Product]) -> Callable[..., Product]:  # noqa: F811
    """A product with opening stock (default 10)."""

    def make(qty: str = "10", **kwargs: object) -> Product:
        p = make_product(**kwargs)
        stock(owner, p, qty)
        return p

    return make

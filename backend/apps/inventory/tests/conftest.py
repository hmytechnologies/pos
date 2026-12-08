from collections.abc import Callable, Iterator
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import (  # noqa: F401
    UserFactory,
    client,
    login_client,
    make_user,
    owner,
    owner_client,
)
from apps.catalog.models import Product, Unit
from apps.inventory.testing import assert_ledger_balanced


@pytest.fixture(autouse=True)
def ledger_balanced(db: None) -> Iterator[None]:
    """After every stock-changing test: balance == sum of movements."""
    yield
    assert_ledger_balanced()


@pytest.fixture
def keeper_client(make_user: UserFactory) -> APIClient:  # noqa: F811
    return login_client(make_user("stock_keeper"))


@pytest.fixture
def cashier_client(make_user: UserFactory) -> APIClient:  # noqa: F811
    return login_client(make_user("cashier"))


@pytest.fixture
def make_product(db: None) -> Callable[..., Product]:
    counter = iter(range(1, 10_000))

    def make(unit: str = "piece", **kwargs: object) -> Product:
        n = next(counter)
        defaults: dict[str, object] = {
            "sku": f"P{n}",
            "name": f"Product {n}",
            "retail_price": Decimal("1000"),
            "last_cost": Decimal("700"),
            "unit": Unit.objects.get(code=unit),
        }
        defaults.update(kwargs)
        return Product.objects.create(**defaults)

    return make

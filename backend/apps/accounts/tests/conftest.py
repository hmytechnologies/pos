from collections.abc import Callable

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User

PASSWORD = "correct-horse-battery"

UserFactory = Callable[..., User]


@pytest.fixture
def make_user(db: None) -> UserFactory:
    counter = iter(range(1, 10_000))

    def make(role: str = "cashier", **kwargs: object) -> User:
        n = next(counter)
        kwargs.setdefault("username", f"{role}{n}")
        user = User(role=role, **kwargs)
        user.set_password(PASSWORD)
        user.save()
        return user

    return make


@pytest.fixture
def owner(make_user: UserFactory) -> User:
    return make_user("owner", username="boss", phone="+255700000001")


@pytest.fixture
def client() -> APIClient:
    return APIClient()


@pytest.fixture
def owner_client(owner: User) -> APIClient:
    c = APIClient()
    c.force_login(owner)
    return c


def login_client(user: User) -> APIClient:
    c = APIClient()
    c.force_login(user)
    return c

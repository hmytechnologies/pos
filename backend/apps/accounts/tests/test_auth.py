import datetime
import os

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User

from .conftest import PASSWORD, UserFactory, login_client

pytestmark = pytest.mark.django_db


def login(client: APIClient, identifier: str, password: str = PASSWORD):
    return client.post(
        "/api/auth/login", {"identifier": identifier, "password": password}, format="json"
    )


@pytest.mark.parametrize("identifier", ["boss", "BOSS", "+255700000001", "+255 700-000-001"])
def test_owner_signs_in_with_username_or_phone(owner: User, client: APIClient, identifier: str):
    response = login(client, identifier)
    assert response.status_code == 200
    assert response.json()["username"] == "boss"
    assert "manage_users" in response.json()["permissions"]
    assert client.get("/api/auth/me").status_code == 200


def test_wrong_password_gives_invalid_credentials_and_no_session(owner: User, client: APIClient):
    response = login(client, "boss", "nope")
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid credentials"}
    assert Session.objects.count() == 0
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_user_gives_same_error(client: APIClient, db: None):
    assert login(client, "ghost").json() == {"detail": "Invalid credentials"}


def test_deactivated_user_cannot_sign_in(make_user: UserFactory, client: APIClient):
    user = make_user("cashier", is_active=False)
    assert login(client, user.username).status_code == 400


def test_logout_ends_session(owner: User):
    c = APIClient()
    assert login(c, "boss").status_code == 200
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_login_requires_csrf_token(owner: User):
    c = APIClient(enforce_csrf_checks=True)
    response = login(c, "boss")
    assert response.status_code == 403


def test_csrf_flow_allows_login(owner: User):
    c = APIClient(enforce_csrf_checks=True)
    c.get("/api/auth/csrf")
    token = c.cookies["csrftoken"].value
    response = c.post(
        "/api/auth/login",
        {"identifier": "boss", "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 200


def test_post_without_csrf_token_is_403_when_signed_in(owner: User):
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(owner)
    response = c.post("/api/users", {}, format="json")
    assert response.status_code == 403


def test_deactivation_invalidates_existing_session_on_next_request(
    owner: User, make_user: UserFactory
):
    cashier = make_user("cashier")
    c = login_client(cashier)
    assert c.get("/api/auth/me").status_code == 200
    cashier.is_active = False
    cashier.save()
    assert c.get("/api/auth/me").status_code == 401


def test_idle_session_expires_with_401(owner: User):
    c = login_client(owner)
    assert c.get("/api/auth/me").status_code == 200
    Session.objects.update(expire_date=timezone.now() - datetime.timedelta(seconds=1))
    assert c.get("/api/auth/me").status_code == 401


def test_activity_extends_session(owner: User):
    c = login_client(owner)
    Session.objects.update(expire_date=timezone.now() + datetime.timedelta(seconds=60))
    c.get("/api/auth/me")
    remaining = Session.objects.get().expire_date - timezone.now()
    assert remaining > datetime.timedelta(minutes=29)


def test_session_settings():
    assert settings.SESSION_COOKIE_AGE == 1800
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.SESSION_COOKIE_SECURE is (os.environ.get("DJANGO_DEBUG") != "1")


def test_passwords_use_default_hasher(owner: User):
    assert owner.password.startswith("pbkdf2_sha256$")

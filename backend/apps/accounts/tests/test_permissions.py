import pytest
from hypothesis import given
from hypothesis import strategies as st

from apps.accounts.models import User
from apps.accounts.permissions import (
    PERMISSION_CODES,
    ROLE_DEFAULTS,
    Role,
    effective_permissions,
)


def test_every_role_has_defaults_and_only_known_codes():
    assert set(ROLE_DEFAULTS) == {r.value for r in Role}
    for perms in ROLE_DEFAULTS.values():
        assert perms <= set(PERMISSION_CODES)


def test_owner_has_everything_and_cashier_cannot_manage_users():
    assert effective_permissions(User(role="owner")) == set(PERMISSION_CODES)
    assert "manage_users" not in effective_permissions(User(role="cashier"))


def test_grants_add_and_revokes_remove():
    user = User(role="cashier", permission_grants=["void_sale"], permission_revokes=["resume_held"])
    assert effective_permissions(user) == {"void_sale"}


def test_inactive_user_has_nothing():
    assert effective_permissions(User(role="owner", is_active=False)) == frozenset()


codes = st.lists(st.sampled_from(PERMISSION_CODES), unique=True)


@given(role=st.sampled_from([r.value for r in Role]), grants=codes, revokes=codes)
def test_resolver_formula(role: str, grants: list[str], revokes: list[str]):
    user = User(role=role, permission_grants=grants, permission_revokes=revokes)
    expected = (set(ROLE_DEFAULTS[role]) | set(grants)) - set(revokes)
    assert effective_permissions(user) == expected


@pytest.mark.django_db
def test_revoke_wins_over_role_default_via_api(make_user, owner_client):
    from .conftest import login_client

    manager = make_user("manager", permission_revokes=["view_reports"])
    me = login_client(manager).get("/api/auth/me").json()
    assert "view_reports" not in me["permissions"]
    assert "void_sale" in me["permissions"]

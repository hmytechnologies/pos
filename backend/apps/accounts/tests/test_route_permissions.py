"""Every API route must declare a permission, and it must be the expected one."""

from collections.abc import Iterator

import pytest
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny

from apps.accounts.drf_permissions import Public, SignedIn, Undeclared

PUBLIC = "public"
SIGNED_IN = "signed_in"

# route name -> "public" | "signed_in" | required permission code.
# Add every new endpoint here; test_every_route_is_listed fails otherwise.
EXPECTED: dict[str, str] = {
    "health": PUBLIC,
    "schema": PUBLIC,
    "docs": PUBLIC,
    "auth-csrf": PUBLIC,
    "auth-login": PUBLIC,
    "auth-logout": SIGNED_IN,
    "auth-me": SIGNED_IN,
    "user-list": "manage_users",
    "user-detail": "manage_users",
    "user-deactivate": "manage_users",
    "user-activate": "manage_users",
    "user-reset-password": "manage_users",
    "store-profile": "manage_settings",
    "store-settings": "manage_settings",
    "payment-method-list": "manage_settings",
    "payment-method-detail": "manage_settings",
    "tax-rate-list": "manage_settings",
    "tax-fiscal-code-list": "manage_settings",
    "unit-list": "manage_products",
    "category-list": "manage_products",
    "category-detail": "manage_products",
    "product-list": "manage_products",
    "product-search": SIGNED_IN,
    "product-detail": "manage_products",
    "product-price-history": "manage_products",
    "stock-on-hand": "receive_stock",
    "stock-movement-list": "receive_stock",
    "opening-stock": "receive_stock",
    "receipt-list": "receive_stock",
    "receipt-detail": "receive_stock",
    "receipt-confirm": "receive_stock",
}


def _walk(patterns: list[URLPattern | URLResolver], prefix: str = "") -> Iterator[URLPattern]:
    for p in patterns:
        path = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, path)
        elif path.startswith("api/"):  # the Django admin has its own auth
            yield p


def api_routes() -> dict[str, URLPattern]:
    patterns = list(_walk(get_resolver().url_patterns))
    assert all(p.name for p in patterns), "every api route needs a name"
    return {str(p.name): p for p in patterns}


def _declared(pattern: URLPattern) -> str:
    cls = getattr(pattern.callback, "cls")  # noqa: B009
    classes = cls.permission_classes
    assert len(classes) == 1, "declare exactly one permission class"
    perm = classes[0]
    assert perm is not Undeclared, "permission not declared"
    if perm is AllowAny or perm is Public:
        return PUBLIC
    if perm is SignedIn:
        return SIGNED_IN
    return str(perm.code)


def test_every_route_is_listed():
    assert set(api_routes()) == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_route_declares_expected_permission(name: str):
    assert _declared(api_routes()[name]) == EXPECTED[name]

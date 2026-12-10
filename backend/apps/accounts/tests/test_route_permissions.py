"""Every API route must declare a permission, and it must be the expected one."""

from collections.abc import Iterator

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient

from apps.accounts.drf_permissions import Public, SignedIn, Undeclared
from apps.accounts.models import User
from apps.accounts.permissions import PERMISSION_CODES

PUBLIC = "public"
SIGNED_IN = "signed_in"


def writes(code: str) -> str:
    """Any signed-in user may read; writing needs `code`."""
    return f"{SIGNED_IN} reads, {code} writes"


# route name -> "public" | "signed_in" | required permission code | writes(code).
# Add every new endpoint here; test_every_route_is_listed fails otherwise.
EXPECTED: dict[str, str] = {
    "health": PUBLIC,
    "schema": PUBLIC,
    "docs": PUBLIC,
    "auth-csrf": PUBLIC,
    "auth-login": PUBLIC,
    "auth-logout": SIGNED_IN,
    "auth-me": SIGNED_IN,
    "auth-pin": "approve",
    "approval-create": SIGNED_IN,
    "approver-list": SIGNED_IN,
    "user-list": "manage_users",
    "user-detail": "manage_users",
    "user-deactivate": "manage_users",
    "user-activate": "manage_users",
    "user-reset-password": "manage_users",
    "user-reset-pin": "manage_users",
    "store-profile": "manage_settings",
    "store-settings": "manage_settings",
    "payment-method-list": SIGNED_IN,
    "payment-method-detail": "manage_settings",
    "tax-rate-list": "manage_settings",
    "tax-rate-detail": "manage_settings",
    "tax-fiscal-code-list": "manage_settings",
    "unit-list": "manage_products",
    "category-list": writes("manage_products"),
    "category-detail": "manage_products",
    "product-list": "manage_products",
    "product-search": SIGNED_IN,
    "product-by-barcode": SIGNED_IN,
    "product-detail": "manage_products",
    "product-price-history": "manage_products",
    "product-image": "manage_products",
    "product-import-template": "manage_products",
    "product-import-columns": "manage_products",
    "product-import-preview": "manage_products",
    "product-import-confirm": "manage_products",
    "stock-on-hand": "receive_stock",
    "stock-movement-list": "receive_stock",
    "low-stock": "receive_stock",
    "stock-adjustment-list": "receive_stock",
    "opening-stock": "receive_stock",
    "receipt-list": "receive_stock",
    "receipt-detail": "receive_stock",
    "receipt-confirm": "receive_stock",
    "register-list": SIGNED_IN,
    "register-session-list": SIGNED_IN,
    "register-session-cashiers": SIGNED_IN,
    "register-session-current": SIGNED_IN,
    "register-session-detail": SIGNED_IN,
    "register-session-x-report": SIGNED_IN,
    "register-session-close": SIGNED_IN,
    "cart-quote": SIGNED_IN,
    "held-cart-list": SIGNED_IN,
    "held-cart-detail": "approve",
    "held-cart-resume": SIGNED_IN,
    "sale-list": SIGNED_IN,
    "sale-cashiers": SIGNED_IN,
    "sale-checkout": SIGNED_IN,
    "sale-detail": SIGNED_IN,
    "sale-void": SIGNED_IN,
    "sale-receipt": SIGNED_IN,
    "sale-receipt-reprint": SIGNED_IN,
    "report-dashboard": "view_reports",
    "report-daily-sales": "view_reports",
    "report-sales-detail": "view_reports",
    "report-payments": "view_reports",
    "setup-checklist": "manage_settings",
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
    names = [str(p.name) for p in patterns]
    assert all(p.name for p in patterns), "every api route needs a name"
    assert len(names) == len(set(names)), "api route names must be unique"
    return dict(zip(names, patterns, strict=True))


def _declared(pattern: URLPattern) -> str:
    callback = pattern.callback
    cls = getattr(callback, "cls")  # noqa: B009
    # as_view(permission_classes=...) overrides the class attribute per route.
    initkwargs = getattr(callback, "initkwargs", {})
    view = cls(**initkwargs)
    perms = view.get_permissions()
    assert len(perms) == 1, "declare exactly one permission class"
    perm = type(perms[0])
    assert perm is not Undeclared, "permission not declared"
    if perm is AllowAny or perm is Public:
        return PUBLIC
    if perm is SignedIn:
        return SIGNED_IN
    if getattr(perm, "reads_signed_in", False):
        return writes(str(perm.code))
    return str(perm.code)


def test_every_route_is_listed():
    assert set(api_routes()) == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_route_declares_expected_permission(name: str):
    assert _declared(api_routes()[name]) == EXPECTED[name]


def _calls(name: str) -> list[tuple[str, str]]:
    """(method, url) for every handler the route's view implements."""
    pattern = api_routes()[name]
    cls = getattr(pattern.callback, "cls")  # noqa: B009
    kwargs = {k: 1 for k in pattern.pattern.regex.groupindex}
    url = reverse(name, kwargs=kwargs)
    methods = [m for m in ("get", "post", "put", "patch", "delete") if hasattr(cls, m)]
    return [(m, url) for m in methods]


GUARDED = sorted(n for n, p in EXPECTED.items() if p != PUBLIC)


@pytest.mark.django_db
@pytest.mark.parametrize("name", GUARDED)
def test_route_refuses_anonymous_requests(name: str):
    c = APIClient()
    for method, url in _calls(name):
        assert getattr(c, method)(url).status_code == 401, f"{method.upper()} {url}"


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(n for n in GUARDED if EXPECTED[n] != SIGNED_IN))
def test_route_refuses_user_without_the_permission(name: str):
    user = User(username="nobody", role="cashier", permission_revokes=list(PERMISSION_CODES))
    user.set_password("x")
    user.save()
    c = APIClient()
    c.force_login(user)
    for method, url in _calls(name):
        expected = 200 if method == "get" and EXPECTED[name].endswith(" writes") else 403
        assert getattr(c, method)(url).status_code == expected, f"{method.upper()} {url}"

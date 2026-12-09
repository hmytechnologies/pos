"""The owner's pre-live checklist (M14)."""

import datetime as dt

import pytest

from apps.accounts.tests.conftest import login_client
from apps.registers.models import Register
from apps.store.models import PaymentMethod, Store
from apps.tax.models import TaxRate

pytestmark = pytest.mark.django_db

URL = "/api/setup-checklist"


def checklist(c) -> dict:
    resp = c.get(URL)
    assert resp.status_code == 200, resp.content
    out: dict = resp.json()
    return out


def missing(c) -> dict[str, list[str]]:
    return {i["key"]: i["missing"] for i in checklist(c)["items"] if not i["done"]}


def test_fresh_install_lists_what_is_missing(owner_client):
    out = checklist(owner_client)
    assert [i["key"] for i in out["items"]] == [
        "store_profile",
        "tax_rates",
        "payment_methods",
        "products",
        "users",
        "registers",
    ]
    assert out["ready"] is False
    # Tax rates, payment methods and one till are seeded.
    assert missing(owner_client) == {
        "store_profile": ["Legal name", "Address", "Phone", "TIN"],
        "products": ["At least one active product"],
        "users": ["At least one active user besides the owner"],
    }


def test_ready_once_every_step_is_done(owner_client, make_user, make_product):
    store = Store.load()
    store.legal_name, store.address, store.phone, store.tin = (
        "Duka Ltd",
        "Stone Town",
        "0777",
        "123456789",
    )
    store.save()
    make_product()
    make_user("cashier")
    out = checklist(owner_client)
    assert out["ready"] is True
    assert all(i["done"] and i["missing"] == [] for i in out["items"])


def test_vat_registered_store_needs_a_vrn(owner_client):
    store = Store.load()
    store.vat_registered = True
    store.save()
    assert "VRN" in missing(owner_client)["store_profile"]


def test_inactive_things_do_not_count(owner_client, make_user, make_product):
    make_product(is_active=False)
    make_user("cashier", is_active=False)
    Register.objects.update(is_active=False)
    PaymentMethod.objects.update(is_active=False)
    assert {"payment_methods", "products", "users", "registers"} <= set(missing(owner_client))


def test_a_category_without_a_rate_in_effect_is_missing(owner_client):
    jurisdiction = Store.load().jurisdiction
    TaxRate.objects.filter(jurisdiction=jurisdiction, category="special").update(
        effective_from=dt.date(2099, 1, 1)
    )
    assert missing(owner_client)["tax_rates"] == ["Special rate in effect today"]


@pytest.mark.parametrize("role", ["manager", "cashier", "stock_keeper"])
def test_only_the_owner_sees_the_checklist(make_user, role):
    assert login_client(make_user(role)).get(URL).status_code == 403

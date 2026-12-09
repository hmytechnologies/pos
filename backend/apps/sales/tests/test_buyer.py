"""Optional buyer details on a sale (M10, FR-036, NFR-009)."""

import uuid
from typing import Any

import pytest

from apps.fiscal.models import FiscalSubmission
from apps.sales.models import Sale

from .conftest import body, pay

pytestmark = pytest.mark.django_db

BUYER = {
    "buyer_name": "  Acme Traders Ltd ",
    "buyer_id_type": "tin",
    "buyer_id_number": " 123456789 ",
}


def with_buyer(data: dict[str, Any], **buyer: str) -> dict[str, Any]:
    return {**data, **buyer}


def test_buyer_details_are_saved_and_shown(till_client, stocked):
    resp = pay(till_client, with_buyer(body((stocked(), "1")), **BUYER))

    assert resp.status_code == 201, resp.content
    out = resp.json()
    stored = ("Acme Traders Ltd", "tin", "123456789")
    assert (out["buyer_name"], out["buyer_id_type"], out["buyer_id_number"]) == stored
    sale = Sale.objects.get()
    assert (sale.buyer_name, sale.buyer_id_type, sale.buyer_id_number) == stored
    receipt = till_client.get(f"/api/sales/{sale.pk}/receipt").json()
    assert (receipt["buyer_name"], receipt["buyer_id_type"], receipt["buyer_id_number"]) == stored
    assert FiscalSubmission.objects.get().payload["buyer"] == {
        "name": "Acme Traders Ltd",
        "id_type": "tin",
        "id_number": "123456789",
    }
    detail = till_client.get(f"/api/sales/{sale.pk}").json()
    assert detail["buyer_name"] == "Acme Traders Ltd"


def test_buyer_details_are_optional(till_client, stocked):
    p = stocked()
    resp = pay(till_client, body((p, "1")))
    assert resp.status_code == 201
    assert (resp.json()["buyer_name"], resp.json()["buyer_id_type"]) == ("", "")
    assert pay(till_client, with_buyer(body((p, "1")), buyer_name="Asha")).status_code == 201
    vrn = with_buyer(body((p, "1")), buyer_id_type="vrn", buyer_id_number="40-012345-A")
    assert pay(till_client, vrn).status_code == 201


@pytest.mark.parametrize(
    ("buyer", "field"),
    [
        ({"buyer_id_number": "123456789"}, "buyer_id_type"),
        ({"buyer_id_type": "tin"}, "buyer_id_number"),
        ({"buyer_id_type": "tin", "buyer_id_number": "   "}, "buyer_id_number"),
        ({"buyer_id_type": "loyalty_card", "buyer_id_number": "1"}, "buyer_id_type"),
        ({"buyer_name": "x" * 201}, "buyer_name"),
    ],
)
def test_bad_buyer_details_are_refused(till_client, stocked, buyer, field):
    resp = pay(till_client, with_buyer(body((stocked(), "1")), **buyer))
    assert resp.status_code == 400
    assert field in resp.json()
    assert not Sale.objects.exists()


def test_buyer_details_are_part_of_the_idempotent_request(till_client, stocked):
    data = with_buyer(body((stocked(), "1"), key=uuid.uuid4()), **BUYER)
    assert pay(till_client, data).status_code == 201
    assert pay(till_client, data).status_code == 200  # a retry
    changed = with_buyer(data, buyer_name="Someone else")
    assert pay(till_client, changed).status_code == 409
    assert Sale.objects.count() == 1

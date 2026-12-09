import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.store.models import AuditLog, FiscalProviderConfig, PaymentMethod, Setting, Store

PROFILE = {
    "legal_name": "Mwita Traders Ltd",
    "trading_name": "Mwita Mart",
    "address": "Mlandege Street, Unguja",
    "phone": "+255777000111",
    "tin": "123456789",
    "vat_registered": True,
    "vrn": "40-012345-X",
    "zra_registration_number": "ZRA-0042",
    "jurisdiction": "TZ_MAINLAND",
}


@pytest.mark.django_db
def test_profile_defaults_show_fiscal_not_configured(owner_client: APIClient):
    body = owner_client.get("/api/store/profile").json()
    assert body["jurisdiction"] == "ZNZ"
    assert body["fiscal_provider"] == {"provider": "not_configured", "label": "Not configured"}


@pytest.mark.django_db
def test_profile_saves_persists_and_is_audited(owner_client: APIClient):
    resp = owner_client.patch("/api/store/profile", PROFILE, format="json")
    assert resp.status_code == 200
    again = owner_client.get("/api/store/profile").json()
    assert {k: again[k] for k in PROFILE} == PROFILE
    assert Store.objects.get().jurisdiction == "TZ_MAINLAND"
    log = AuditLog.objects.get(action="store.update")
    assert log.before["jurisdiction"] == "ZNZ"
    assert log.after["jurisdiction"] == "TZ_MAINLAND"


@pytest.mark.django_db
def test_profile_unchanged_patch_writes_no_audit(owner_client: APIClient):
    owner_client.patch("/api/store/profile", {"trading_name": "A"}, format="json")
    owner_client.patch("/api/store/profile", {"trading_name": "A"}, format="json")
    assert AuditLog.objects.filter(action="store.update").count() == 1


@pytest.mark.parametrize(
    "tin", ["12345678", "1234567890", "12345678a", "123 45678", "１２３４５６７８９", "١٢٣٤٥٦٧٨٩"]
)
@pytest.mark.django_db
def test_malformed_tin_rejected(owner_client: APIClient, tin: str):
    resp = owner_client.patch("/api/store/profile", {"tin": tin}, format="json")
    assert resp.status_code == 400
    assert "tin" in resp.json()
    assert Store.load().tin == ""


@pytest.mark.django_db
def test_vrn_required_when_vat_registered(owner_client: APIClient):
    resp = owner_client.patch("/api/store/profile", {"vat_registered": True}, format="json")
    assert resp.status_code == 400
    assert "vrn" in resp.json()
    ok = owner_client.patch(
        "/api/store/profile", {"vat_registered": True, "vrn": "any free text"}, format="json"
    )
    assert ok.status_code == 200
    # clearing the VRN while registered is also rejected
    assert owner_client.patch("/api/store/profile", {"vrn": ""}, format="json").status_code == 400
    # but not registered needs no VRN
    assert (
        owner_client.patch(
            "/api/store/profile", {"vat_registered": False, "vrn": ""}, format="json"
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_invalid_jurisdiction_rejected(owner_client: APIClient):
    resp = owner_client.patch("/api/store/profile", {"jurisdiction": "KE"}, format="json")
    assert resp.status_code == 400


@pytest.mark.django_db
def test_fiscal_provider_is_read_only(owner_client: APIClient):
    owner_client.patch(
        "/api/store/profile", {"fiscal_provider": {"provider": "zra"}}, format="json"
    )
    assert FiscalProviderConfig.load().provider == "not_configured"


@pytest.mark.django_db
def test_settings_defaults(owner_client: APIClient):
    body = owner_client.get("/api/store/settings").json()
    assert body["variance_threshold"] == "1000.00"
    assert body["cashier_discount_limit_pct"] == "0.00"
    assert body["allow_negative_stock"] is False


@pytest.mark.django_db
def test_settings_save_persist_and_audit(owner_client: APIClient):
    changes = {
        "receipt_header": "Welcome",
        "receipt_footer": "Thank you",
        "lipa_namba": "5551234",
        "variance_threshold": "500.00",
        "cashier_discount_limit_pct": "5.00",
    }
    resp = owner_client.patch("/api/store/settings", changes, format="json")
    assert resp.status_code == 200
    s = Setting.load()
    assert (s.receipt_header, s.lipa_namba, str(s.variance_threshold)) == (
        "Welcome",
        "5551234",
        "500.00",
    )
    log = AuditLog.objects.get(action="settings.update")
    assert log.before["variance_threshold"] == "1000.00"
    assert log.after["variance_threshold"] == "500.00"
    assert log.actor.username == "boss"


@pytest.mark.django_db
def test_owner_turns_on_negative_stock_override_and_it_is_audited(owner_client: APIClient):
    resp = owner_client.patch("/api/store/settings", {"allow_negative_stock": True}, format="json")
    assert resp.status_code == 200 and resp.json()["allow_negative_stock"] is True
    assert Setting.load().allow_negative_stock is True
    log = AuditLog.objects.get(action="settings.update")
    assert (log.before, log.after) == (
        {"allow_negative_stock": False},
        {"allow_negative_stock": True},
    )
    assert log.actor.username == "boss"


@pytest.mark.parametrize(
    "bad",
    [
        {"variance_threshold": "-1"},
        {"cashier_discount_limit_pct": "101"},
        {"cashier_discount_limit_pct": "-1"},
    ],
)
@pytest.mark.django_db
def test_settings_reject_out_of_range(owner_client: APIClient, bad: dict[str, str]):
    assert owner_client.patch("/api/store/settings", bad, format="json").status_code == 400


@pytest.mark.django_db
def test_payment_methods_seeded_and_toggle_audited(owner_client: APIClient):
    rows = owner_client.get("/api/store/payment-methods").json()
    assert [r["type"] for r in rows] == ["cash", "mobile_money", "card", "bank_transfer"]
    assert all(r["is_active"] for r in rows)
    card = next(r for r in rows if r["type"] == "card")
    resp = owner_client.patch(
        f"/api/store/payment-methods/{card['id']}", {"is_active": False}, format="json"
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    assert not PaymentMethod.objects.get(type="card").is_active
    log = AuditLog.objects.get(action="payment_method.update")
    assert (log.before, log.after) == ({"is_active": True}, {"is_active": False})
    # reactivate
    owner_client.patch(
        f"/api/store/payment-methods/{card['id']}", {"is_active": True}, format="json"
    )
    assert PaymentMethod.objects.get(type="card").is_active


@pytest.mark.django_db
def test_payment_method_type_and_name_are_read_only(owner_client: APIClient):
    cash = PaymentMethod.objects.get(type="cash")
    owner_client.patch(
        f"/api/store/payment-methods/{cash.pk}", {"type": "card", "name": "X"}, format="json"
    )
    cash.refresh_from_db()
    assert (cash.type, cash.name) == ("cash", "Cash")


@pytest.mark.django_db
def test_unknown_payment_method_404(owner_client: APIClient):
    assert (
        owner_client.patch("/api/store/payment-methods/9999", {}, format="json").status_code == 404
    )


@pytest.mark.parametrize("role", ["cashier", "stock_keeper", "manager"])
@pytest.mark.django_db
def test_non_owner_cannot_read_or_write_settings(make_user: UserFactory, role: str):
    c = login_client(make_user(role))
    pm = PaymentMethod.objects.first()
    for url in ("/api/store/profile", "/api/store/settings"):
        assert c.get(url).status_code == 403
        assert c.patch(url, {}, format="json").status_code == 403
    assert c.get("/api/store/payment-methods").status_code == 200  # the till needs active methods
    assert c.patch(f"/api/store/payment-methods/{pm.pk}", {}, format="json").status_code == 403


@pytest.mark.django_db
def test_anonymous_gets_401(client: APIClient):
    assert client.get("/api/store/profile").status_code == 401


@pytest.mark.django_db
def test_manager_with_manage_settings_grant_can_use_it(make_user: UserFactory):
    user = make_user("manager", permission_grants=["manage_settings"])
    assert login_client(user).get("/api/store/settings").status_code == 200


@pytest.mark.django_db
def test_vrn_rule_checked_on_the_locked_row(owner):
    """Two tabs: one sets vat_registered, the other clears vrn. The second must fail."""
    from rest_framework.exceptions import ValidationError

    from apps.store import services

    store = Store.load()
    Store.objects.filter(pk=1).update(vrn="40-1")
    stale = Store.load()  # tab B loaded vrn="40-1", vat_registered=False
    services.update_row(
        owner, store, {"vat_registered": True}, action="store.update", check=services.check_vrn
    )
    with pytest.raises(ValidationError):
        services.update_row(
            owner, stale, {"vrn": ""}, action="store.update", check=services.check_vrn
        )
    assert Store.load().vrn == "40-1"

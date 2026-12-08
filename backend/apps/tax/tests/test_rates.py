import datetime as dt
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.store.models import AuditLog, Store
from apps.tax import services
from apps.tax.models import FiscalTaxCodeMap, TaxCategory, TaxRate
from apps.tax.services import NoTaxRateError, rate_for

D = dt.date
ZNZ, MAIN = "ZNZ", "TZ_MAINLAND"

# (category, jurisdiction, date, expected percent): boundary dates around the seed start.
LOOKUPS = [
    ("standard", ZNZ, D(2020, 1, 1), "15"),
    ("standard", ZNZ, D(2026, 12, 8), "15"),
    ("standard", MAIN, D(2020, 1, 1), "18"),
    ("special", ZNZ, D(2026, 12, 8), "18"),
    ("special", MAIN, D(2026, 12, 8), "18"),
    ("zero_rated", ZNZ, D(2026, 12, 8), "0"),
    ("exempt", MAIN, D(2026, 12, 8), "0"),
    ("non_vat", MAIN, D(2026, 12, 8), "0"),
]


@pytest.mark.parametrize(("category", "jurisdiction", "on", "expected"), LOOKUPS)
@pytest.mark.django_db
def test_seeded_lookup(category, jurisdiction, on, expected):
    assert rate_for(category, jurisdiction, on) == Decimal(expected)


@pytest.mark.django_db
def test_seed_covers_both_jurisdictions_and_all_categories():
    for j in (ZNZ, MAIN):
        for c in TaxCategory.values:
            assert TaxRate.objects.filter(jurisdiction=j, category=c).count() == 1
    assert FiscalTaxCodeMap.objects.filter(authority="ZRA").count() == 5
    assert FiscalTaxCodeMap.objects.filter(authority="TRA").count() == 5
    assert not FiscalTaxCodeMap.objects.filter(code="").exists()


@pytest.mark.django_db
def test_day_before_first_rate_is_an_error_not_zero():
    with pytest.raises(NoTaxRateError):
        rate_for("standard", ZNZ, D(2019, 12, 31))


@pytest.mark.django_db
def test_jurisdiction_switch_changes_default_lookup():
    today = D(2026, 12, 8)
    store = Store.load()
    assert rate_for("standard", on=today) == Decimal("15")
    store.jurisdiction = MAIN
    store.save()
    assert rate_for("standard", on=today) == Decimal("18")


@pytest.fixture
def today(monkeypatch):
    monkeypatch.setattr(services, "today_eat", lambda: D(2026, 12, 8))
    return D(2026, 12, 8)


@pytest.mark.django_db
def test_new_future_rate_closes_previous_the_day_before(today, owner):
    start = D(2027, 7, 1)
    services.add_rate(
        owner, jurisdiction=ZNZ, category="standard", rate=Decimal("16"), effective_from=start
    )
    old = TaxRate.objects.get(jurisdiction=ZNZ, category="standard", effective_from=D(2020, 1, 1))
    assert old.effective_to == D(2027, 6, 30)
    assert rate_for("standard", ZNZ, D(2027, 6, 30)) == Decimal("15")  # last day of old
    assert rate_for("standard", ZNZ, start) == Decimal("16")  # first day of new
    assert rate_for("standard", MAIN, start) == Decimal("18")  # other jurisdiction untouched
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"tax_rate.create", "tax_rate.close"} <= actions


@pytest.mark.django_db
def test_rate_starting_today_rejected(today, owner):
    """A rate change mid-day would mix two rates on one EAT date; the spec says future."""
    from rest_framework.exceptions import ValidationError

    with pytest.raises(ValidationError):
        services.add_rate(
            owner, jurisdiction=MAIN, category="special", rate=Decimal("20"), effective_from=today
        )
    tomorrow = today + dt.timedelta(days=1)
    services.add_rate(
        owner, jurisdiction=MAIN, category="special", rate=Decimal("20"), effective_from=tomorrow
    )
    assert rate_for("special", MAIN, today) == Decimal("18")
    assert rate_for("special", MAIN, tomorrow) == Decimal("20")


@pytest.mark.django_db
@pytest.mark.parametrize("category", ["zero_rated", "exempt", "non_vat"])
def test_zero_categories_only_take_zero(today, owner, category: str):
    from rest_framework.exceptions import ValidationError

    start = D(2027, 1, 1)
    with pytest.raises(ValidationError):
        services.add_rate(
            owner, jurisdiction=ZNZ, category=category, rate=Decimal("18"), effective_from=start
        )
    row = services.add_rate(
        owner, jurisdiction=ZNZ, category=category, rate=Decimal("0"), effective_from=start
    )
    with pytest.raises(ValidationError):
        services.update_rate(owner, row.pk, Decimal("5"))


@pytest.mark.django_db
def test_future_rate_can_be_corrected(today, owner):
    start = D(2027, 7, 1)
    row = services.add_rate(
        owner, jurisdiction=ZNZ, category="standard", rate=Decimal("1.5"), effective_from=start
    )
    services.update_rate(owner, row.pk, Decimal("15.5"))
    assert rate_for("standard", ZNZ, start) == Decimal("15.5")
    assert AuditLog.objects.filter(action="tax_rate.update").exists()


@pytest.mark.django_db
def test_started_rate_cannot_change(today, owner):
    from rest_framework.exceptions import ValidationError

    seeded = TaxRate.objects.get(
        jurisdiction=ZNZ, category="standard", effective_from=D(2020, 1, 1)
    )
    with pytest.raises(ValidationError):
        services.update_rate(owner, seeded.pk, Decimal("16"))
    with pytest.raises(ValidationError):
        services.delete_rate(owner, seeded.pk)
    assert TaxRate.objects.get(pk=seeded.pk).rate == Decimal("15")


@pytest.mark.django_db
def test_deleting_latest_future_rate_reopens_previous(today, owner):
    row = services.add_rate(
        owner,
        jurisdiction=ZNZ,
        category="standard",
        rate=Decimal("1.5"),
        effective_from=D(2027, 7, 1),
    )
    services.delete_rate(owner, row.pk)
    old = TaxRate.objects.get(jurisdiction=ZNZ, category="standard")
    assert old.effective_to is None
    assert rate_for("standard", ZNZ, D(2027, 7, 1)) == Decimal("15")
    # the fix can now start on the intended day
    services.add_rate(
        owner,
        jurisdiction=ZNZ,
        category="standard",
        rate=Decimal("16"),
        effective_from=D(2027, 7, 1),
    )
    assert rate_for("standard", ZNZ, D(2027, 7, 1)) == Decimal("16")
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"tax_rate.delete", "tax_rate.reopen"} <= actions


@pytest.mark.django_db
def test_deleting_middle_rate_extends_previous_to_next(today, owner):
    add = lambda start, r: services.add_rate(  # noqa: E731
        owner, jurisdiction=ZNZ, category="standard", rate=Decimal(r), effective_from=start
    )
    middle = add(D(2027, 1, 1), "16")
    add(D(2027, 7, 1), "17")
    services.delete_rate(owner, middle.pk)
    assert rate_for("standard", ZNZ, D(2027, 3, 1)) == Decimal("15")
    assert rate_for("standard", ZNZ, D(2027, 6, 30)) == Decimal("15")
    assert rate_for("standard", ZNZ, D(2027, 7, 1)) == Decimal("17")


@pytest.mark.django_db
def test_api_patch_and_delete_rate(today, owner_client: APIClient):
    created = owner_client.post(
        "/api/tax/rates",
        {
            "jurisdiction": ZNZ,
            "category": "standard",
            "rate": "1.5",
            "effective_from": "2027-07-01",
        },
        format="json",
    ).json()
    r = owner_client.patch(f"/api/tax/rates/{created['id']}", {"rate": "15.5"}, format="json")
    assert r.status_code == 200 and r.json()["rate"] == "15.5000"
    assert owner_client.delete(f"/api/tax/rates/{created['id']}").status_code == 204
    assert owner_client.delete(f"/api/tax/rates/{created['id']}").status_code == 404
    seeded = TaxRate.objects.get(jurisdiction=ZNZ, category="standard")
    assert owner_client.delete(f"/api/tax/rates/{seeded.pk}").status_code == 400


@pytest.mark.django_db
def test_rate_in_the_past_rejected(today, owner):
    from rest_framework.exceptions import ValidationError

    with pytest.raises(ValidationError):
        services.add_rate(
            owner,
            jurisdiction=ZNZ,
            category="standard",
            rate=Decimal("16"),
            effective_from=today - dt.timedelta(days=1),
        )


@pytest.mark.django_db
def test_overlapping_ranges_rejected(today, owner):
    from rest_framework.exceptions import ValidationError

    add = lambda start: services.add_rate(  # noqa: E731
        owner, jurisdiction=ZNZ, category="standard", rate=Decimal("16"), effective_from=start
    )
    add(D(2027, 7, 1))
    with pytest.raises(ValidationError):  # same start date
        add(D(2027, 7, 1))
    with pytest.raises(ValidationError):  # starts before the open rate: would overlap it
        add(D(2027, 3, 1))
    assert TaxRate.objects.filter(jurisdiction=ZNZ, category="standard").count() == 2
    assert rate_for("standard", ZNZ, D(2027, 6, 30)) == Decimal("15")  # failed adds changed nothing


# API


@pytest.mark.django_db
def test_api_add_rate_and_list(today, owner_client: APIClient):
    resp = owner_client.post(
        "/api/tax/rates",
        {
            "jurisdiction": ZNZ,
            "category": "standard",
            "rate": "16.0000",
            "effective_from": "2027-07-01",
        },
        format="json",
    )
    assert resp.status_code == 201
    assert resp.json()["rate"] == "16.0000"
    listing = owner_client.get("/api/tax/rates", {"jurisdiction": ZNZ, "category": "standard"})
    assert [r["effective_from"] for r in listing.json()] == ["2020-01-01", "2027-07-01"]
    assert listing.json()[0]["effective_to"] == "2027-06-30"


@pytest.mark.django_db
def test_api_overlap_is_400(today, owner_client: APIClient):
    resp = owner_client.post(
        "/api/tax/rates",
        {"jurisdiction": ZNZ, "category": "standard", "rate": "16", "effective_from": "2028-01-01"},
        format="json",
    )
    assert resp.status_code == 201
    resp = owner_client.post(
        "/api/tax/rates",
        {"jurisdiction": ZNZ, "category": "standard", "rate": "17", "effective_from": "2028-01-01"},
        format="json",
    )
    assert resp.status_code == 400
    assert "effective_from" in resp.json()


@pytest.mark.django_db
def test_api_rejects_bad_rate(today, owner_client: APIClient):
    resp = owner_client.post(
        "/api/tax/rates",
        {
            "jurisdiction": ZNZ,
            "category": "standard",
            "rate": "150",
            "effective_from": "2027-07-01",
        },
        format="json",
    )
    assert resp.status_code == 400


@pytest.mark.django_db
def test_api_fiscal_codes_listed(owner_client: APIClient):
    rows = owner_client.get("/api/tax/fiscal-codes").json()
    assert len(rows) == 10
    assert {r["authority"] for r in rows} == {"ZRA", "TRA"}


@pytest.mark.parametrize("role", ["cashier", "stock_keeper", "manager"])
@pytest.mark.django_db
def test_non_owner_cannot_use_tax_api(make_user: UserFactory, role: str):
    c = login_client(make_user(role))
    assert c.get("/api/tax/rates").status_code == 403
    assert c.post("/api/tax/rates", {}, format="json").status_code == 403
    assert c.get("/api/tax/fiscal-codes").status_code == 403


@pytest.mark.django_db
def test_default_date_is_the_eat_day_not_utc(monkeypatch, owner):
    # 21:30 UTC on 30 June is 00:30 EAT on 1 July: the new rate must already apply.
    monkeypatch.setattr(services, "today_eat", lambda: D(2026, 12, 8))
    services.add_rate(
        owner,
        jurisdiction=ZNZ,
        category="standard",
        rate=Decimal("16"),
        effective_from=D(2027, 7, 1),
    )
    monkeypatch.undo()
    from django.utils import timezone

    for utc, expected in [
        (dt.datetime(2027, 6, 30, 21, 30, tzinfo=dt.UTC), "16"),
        (dt.datetime(2027, 6, 30, 20, 59, tzinfo=dt.UTC), "15"),
    ]:
        monkeypatch.setattr(timezone, "now", lambda utc=utc: utc)
        assert rate_for("standard", ZNZ) == Decimal(expected)


@pytest.mark.django_db
def test_rate_for_rejects_datetime():
    with pytest.raises(TypeError):
        rate_for("standard", ZNZ, dt.datetime(2027, 7, 1, tzinfo=dt.UTC))

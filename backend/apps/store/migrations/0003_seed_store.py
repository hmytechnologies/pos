from django.db import migrations

PAYMENT_METHODS = [
    ("cash", "Cash"),
    ("mobile_money", "Mobile money"),
    ("card", "Card"),
    ("bank_transfer", "Bank transfer"),
]


def seed(apps, schema_editor):
    Store = apps.get_model("store", "Store")
    Branch = apps.get_model("store", "Branch")
    Setting = apps.get_model("store", "Setting")
    Provider = apps.get_model("store", "FiscalProviderConfig")
    PaymentMethod = apps.get_model("store", "PaymentMethod")
    store, _ = Store.objects.get_or_create(pk=1)
    Branch.objects.get_or_create(code="MAIN", defaults={"store": store, "name": "Main branch"})
    Setting.objects.get_or_create(pk=1)
    Provider.objects.get_or_create(pk=1)
    for type_, name in PAYMENT_METHODS:
        PaymentMethod.objects.get_or_create(type=type_, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("store", "0002_settings_models")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

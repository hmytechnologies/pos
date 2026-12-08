from django.db import migrations

# Quantities may have 3 decimals only for units flagged allows_fraction (D12).
UNITS = [("pcs", False), ("kg", True), ("litre", True)]


def seed(apps, schema_editor):
    Unit = apps.get_model("catalog", "Unit")
    for code, fraction in UNITS:
        Unit.objects.get_or_create(code=code, defaults={"allows_fraction": fraction})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

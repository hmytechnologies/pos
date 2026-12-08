from django.db import migrations

# SPEC assumptions: seeded units are piece, kg, litre, box and carton. Only kg and litre
# allow fractional quantities (D12).
UNITS = [("piece", False), ("kg", True), ("litre", True), ("box", False), ("carton", False)]


def forwards(apps, schema_editor):
    Unit = apps.get_model("catalog", "Unit")
    Unit.objects.filter(code="pcs").update(code="piece")
    for code, fraction in UNITS:
        Unit.objects.get_or_create(code=code, defaults={"allows_fraction": fraction})


def backwards(apps, schema_editor):
    Unit = apps.get_model("catalog", "Unit")
    Unit.objects.filter(code="piece").update(code="pcs")


class Migration(migrations.Migration):
    dependencies = [("catalog", "0002_seed_units")]
    operations = [migrations.RunPython(forwards, backwards)]

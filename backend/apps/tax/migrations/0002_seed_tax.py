import datetime

from django.db import migrations

SEED_FROM = datetime.date(2020, 1, 1)

# (standard, special) percent per jurisdiction; the other categories carry 0.
RATES = {"ZNZ": ("15", "18"), "TZ_MAINLAND": ("18", "18")}
CATEGORIES = ["standard", "special", "zero_rated", "exempt", "non_vat"]
# Placeholder codes; Release 2 replaces them with the authorities' real codes.
CODES = {"standard": "A", "special": "B", "zero_rated": "C", "exempt": "D", "non_vat": "E"}


def seed(apps, schema_editor):
    TaxRate = apps.get_model("tax", "TaxRate")
    Code = apps.get_model("tax", "FiscalTaxCodeMap")
    for jurisdiction, (standard, special) in RATES.items():
        pct = {"standard": standard, "special": special}
        for category in CATEGORIES:
            TaxRate.objects.get_or_create(
                jurisdiction=jurisdiction,
                category=category,
                effective_from=SEED_FROM,
                defaults={"rate": pct.get(category, "0")},
            )
    for authority in ("ZRA", "TRA"):
        for category in CATEGORIES:
            Code.objects.get_or_create(
                authority=authority,
                category=category,
                defaults={"code": f"PLACEHOLDER-{authority}-{CODES[category]}"},
            )


class Migration(migrations.Migration):
    dependencies = [("tax", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

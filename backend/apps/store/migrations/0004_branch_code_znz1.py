from django.db import migrations

# Sale numbers are "<branch code>-<seq>" and printed on every receipt, so the
# code may only change while the branch has no sales.


def rename(apps, schema_editor):
    Branch = apps.get_model("store", "Branch")
    Sale = apps.get_model("sales", "Sale")
    branch = Branch.objects.filter(code="MAIN").first()
    if branch is None or Branch.objects.filter(code="ZNZ1").exists():
        return
    if Sale.objects.filter(branch=branch).exists():
        return
    branch.code = "ZNZ1"
    branch.save(update_fields=["code"])


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0003_seed_store"),
        ("sales", "0007_price_tiers"),
    ]
    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]

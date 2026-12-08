from django.db import migrations


def seed(apps, schema_editor):
    Branch = apps.get_model("store", "Branch")
    Register = apps.get_model("registers", "Register")
    branch = Branch.objects.order_by("id").first()
    if branch is not None:
        Register.objects.get_or_create(code="TILL1", defaults={"branch": branch, "name": "Till 1"})


class Migration(migrations.Migration):
    dependencies = [("registers", "0001_initial"), ("store", "0003_seed_store")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

from django.db import migrations

CREATE = """
CREATE FUNCTION stockmovement_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'stock movements are immutable: % is not allowed', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stockmovement_no_update_delete
BEFORE UPDATE OR DELETE ON inventory_stockmovement
FOR EACH ROW EXECUTE FUNCTION stockmovement_immutable();
"""

DROP = """
DROP TRIGGER stockmovement_no_update_delete ON inventory_stockmovement;
DROP FUNCTION stockmovement_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, DROP)]

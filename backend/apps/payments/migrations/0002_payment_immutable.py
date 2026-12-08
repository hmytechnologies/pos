from django.db import migrations

CREATE = """
CREATE FUNCTION payment_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'payments are immutable: % is not allowed', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER payment_no_update_delete
BEFORE UPDATE OR DELETE ON payments_payment
FOR EACH ROW EXECUTE FUNCTION payment_immutable();
"""

DROP = """
DROP TRIGGER payment_no_update_delete ON payments_payment;
DROP FUNCTION payment_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, DROP)]

from django.db import migrations

# D7, FR-055: nothing is sold or voided against a closed register session. Checkout and
# void already lock the open session row first (D5); this is the database's own check.
# FOR SHARE makes an insert wait for a close in progress, then re-check the committed row;
# a plain read would see the session still open and let the insert through.
CREATE = """
CREATE FUNCTION needs_open_register_session() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM registers_registersession
                   WHERE id = NEW.register_session_id AND status = 'open'
                   FOR SHARE) THEN
        RAISE EXCEPTION '% needs an open register session', TG_TABLE_NAME
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER sale_needs_open_session
BEFORE INSERT ON sales_sale
FOR EACH ROW EXECUTE FUNCTION needs_open_register_session();

CREATE TRIGGER void_needs_open_session
BEFORE INSERT ON sales_void
FOR EACH ROW EXECUTE FUNCTION needs_open_register_session();
"""

DROP = """
DROP TRIGGER void_needs_open_session ON sales_void;
DROP TRIGGER sale_needs_open_session ON sales_sale;
DROP FUNCTION needs_open_register_session();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("registers", "0003_session_close"),
        ("sales", "0004_buyer_and_void"),
    ]
    operations = [migrations.RunSQL(CREATE, DROP)]

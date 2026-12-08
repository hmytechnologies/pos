from django.db import migrations

# D7: sale lines never change and a saved sale never gains lines; a sale changes only
# completed -> voided and its fiscal fields. The column list must match
# `apps.sales.models.MUTABLE_FIELDS`.
CREATE = """
CREATE FUNCTION saleline_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'sale lines are immutable: % is not allowed', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER saleline_no_update_delete
BEFORE UPDATE OR DELETE ON sales_saleline
FOR EACH ROW EXECUTE FUNCTION saleline_immutable();

-- A sale gains lines only in the transaction that creates it: checkout first sets
-- pos.sale_in_progress (transaction-local) to the new sale's id.
CREATE FUNCTION saleline_insert_guard() RETURNS trigger AS $$
BEGIN
    IF NEW.sale_id IS DISTINCT FROM
       NULLIF(current_setting('pos.sale_in_progress', true), '')::bigint THEN
        RAISE EXCEPTION 'lines can only be added while the sale is being saved'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER saleline_insert_only_with_its_sale
BEFORE INSERT ON sales_saleline
FOR EACH ROW EXECUTE FUNCTION saleline_insert_guard();

CREATE FUNCTION sale_guard() RETURNS trigger AS $$
DECLARE
    mutable text[] := ARRAY['status', 'fiscal_status', 'fiscal_receipt_number',
                            'fiscal_verification_code', 'fiscal_qr_data', 'fiscal_response'];
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'sales are never deleted; void them'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF (to_jsonb(NEW) - mutable) IS DISTINCT FROM (to_jsonb(OLD) - mutable) THEN
        RAISE EXCEPTION 'a sale changes only its status and fiscal fields'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status
       AND NOT (OLD.status = 'completed' AND NEW.status = 'voided') THEN
        RAISE EXCEPTION 'a sale status changes only from completed to voided'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER sale_guard_update_delete
BEFORE UPDATE OR DELETE ON sales_sale
FOR EACH ROW EXECUTE FUNCTION sale_guard();
"""

DROP = """
DROP TRIGGER sale_guard_update_delete ON sales_sale;
DROP FUNCTION sale_guard();
DROP TRIGGER saleline_insert_only_with_its_sale ON sales_saleline;
DROP FUNCTION saleline_insert_guard();
DROP TRIGGER saleline_no_update_delete ON sales_saleline;
DROP FUNCTION saleline_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, DROP)]

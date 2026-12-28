from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('operations', '0001_initial')]
    operations = [migrations.RunSQL(
        """
        CREATE FUNCTION udhari_guard_security_event() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Security events are append-only';
        END;
        $$;
        CREATE TRIGGER guard_security_event BEFORE UPDATE OR DELETE ON operations_securityevent
        FOR EACH ROW EXECUTE FUNCTION udhari_guard_security_event();
        """,
        """
        DROP TRIGGER guard_security_event ON operations_securityevent;
        DROP FUNCTION udhari_guard_security_event();
        """,
    )]

from django.db import migrations

CREATE_SQL = """
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE OR REPLACE FUNCTION immutable_unaccent(text) RETURNS text
    AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT;
CREATE INDEX IF NOT EXISTS persona_nombre_trgm ON persona USING gin (immutable_unaccent(lower(nombre)) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS persona_apellido_trgm ON persona USING gin (immutable_unaccent(lower(apellido)) gin_trgm_ops);
"""

DROP_SQL = """
DROP INDEX IF EXISTS persona_apellido_trgm;
DROP INDEX IF EXISTS persona_nombre_trgm;
DROP FUNCTION IF EXISTS immutable_unaccent(text);
"""


def run_on_postgresql(sql):
    def operation(apps, schema_editor):
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(sql)

    return operation


class Migration(migrations.Migration):

    dependencies = [
        ("padron", "0051_sin_consentimiento_whatsapp"),
    ]

    operations = [
        migrations.RunPython(run_on_postgresql(CREATE_SQL), run_on_postgresql(DROP_SQL)),
    ]

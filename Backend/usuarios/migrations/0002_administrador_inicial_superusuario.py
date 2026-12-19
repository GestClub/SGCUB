import os

from django.conf import settings
from django.db import migrations

from usuarios.dni import normalize_dni


def promote_initial_admin(apps, schema_editor):
    dni = normalize_dni(os.environ.get("ADMIN_DNI", ""))
    if not dni:
        return
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    apps.get_model(app_label, model_name).objects.filter(username=dni).update(is_superuser=True, is_staff=True)


class Migration(migrations.Migration):

    dependencies = [
        ("usuarios", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(promote_initial_admin, migrations.RunPython.noop),
    ]

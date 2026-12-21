from django.db import migrations
from django.utils import timezone

SCHEDULES = {
    "WhatsApp - Reintento de comprobantes sin leer": {
        "func": "whatsapp.tasks.retry_unread_receipts",
        "schedule_type": "H",
    },
    "WhatsApp - Borrado de archivos de comprobantes": {
        "func": "whatsapp.tasks.purge_old_receipt_files",
        "schedule_type": "D",
    },
}


def create_schedules(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    for name, values in SCHEDULES.items():
        Schedule.objects.update_or_create(
            name=name,
            defaults={**values, "repeats": -1, "next_run": timezone.now()},
        )


def delete_schedules(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.filter(name__in=SCHEDULES).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0005_comprobante_transferencia"),
        ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more"),
    ]

    operations = [
        migrations.RunPython(create_schedules, delete_schedules),
    ]

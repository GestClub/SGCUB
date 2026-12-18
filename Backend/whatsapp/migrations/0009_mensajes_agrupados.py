from django.db import migrations, models
from django.db.models import F
from django.utils import timezone

SCHEDULE_NAME = "WhatsApp - Respuesta a mensajes recibidos"
INBOUND_GROUPS_TASK = "whatsapp.tasks.process_inbound_groups"


def mark_previous_messages(apps, schema_editor):
    MensajeWhatsApp = apps.get_model("whatsapp", "MensajeWhatsApp")
    MensajeWhatsApp.objects.filter(direccion="ENTRANTE", procesado_en__isnull=True).update(procesado_en=F("creado_en"))


def create_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.update_or_create(
        name=SCHEDULE_NAME,
        defaults={
            "func": INBOUND_GROUPS_TASK,
            "schedule_type": "I",
            "minutes": 1,
            "repeats": -1,
            "kwargs": "{'q_options': {'save': False}}",
            "next_run": timezone.now(),
        },
    )


def delete_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.filter(name=SCHEDULE_NAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0008_estado_no_es_comprobante"),
        ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="comprobantetransferencia",
            name="observaciones",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="mensajewhatsapp",
            name="procesado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="mensajewhatsapp",
            index=models.Index(fields=["direccion", "procesado_en"], name="mensaje_wa_dir_procesado"),
        ),
        migrations.RunPython(mark_previous_messages, migrations.RunPython.noop),
        migrations.RunPython(create_schedule, delete_schedule),
    ]

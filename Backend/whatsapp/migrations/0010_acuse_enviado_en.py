from django.db import migrations, models
from django.db.models import F


def mark_previous_receipts(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    ComprobanteTransferencia.objects.update(acuse_enviado_en=F("creado_en"))


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0009_mensajes_agrupados"),
    ]

    operations = [
        migrations.AddField(
            model_name="comprobantetransferencia",
            name="acuse_enviado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(mark_previous_receipts, migrations.RunPython.noop),
    ]

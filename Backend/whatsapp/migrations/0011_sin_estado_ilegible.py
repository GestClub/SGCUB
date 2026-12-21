from django.db import migrations, models

NOT_RECEIPT_WARNING = "La lectura automática no reconoció un comprobante en el archivo: revisalo o marcalo como «No es un comprobante»"


def move_unreadable_to_review(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.filter(estado="ILEGIBLE"):
        receipt.estado = "PENDIENTE_APROBACION"
        receipt.advertencias = [NOT_RECEIPT_WARNING, *(receipt.advertencias or [])]
        receipt.save(update_fields=["estado", "advertencias"])


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0010_acuse_enviado_en"),
    ]

    operations = [
        migrations.RunPython(move_unreadable_to_review, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="comprobantetransferencia",
            name="estado",
            field=models.CharField(
                choices=[
                    ("RECIBIDO", "Recibido"),
                    ("PROCESANDO", "Procesando"),
                    ("PENDIENTE_APROBACION", "Pendiente de aprobación"),
                    ("DUPLICADO", "Duplicado"),
                    ("APROBADO", "Aprobado"),
                    ("RECHAZADO", "Rechazado"),
                    ("NO_ES_COMPROBANTE", "No es un comprobante"),
                ],
                default="RECIBIDO",
                max_length=25,
            ),
        ),
    ]

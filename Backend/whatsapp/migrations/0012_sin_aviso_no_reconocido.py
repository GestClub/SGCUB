from django.db import migrations

NOT_RECEIPT_WARNING = "La lectura automática no reconoció un comprobante en el archivo: revisalo o marcalo como «No es un comprobante»"


def drop_not_receipt_warning(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.filter(advertencias__contains=[NOT_RECEIPT_WARNING]):
        receipt.advertencias = [item for item in receipt.advertencias if item != NOT_RECEIPT_WARNING]
        receipt.save(update_fields=["advertencias"])


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0011_sin_estado_ilegible"),
    ]

    operations = [
        migrations.RunPython(drop_not_receipt_warning, migrations.RunPython.noop),
    ]

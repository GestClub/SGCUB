from django.db import migrations

MANUAL_WARNINGS = {
    "Cargá el monto, la fecha y el número de operación leyendo el comprobante",
    "La lectura automática no encontró el monto: cargalo leyendo el comprobante",
}


def drop_manual_warnings(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.exclude(advertencias=[]):
        warnings = [item for item in receipt.advertencias or [] if item not in MANUAL_WARNINGS]
        if warnings != receipt.advertencias:
            receipt.advertencias = warnings
            receipt.save(update_fields=["advertencias"])


class Migration(migrations.Migration):

    dependencies = [
        ("whatsapp", "0012_sin_aviso_no_reconocido"),
    ]

    operations = [
        migrations.RunPython(drop_manual_warnings, migrations.RunPython.noop),
    ]

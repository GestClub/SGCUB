from django.db import migrations, models


def fill_approved_socios(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.filter(estado="APROBADO"):
        socio_ids = receipt.pagos.values_list("movimiento__cuenta_corriente__socio_id", flat=True)
        receipt.socios.set({socio_id for socio_id in socio_ids if socio_id})


class Migration(migrations.Migration):

    dependencies = [
        ("padron", "0050_persona_acepta_whatsapp_db_default"),
        ("whatsapp", "0013_sin_avisos_de_carga_manual"),
    ]

    operations = [
        migrations.AddField(
            model_name="comprobantetransferencia",
            name="socios",
            field=models.ManyToManyField(blank=True, related_name="comprobantes_whatsapp", to="padron.socio"),
        ),
        migrations.RunPython(fill_approved_socios, migrations.RunPython.noop),
    ]

from django.db import migrations, models


def copy_payments(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.exclude(pago__isnull=True):
        receipt.pagos.add(receipt.pago_id)


def restore_payment(apps, schema_editor):
    ComprobanteTransferencia = apps.get_model("whatsapp", "ComprobanteTransferencia")
    for receipt in ComprobanteTransferencia.objects.filter(pagos__isnull=False).distinct():
        receipt.pago_id = receipt.pagos.order_by("pk").values_list("pk", flat=True).first()
        receipt.save(update_fields=["pago"])


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0001_initial"),
        ("whatsapp", "0006_schedule_comprobantes"),
    ]

    operations = [
        migrations.AddField(
            model_name="comprobantetransferencia",
            name="pagos",
            field=models.ManyToManyField(blank=True, related_name="comprobantes_whatsapp_pagos", to="finanzas.pago"),
        ),
        migrations.RunPython(copy_payments, restore_payment),
        migrations.RemoveField(model_name="comprobantetransferencia", name="pago"),
        migrations.AlterField(
            model_name="comprobantetransferencia",
            name="pagos",
            field=models.ManyToManyField(blank=True, related_name="comprobantes_whatsapp", to="finanzas.pago"),
        ),
    ]

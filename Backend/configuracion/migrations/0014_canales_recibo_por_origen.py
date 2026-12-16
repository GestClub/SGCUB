from django.db import migrations, models


def copy_receipt_channels(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    for configuration in ConfiguracionGeneral.objects.all():
        if configuration.notificar_comprobante_pago:
            manual = "MAIL" if configuration.canal_comprobante_pago == "MAIL" else "WHATSAPP"
            configuration.canal_recibo_pago_manual = manual
            configuration.canal_recibo_pago_validado = "MAIL"
        else:
            configuration.canal_recibo_pago_manual = "NINGUNO"
            configuration.canal_recibo_pago_validado = "NINGUNO"
        configuration.save(update_fields=["canal_recibo_pago_manual", "canal_recibo_pago_validado"])


def restore_receipt_channels(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    for configuration in ConfiguracionGeneral.objects.all():
        manual = configuration.canal_recibo_pago_manual
        configuration.notificar_comprobante_pago = manual != "NINGUNO"
        configuration.canal_comprobante_pago = "WHATSAPP" if manual == "WHATSAPP" else "MAIL"
        configuration.save(update_fields=["notificar_comprobante_pago", "canal_comprobante_pago"])


CHOICES = [("MAIL", "Email"), ("WHATSAPP", "WhatsApp"), ("NINGUNO", "No enviar")]


class Migration(migrations.Migration):

    dependencies = [
        ("configuracion", "0013_configuracion_whatsapp"),
    ]

    operations = [
        migrations.AddField(
            model_name="configuraciongeneral",
            name="canal_recibo_pago_manual",
            field=models.CharField(choices=CHOICES, default="NINGUNO", max_length=10),
        ),
        migrations.AddField(
            model_name="configuraciongeneral",
            name="canal_recibo_pago_validado",
            field=models.CharField(choices=CHOICES, default="NINGUNO", max_length=10),
        ),
        migrations.RunPython(copy_receipt_channels, restore_receipt_channels),
        migrations.RemoveField(
            model_name="configuraciongeneral",
            name="notificar_comprobante_pago",
        ),
        migrations.RemoveField(
            model_name="configuraciongeneral",
            name="canal_comprobante_pago",
        ),
    ]

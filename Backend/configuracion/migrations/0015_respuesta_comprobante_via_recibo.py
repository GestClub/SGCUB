from django.db import migrations, models

OLD_REPLY = (
    "¡Gracias! Recibimos tu comprobante por ${monto}. Una vez validado, te enviaremos el recibo a tu correo electrónico."
)
NEW_REPLY = (
    "¡Hola {nombre}! Recibimos tu comprobante por ${monto}. Una vez validado, te enviaremos el recibo {via_recibo}."
)


def update_default_reply(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    ConfiguracionGeneral.objects.filter(mensaje_respuesta_comprobante=OLD_REPLY).update(
        mensaje_respuesta_comprobante=NEW_REPLY
    )


def restore_default_reply(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    ConfiguracionGeneral.objects.filter(mensaje_respuesta_comprobante=NEW_REPLY).update(
        mensaje_respuesta_comprobante=OLD_REPLY
    )


class Migration(migrations.Migration):

    dependencies = [
        ("configuracion", "0014_canales_recibo_por_origen"),
    ]

    operations = [
        migrations.AlterField(
            model_name="configuraciongeneral",
            name="mensaje_respuesta_comprobante",
            field=models.TextField(default=NEW_REPLY, max_length=1000),
        ),
        migrations.RunPython(update_default_reply, restore_default_reply),
    ]

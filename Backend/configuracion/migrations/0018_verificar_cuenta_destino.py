from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('configuracion', '0017_acuse_y_recibo_en_ventana'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuraciongeneral',
            name='verificar_cuenta_destino',
            field=models.BooleanField(default=True),
        ),
    ]

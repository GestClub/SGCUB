from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('whatsapp', '0014_socios_del_comprobante'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='comprobantetransferencia',
            name='confianza',
        ),
    ]

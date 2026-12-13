from rest_framework import serializers

from .models import MensajeWhatsApp, PlantillaWhatsApp


class PlantillaWhatsAppSerializer(serializers.ModelSerializer):
    categoria_display = serializers.CharField(source="get_categoria_display", read_only=True)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    uso_display = serializers.CharField(source="get_uso_display", read_only=True)

    class Meta:
        model = PlantillaWhatsApp
        fields = [
            "id",
            "nombre",
            "idioma",
            "categoria",
            "categoria_display",
            "categoria_anterior",
            "recategorizada_en",
            "estado",
            "estado_display",
            "motivo_rechazo",
            "uso",
            "uso_display",
            "componentes",
            "sincronizada_en",
        ]
        read_only_fields = [field for field in fields if field != "uso"]


class MensajeWhatsAppSerializer(serializers.ModelSerializer):
    class Meta:
        model = MensajeWhatsApp
        fields = [
            "id",
            "wamid",
            "direccion",
            "telefono",
            "bsuid",
            "persona",
            "tipo",
            "plantilla",
            "contenido",
            "estado",
            "error_codigo",
            "error_detalle",
            "categoria_tarifa",
            "tipo_tarifa",
            "envio_notificacion",
            "creado_en",
        ]

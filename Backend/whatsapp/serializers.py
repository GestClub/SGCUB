from rest_framework import serializers

from comunicaciones.models import EnvioNotificacion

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


class EnvioWhatsAppSerializer(serializers.ModelSerializer):
    notificacion_titulo = serializers.CharField(source="notificacion.titulo", read_only=True)
    origen = serializers.CharField(source="notificacion.origen", read_only=True)
    fecha_creacion = serializers.DateTimeField(source="notificacion.fecha_creacion", read_only=True)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)

    class Meta:
        model = EnvioNotificacion
        fields = [
            "id",
            "notificacion",
            "notificacion_titulo",
            "origen",
            "fecha_creacion",
            "fecha_envio",
            "socio",
            "estado",
            "estado_display",
            "detalle_fallo",
            "intentos",
        ]
        read_only_fields = fields

    def to_representation(self, delivery):
        data = super().to_representation(delivery)
        persona = getattr(delivery.socio, "persona", None)
        details = delivery.datos_whatsapp or {}
        messages = list(delivery.mensajes_whatsapp.all())
        message = max(messages, key=lambda item: (item.creado_en, item.pk)) if messages else None
        data.update({
            "socio_nombre": f"{persona.nombre} {persona.apellido}".strip() if persona else "",
            "destinatario": details.get("destinatario", ""),
            "telefono": details.get("telefono", ""),
            "estado_mensaje": message.estado if message else "",
            "estado_mensaje_display": message.get_estado_display() if message else "",
            "plantilla": message.plantilla.nombre if message and message.plantilla else "",
            "categoria_tarifa": message.categoria_tarifa if message else "",
            "tipo_tarifa": message.tipo_tarifa if message else "",
            "error_mensaje": message.error_detalle if message else "",
        })
        return data

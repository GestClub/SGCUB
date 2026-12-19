from rest_framework import serializers

from comunicaciones.models import EnvioNotificacion
from comunicaciones.services import full_name

from .inbound import observations_of, sent_on
from .models import ComprobanteTransferencia, MensajeWhatsApp, PlantillaWhatsApp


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


class ComprobanteTransferenciaSerializer(serializers.ModelSerializer):
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    tiene_archivo = serializers.SerializerMethodField()
    nombre_perfil = serializers.SerializerMethodField()
    persona_nombre = serializers.SerializerMethodField()
    resuelto_por_nombre = serializers.SerializerMethodField()
    recibos = serializers.SerializerMethodField()
    observaciones = serializers.SerializerMethodField()
    socios = serializers.SerializerMethodField()
    fecha_envio = serializers.SerializerMethodField()

    class Meta:
        model = ComprobanteTransferencia
        fields = [
            "id",
            "creado_en",
            "fecha_envio",
            "telefono",
            "nombre_perfil",
            "persona_nombre",
            "tipo_mime",
            "tiene_archivo",
            "estado",
            "estado_display",
            "monto",
            "fecha_operacion",
            "numero_operacion",
            "cuit_origen",
            "nombre_origen",
            "banco_origen",
            "cuenta_destino",
            "confianza",
            "proveedor_lectura",
            "socios_sugeridos",
            "advertencias",
            "duplicado_de",
            "recibos",
            "observaciones",
            "socios",
            "resuelto_por_nombre",
            "resuelto_en",
            "motivo_rechazo",
        ]
        read_only_fields = fields

    def get_tiene_archivo(self, receipt):
        return bool(receipt.archivo) and receipt.archivo_eliminado_en is None

    def get_nombre_perfil(self, receipt):
        return str((receipt.mensaje.contenido or {}).get("profile_name") or "")

    def get_persona_nombre(self, receipt):
        persona = receipt.mensaje.persona
        return f"{persona.nombre} {persona.apellido}".strip() if persona else ""

    def get_resuelto_por_nombre(self, receipt):
        user = receipt.resuelto_por
        if not user:
            return ""
        return f"{user.first_name} {user.last_name}".strip() or user.username

    def get_recibos(self, receipt):
        from finanzas.models import Comprobante
        from finanzas.services import receipt_code, socio_detail

        vouchers = Comprobante.objects.filter(pago__in=receipt.pagos.all()).select_related(
            "pago__movimiento__cuenta_corriente__socio__persona"
        ).order_by("numero")
        return [
            {
                "id": voucher.pk,
                "numero": voucher.numero,
                "codigo": receipt_code(voucher),
                "pago_id": voucher.pago_id,
                "socio_id": voucher.pago.movimiento.cuenta_corriente.socio_id,
                "socio": full_name(voucher.pago.movimiento.cuenta_corriente.socio.persona),
                "socio_detalle": socio_detail(voucher.pago.movimiento.cuenta_corriente.socio),
                "monto": str(voucher.monto_total),
            }
            for voucher in vouchers
        ]

    def get_socios(self, receipt):
        return [{"socio_id": socio.pk, "nombre": full_name(socio.persona)} for socio in receipt.socios.all()]

    def get_observaciones(self, receipt):
        return observations_of(receipt)

    def get_fecha_envio(self, receipt):
        return sent_on(receipt.mensaje).isoformat()


class ComprobanteTransferenciaListSerializer(ComprobanteTransferenciaSerializer):
    class Meta(ComprobanteTransferenciaSerializer.Meta):
        fields = [
            "id",
            "creado_en",
            "telefono",
            "nombre_perfil",
            "persona_nombre",
            "estado",
            "estado_display",
            "monto",
            "fecha_operacion",
            "numero_operacion",
            "advertencias",
            "socios",
        ]
        read_only_fields = fields

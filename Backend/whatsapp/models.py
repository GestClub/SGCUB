from django.conf import settings
from django.db import models
from django.utils import timezone


class CategoriaPlantilla(models.TextChoices):
    MARKETING = "MARKETING", "Marketing"
    UTILITY = "UTILITY", "Utilidad"
    AUTHENTICATION = "AUTHENTICATION", "Autenticación"


class EstadoPlantilla(models.TextChoices):
    APPROVED = "APPROVED", "Aprobada"
    PENDING = "PENDING", "Pendiente"
    REJECTED = "REJECTED", "Rechazada"
    PAUSED = "PAUSED", "Pausada"
    DISABLED = "DISABLED", "Deshabilitada"


class UsoPlantilla(models.TextChoices):
    RECIBO_PAGO = "RECIBO_PAGO", "Recibo de pago"
    RECORDATORIO_CUOTA = "RECORDATORIO_CUOTA", "Recordatorio de vencimiento de cuota"
    DOCUMENTACION_POR_VENCER = "DOCUMENTACION_POR_VENCER", "Documentación por vencer"
    CUOTAS_VENCIDAS = "CUOTAS_VENCIDAS", "Cuotas vencidas"
    DEUDA = "DEUDA", "Deuda"
    DOCUMENTACION_VENCIDA = "DOCUMENTACION_VENCIDA", "Documentación vencida"
    DOCUMENTACION_PENDIENTE = "DOCUMENTACION_PENDIENTE", "Documentación pendiente"
    COMPROBANTE_RECHAZADO = "COMPROBANTE_RECHAZADO", "Comprobante rechazado"
    COMUNICADO = "COMUNICADO", "Comunicado general"


class DireccionMensaje(models.TextChoices):
    ENTRANTE = "ENTRANTE", "Entrante"
    SALIENTE = "SALIENTE", "Saliente"


class TipoMensaje(models.TextChoices):
    TEXT = "TEXT", "Texto"
    IMAGE = "IMAGE", "Imagen"
    DOCUMENT = "DOCUMENT", "Documento"
    TEMPLATE = "TEMPLATE", "Plantilla"
    AUDIO = "AUDIO", "Audio"
    OTHER = "OTHER", "Otro"


class EstadoMensaje(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Pendiente"
    ACEPTADO = "ACEPTADO", "Aceptado"
    ENVIADO = "ENVIADO", "Enviado"
    ENTREGADO = "ENTREGADO", "Entregado"
    LEIDO = "LEIDO", "Leído"
    FALLIDO = "FALLIDO", "Fallido"
    RECIBIDO = "RECIBIDO", "Recibido"


class PlantillaWhatsApp(models.Model):
    meta_id = models.CharField(max_length=40, blank=True)
    nombre = models.CharField(max_length=512)
    idioma = models.CharField(max_length=15)
    categoria = models.CharField(max_length=20, choices=CategoriaPlantilla.choices)
    categoria_anterior = models.CharField(max_length=20, choices=CategoriaPlantilla.choices, blank=True)
    recategorizada_en = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=EstadoPlantilla.choices, default=EstadoPlantilla.PENDING)
    motivo_rechazo = models.CharField(max_length=200, blank=True)
    componentes = models.JSONField(default=list, blank=True)
    uso = models.CharField(max_length=30, choices=UsoPlantilla.choices, blank=True)
    sincronizada_en = models.DateTimeField(null=True, blank=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["nombre", "idioma"], name="plantilla_whatsapp_nombre_idioma_unica"),
        ]
        ordering = ["nombre", "idioma"]

    def __str__(self):
        return f"{self.nombre} ({self.idioma})"


class MensajeWhatsApp(models.Model):
    wamid = models.CharField(max_length=128, unique=True, null=True, blank=True)
    direccion = models.CharField(max_length=10, choices=DireccionMensaje.choices)
    telefono = models.CharField(max_length=20, blank=True)
    bsuid = models.CharField(max_length=128, blank=True, db_index=True)
    persona = models.ForeignKey(
        "padron.Persona",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mensajes_whatsapp",
    )
    tipo = models.CharField(max_length=10, choices=TipoMensaje.choices, default=TipoMensaje.OTHER)
    plantilla = models.ForeignKey(
        PlantillaWhatsApp,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mensajes",
    )
    contenido = models.JSONField(default=dict, blank=True)
    estado = models.CharField(max_length=10, choices=EstadoMensaje.choices, default=EstadoMensaje.PENDIENTE)
    error_codigo = models.CharField(max_length=20, blank=True)
    error_detalle = models.TextField(blank=True)
    categoria_tarifa = models.CharField(max_length=30, blank=True)
    tipo_tarifa = models.CharField(max_length=30, blank=True)
    envio_notificacion = models.ForeignKey(
        "comunicaciones.EnvioNotificacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mensajes_whatsapp",
    )
    procesado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(default=timezone.now)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["direccion", "procesado_en"], name="mensaje_wa_dir_procesado"),
            models.Index(fields=["telefono", "direccion", "creado_en"], name="mensaje_wa_tel_dir_fecha"),
            models.Index(fields=["bsuid", "direccion", "creado_en"], name="mensaje_wa_bsuid_dir_fecha"),
        ]
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.get_direccion_display()} {self.telefono or self.bsuid} {self.get_estado_display()}"


class EstadoComprobanteTransferencia(models.TextChoices):
    RECIBIDO = "RECIBIDO", "Recibido"
    PROCESANDO = "PROCESANDO", "Procesando"
    PENDIENTE_APROBACION = "PENDIENTE_APROBACION", "Pendiente de aprobación"
    DUPLICADO = "DUPLICADO", "Duplicado"
    APROBADO = "APROBADO", "Aprobado"
    RECHAZADO = "RECHAZADO", "Rechazado"
    NO_ES_COMPROBANTE = "NO_ES_COMPROBANTE", "No es un comprobante"


def receipt_upload_path(instance, filename):
    return f"comprobantes_whatsapp/{timezone.localdate():%Y/%m}/{filename}"


class ComprobanteTransferencia(models.Model):
    mensaje = models.ForeignKey(MensajeWhatsApp, on_delete=models.PROTECT, related_name="comprobantes")
    telefono = models.CharField(max_length=20, blank=True)
    bsuid = models.CharField(max_length=128, blank=True, db_index=True)
    archivo = models.FileField(upload_to=receipt_upload_path, max_length=255, blank=True)
    hash_archivo = models.CharField(max_length=64, blank=True, db_index=True)
    tipo_mime = models.CharField(max_length=100, blank=True)
    estado = models.CharField(
        max_length=25,
        choices=EstadoComprobanteTransferencia.choices,
        default=EstadoComprobanteTransferencia.RECIBIDO,
    )
    datos_extraidos = models.JSONField(default=dict, blank=True)
    monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    fecha_operacion = models.DateField(null=True, blank=True)
    numero_operacion = models.CharField(max_length=100, blank=True, db_index=True)
    cuit_origen = models.CharField(max_length=20, blank=True)
    nombre_origen = models.CharField(max_length=150, blank=True)
    banco_origen = models.CharField(max_length=100, blank=True)
    cuenta_destino = models.CharField(max_length=60, blank=True)
    confianza = models.DecimalField(max_digits=4, decimal_places=3, null=True, blank=True)
    proveedor_lectura = models.CharField(max_length=30, blank=True)
    socios_sugeridos = models.JSONField(default=list, blank=True)
    advertencias = models.JSONField(default=list, blank=True)
    observaciones = models.JSONField(null=True, blank=True)
    acuse_enviado_en = models.DateTimeField(null=True, blank=True)
    duplicado_de = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="duplicados")
    pagos = models.ManyToManyField("finanzas.Pago", blank=True, related_name="comprobantes_whatsapp")
    socios = models.ManyToManyField("padron.Socio", blank=True, related_name="comprobantes_whatsapp")
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="comprobantes_whatsapp_resueltos"
    )
    resuelto_en = models.DateTimeField(null=True, blank=True)
    motivo_rechazo = models.CharField(max_length=300, blank=True)
    archivo_eliminado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(default=timezone.now)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]
        indexes = [models.Index(fields=["estado", "creado_en"], name="comprobante_wa_estado_fecha")]

    def __str__(self):
        return f"Comprobante WhatsApp #{self.pk} ({self.get_estado_display()})"

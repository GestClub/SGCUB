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
    creado_en = models.DateTimeField(default=timezone.now)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["telefono", "direccion", "creado_en"], name="mensaje_wa_tel_dir_fecha"),
            models.Index(fields=["bsuid", "direccion", "creado_en"], name="mensaje_wa_bsuid_dir_fecha"),
        ]
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.get_direccion_display()} {self.telefono or self.bsuid} {self.get_estado_display()}"

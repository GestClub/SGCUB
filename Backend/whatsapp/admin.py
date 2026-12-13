from django.contrib import admin

from .models import ComprobanteTransferencia, MensajeWhatsApp, PlantillaWhatsApp


@admin.register(PlantillaWhatsApp)
class PlantillaWhatsAppAdmin(admin.ModelAdmin):
    list_display = ("nombre", "idioma", "categoria", "estado", "uso", "sincronizada_en")
    list_filter = ("estado", "categoria", "uso")
    search_fields = ("nombre",)


@admin.register(MensajeWhatsApp)
class MensajeWhatsAppAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "direccion", "telefono", "bsuid", "tipo", "estado", "categoria_tarifa")
    list_filter = ("direccion", "tipo", "estado")
    search_fields = ("wamid", "telefono", "bsuid")
    raw_id_fields = ("persona", "envio_notificacion", "plantilla")


@admin.register(ComprobanteTransferencia)
class ComprobanteTransferenciaAdmin(admin.ModelAdmin):
    list_display = ("id", "creado_en", "telefono", "monto", "numero_operacion", "estado")
    list_filter = ("estado",)
    search_fields = ("telefono", "numero_operacion", "nombre_origen", "cuit_origen")

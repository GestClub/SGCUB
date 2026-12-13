import hashlib
import hmac
import logging
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from comunicaciones.models import EstadoNotificacion

from .client import describe_error
from .models import (
    CategoriaPlantilla,
    DireccionMensaje,
    EstadoMensaje,
    EstadoPlantilla,
    MensajeWhatsApp,
    PlantillaWhatsApp,
    TipoMensaje,
)
from .phones import clean_wa_id, find_persona_by_phone

logger = logging.getLogger(__name__)

STATUS_MAP = {
    "sent": EstadoMensaje.ENVIADO,
    "delivered": EstadoMensaje.ENTREGADO,
    "read": EstadoMensaje.LEIDO,
    "failed": EstadoMensaje.FALLIDO,
}

STATUS_RANK = {
    EstadoMensaje.PENDIENTE: 0,
    EstadoMensaje.ACEPTADO: 1,
    EstadoMensaje.ENVIADO: 2,
    EstadoMensaje.ENTREGADO: 3,
    EstadoMensaje.LEIDO: 4,
}

MESSAGE_TYPES = {
    "text": TipoMensaje.TEXT,
    "image": TipoMensaje.IMAGE,
    "document": TipoMensaje.DOCUMENT,
    "audio": TipoMensaje.AUDIO,
}

TEMPLATE_EVENTS = {
    "APPROVED": EstadoPlantilla.APPROVED,
    "PENDING": EstadoPlantilla.PENDING,
    "REJECTED": EstadoPlantilla.REJECTED,
    "PAUSED": EstadoPlantilla.PAUSED,
    "DISABLED": EstadoPlantilla.DISABLED,
    "FLAGGED": EstadoPlantilla.PAUSED,
    "PENDING_DELETION": EstadoPlantilla.DISABLED,
    "DELETED": EstadoPlantilla.DISABLED,
}


def verify_signature(raw_body, signature_header, secret=None):
    secret = settings.WHATSAPP_APP_SECRET if secret is None else secret
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.split("=", 1)[1])


def _from_timestamp(value):
    try:
        return datetime.fromtimestamp(int(value), tz=dt_timezone.utc)
    except (TypeError, ValueError):
        return timezone.now()


def handle_payload(payload):
    result = {"mensajes": [], "estados": 0, "plantillas": 0}
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            field = change.get("field")
            value = change.get("value") or {}
            if field == "messages":
                result["mensajes"].extend(_handle_messages(value))
                result["estados"] += _handle_statuses(value)
            elif field == "message_template_status_update":
                result["plantillas"] += _handle_template_status(value)
            elif field == "template_category_update":
                result["plantillas"] += _handle_template_category(value)
            elif field == "phone_number_quality_update":
                logger.warning("WhatsApp: cambio de calidad o límite del número: %s", value)
    return result


def _contact_index(value):
    index = {}
    for contact in value.get("contacts") or []:
        for key in (contact.get("wa_id"), contact.get("user_id")):
            if key:
                index[key] = contact
    return index


def _handle_messages(value):
    contacts = _contact_index(value)
    created = []
    for message in value.get("messages") or []:
        wamid = message.get("id")
        if not wamid or MensajeWhatsApp.objects.filter(wamid=wamid).exists():
            continue
        telefono = clean_wa_id(message.get("from"))
        bsuid = message.get("from_user_id") or ""
        contact = contacts.get(telefono) or contacts.get(bsuid) or {}
        if not telefono:
            telefono = clean_wa_id(contact.get("wa_id"))
        if not bsuid:
            bsuid = contact.get("user_id") or ""
        contenido = dict(message)
        profile_name = (contact.get("profile") or {}).get("name")
        if profile_name:
            contenido["profile_name"] = profile_name
        try:
            with transaction.atomic():
                mensaje = MensajeWhatsApp.objects.create(
                    wamid=wamid,
                    direccion=DireccionMensaje.ENTRANTE,
                    telefono=telefono,
                    bsuid=bsuid,
                    persona=find_persona_by_phone(telefono) if telefono else None,
                    tipo=MESSAGE_TYPES.get(message.get("type"), TipoMensaje.OTHER),
                    contenido=contenido,
                    estado=EstadoMensaje.RECIBIDO,
                    creado_en=_from_timestamp(message.get("timestamp")),
                )
        except IntegrityError:
            continue
        created.append(mensaje.pk)
    return created


def _handle_statuses(value):
    updated = 0
    for status in value.get("statuses") or []:
        nuevo = STATUS_MAP.get(status.get("status"))
        if not nuevo:
            continue
        with transaction.atomic():
            mensaje = (
                MensajeWhatsApp.objects.select_for_update(of=("self",))
                .select_related("envio_notificacion")
                .filter(wamid=status.get("id"))
                .first()
            )
            if not mensaje:
                continue
            _apply_status(mensaje, nuevo, status)
            updated += 1
    return updated


def _apply_status(mensaje, nuevo, status):
    fields = ["estado", "actualizado_en"]
    if nuevo == EstadoMensaje.FALLIDO:
        error = (status.get("errors") or [{}])[0]
        mensaje.error_codigo = str(error.get("code") or "")
        detalle = (error.get("error_data") or {}).get("details") or error.get("message") or error.get("title") or ""
        mensaje.error_detalle = describe_error(error.get("code"), detalle)
        fields += ["error_codigo", "error_detalle"]
        mensaje.estado = nuevo
    elif STATUS_RANK.get(nuevo, 0) > STATUS_RANK.get(mensaje.estado, -1):
        mensaje.estado = nuevo
    pricing = status.get("pricing") or {}
    if pricing.get("category"):
        mensaje.categoria_tarifa = pricing["category"]
        fields.append("categoria_tarifa")
    if pricing.get("type") or pricing.get("pricing_model"):
        mensaje.tipo_tarifa = pricing.get("type") or pricing.get("pricing_model")
        fields.append("tipo_tarifa")
    if not mensaje.bsuid and status.get("recipient_user_id"):
        mensaje.bsuid = status["recipient_user_id"]
        fields.append("bsuid")
    mensaje.save(update_fields=fields)
    _sync_envio(mensaje, status)


def _sync_envio(mensaje, status):
    envio = mensaje.envio_notificacion
    if not envio:
        return
    if mensaje.estado == EstadoMensaje.FALLIDO:
        envio.estado = EstadoNotificacion.FALLIDA
        envio.detalle_fallo = mensaje.error_detalle
        envio.save(update_fields=["estado", "detalle_fallo"])
    elif mensaje.estado in (EstadoMensaje.ENVIADO, EstadoMensaje.ENTREGADO, EstadoMensaje.LEIDO):
        envio.estado = EstadoNotificacion.ENVIADA
        envio.detalle_fallo = None
        envio.fecha_envio = envio.fecha_envio or _from_timestamp(status.get("timestamp"))
        envio.save(update_fields=["estado", "detalle_fallo", "fecha_envio"])


def _find_template(value):
    meta_id = str(value.get("message_template_id") or "")
    if meta_id:
        plantilla = PlantillaWhatsApp.objects.filter(meta_id=meta_id).first()
        if plantilla:
            return plantilla
    nombre = value.get("message_template_name")
    idioma = value.get("message_template_language")
    if nombre and idioma:
        return PlantillaWhatsApp.objects.filter(nombre=nombre, idioma=idioma).first()
    return None


def _handle_template_status(value):
    plantilla = _find_template(value)
    estado = TEMPLATE_EVENTS.get(str(value.get("event") or "").upper())
    if not plantilla or not estado:
        return 0
    plantilla.estado = estado
    plantilla.motivo_rechazo = "" if estado == EstadoPlantilla.APPROVED else str(value.get("reason") or "")[:200]
    if str(value.get("reason") or "").upper() == "NONE":
        plantilla.motivo_rechazo = ""
    plantilla.save(update_fields=["estado", "motivo_rechazo", "actualizada_en"])
    return 1


def apply_category(plantilla, nueva, previa=None):
    nueva = str(nueva or "").upper()
    if nueva not in CategoriaPlantilla.values or nueva == plantilla.categoria:
        return False
    plantilla.categoria_anterior = str(previa or plantilla.categoria or "").upper()
    plantilla.categoria = nueva
    plantilla.recategorizada_en = timezone.now()
    return True


def _handle_template_category(value):
    plantilla = _find_template(value)
    if not plantilla:
        return 0
    nueva = value.get("new_category") or value.get("correct_category")
    if not apply_category(plantilla, nueva, value.get("previous_category")):
        return 0
    if plantilla.categoria == CategoriaPlantilla.MARKETING and plantilla.categoria_anterior == CategoriaPlantilla.UTILITY:
        logger.warning("WhatsApp: la plantilla %s pasó de utilidad a marketing", plantilla)
    plantilla.save(update_fields=["categoria", "categoria_anterior", "recategorizada_en", "actualizada_en"])
    return 1

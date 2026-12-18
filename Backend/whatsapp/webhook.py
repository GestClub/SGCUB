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
    result = {"messages": [], "statuses": 0, "templates": 0}
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            field = change.get("field")
            value = change.get("value") or {}
            if field == "messages":
                result["messages"].extend(_handle_messages(value))
                result["statuses"] += _handle_statuses(value)
            elif field == "message_template_status_update":
                result["templates"] += _handle_template_status(value)
            elif field == "template_category_update":
                result["templates"] += _handle_template_category(value)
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
        phone = clean_wa_id(message.get("from"))
        bsuid = message.get("from_user_id") or ""
        contact = contacts.get(phone) or contacts.get(bsuid) or {}
        if not phone:
            phone = clean_wa_id(contact.get("wa_id"))
        if not bsuid:
            bsuid = contact.get("user_id") or ""
        content = dict(message)
        profile_name = (contact.get("profile") or {}).get("name")
        if profile_name:
            content["profile_name"] = profile_name
        try:
            with transaction.atomic():
                record = MensajeWhatsApp.objects.create(
                    wamid=wamid,
                    direccion=DireccionMensaje.ENTRANTE,
                    telefono=phone,
                    bsuid=bsuid,
                    persona=find_persona_by_phone(phone) if phone else None,
                    tipo=MESSAGE_TYPES.get(message.get("type"), TipoMensaje.OTHER),
                    contenido=content,
                    estado=EstadoMensaje.RECIBIDO,
                    creado_en=_from_timestamp(message.get("timestamp")),
                )
        except IntegrityError:
            continue
        created.append(record.pk)
    return created


def _handle_statuses(value):
    updated = 0
    for status in value.get("statuses") or []:
        new_state = STATUS_MAP.get(status.get("status"))
        if not new_state:
            continue
        with transaction.atomic():
            record = (
                MensajeWhatsApp.objects.select_for_update(of=("self",))
                .select_related("envio_notificacion")
                .filter(wamid=status.get("id"))
                .first()
            )
            if not record:
                continue
            _apply_status(record, new_state, status)
            updated += 1
    return updated


def _apply_status(record, new_state, status):
    fields = ["estado", "actualizado_en"]
    if new_state == EstadoMensaje.FALLIDO:
        error = (status.get("errors") or [{}])[0]
        record.error_codigo = str(error.get("code") or "")
        detail = (error.get("error_data") or {}).get("details") or error.get("message") or error.get("title") or ""
        record.error_detalle = describe_error(error.get("code"), detail)
        fields += ["error_codigo", "error_detalle"]
        record.estado = new_state
    elif STATUS_RANK.get(new_state, 0) > STATUS_RANK.get(record.estado, -1):
        record.estado = new_state
    pricing = status.get("pricing") or {}
    if pricing.get("category"):
        record.categoria_tarifa = pricing["category"]
        fields.append("categoria_tarifa")
    if pricing.get("type") or pricing.get("pricing_model"):
        record.tipo_tarifa = pricing.get("type") or pricing.get("pricing_model")
        fields.append("tipo_tarifa")
    if not record.bsuid and status.get("recipient_user_id"):
        record.bsuid = status["recipient_user_id"]
        fields.append("bsuid")
    record.save(update_fields=fields)
    _sync_delivery(record, status)


def _sync_delivery(record, status):
    delivery = record.envio_notificacion
    if not delivery:
        return
    if record.estado == EstadoMensaje.FALLIDO:
        delivery.estado = EstadoNotificacion.FALLIDA
        delivery.detalle_fallo = record.error_detalle
        delivery.save(update_fields=["estado", "detalle_fallo"])
    elif record.estado in (EstadoMensaje.ENVIADO, EstadoMensaje.ENTREGADO, EstadoMensaje.LEIDO):
        delivery.estado = EstadoNotificacion.ENVIADA
        delivery.detalle_fallo = None
        delivery.fecha_envio = delivery.fecha_envio or _from_timestamp(status.get("timestamp"))
        delivery.save(update_fields=["estado", "detalle_fallo", "fecha_envio"])


def _find_template(value):
    meta_id = str(value.get("message_template_id") or "")
    if meta_id:
        template = PlantillaWhatsApp.objects.filter(meta_id=meta_id).first()
        if template:
            return template
    name = value.get("message_template_name")
    language = value.get("message_template_language")
    if name and language:
        return PlantillaWhatsApp.objects.filter(nombre=name, idioma=language).first()
    return None


def _handle_template_status(value):
    template = _find_template(value)
    state = TEMPLATE_EVENTS.get(str(value.get("event") or "").upper())
    if not template or not state:
        return 0
    template.estado = state
    template.motivo_rechazo = "" if state == EstadoPlantilla.APPROVED else str(value.get("reason") or "")[:200]
    if str(value.get("reason") or "").upper() == "NONE":
        template.motivo_rechazo = ""
    template.save(update_fields=["estado", "motivo_rechazo", "actualizada_en"])
    return 1


def apply_category(template, new_category, previous_category=None):
    new_category = str(new_category or "").upper()
    if new_category not in CategoriaPlantilla.values or new_category == template.categoria:
        return False
    template.categoria_anterior = str(previous_category or template.categoria or "").upper()
    template.categoria = new_category
    template.recategorizada_en = timezone.now()
    return True


def _handle_template_category(value):
    template = _find_template(value)
    if not template:
        return 0
    new_category = value.get("new_category") or value.get("correct_category")
    if not apply_category(template, new_category, value.get("previous_category")):
        return 0
    if template.categoria == CategoriaPlantilla.MARKETING and template.categoria_anterior == CategoriaPlantilla.UTILITY:
        logger.warning("WhatsApp: la plantilla %s pasó de utilidad a marketing", template)
    template.save(update_fields=["categoria", "categoria_anterior", "recategorizada_en", "actualizada_en"])
    return 1

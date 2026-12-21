from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from .client import WhatsAppClient, WhatsAppError
from .models import (
    DireccionMensaje,
    EstadoMensaje,
    EstadoPlantilla,
    MensajeWhatsApp,
    PlantillaWhatsApp,
    TipoMensaje,
    UsoPlantilla,
)
from .phones import clean_wa_id, find_persona_by_phone, phone_key
from .webhook import apply_category

SERVICE_WINDOW = timedelta(hours=24)

DEFAULT_USES = {
    "recibo_de_pago": UsoPlantilla.RECIBO_PAGO,
    "aviso_vencimiento_cuota": UsoPlantilla.RECORDATORIO_CUOTA,
    "documentacion_por_vencer": UsoPlantilla.DOCUMENTACION_POR_VENCER,
    "aviso_cuotas_vencidas": UsoPlantilla.CUOTAS_VENCIDAS,
    "aviso_deuda": UsoPlantilla.DEUDA,
    "documentacion_vencida": UsoPlantilla.DOCUMENTACION_VENCIDA,
    "documentacion_pendiente": UsoPlantilla.DOCUMENTACION_PENDIENTE,
    "comprobante_rechazado": UsoPlantilla.COMPROBANTE_RECHAZADO,
    "comunicado_general": UsoPlantilla.COMUNICADO,
}


def _send_and_record(to, message_type, content, send, person=None, template=None, delivery=None):
    phone = clean_wa_id(to)
    record = MensajeWhatsApp.objects.create(
        direccion=DireccionMensaje.SALIENTE,
        telefono=phone,
        persona=person or find_persona_by_phone(phone),
        tipo=message_type,
        plantilla=template,
        contenido=content,
        estado=EstadoMensaje.PENDIENTE,
        envio_notificacion=delivery,
    )
    try:
        wamid = send()
    except WhatsAppError as exc:
        record.estado = EstadoMensaje.FALLIDO
        record.error_codigo = str(exc.code or "")
        record.error_detalle = exc.user_message
        record.save(update_fields=["estado", "error_codigo", "error_detalle", "actualizado_en"])
        raise
    record.wamid = wamid
    record.estado = EstadoMensaje.ACEPTADO
    record.save(update_fields=["wamid", "estado", "actualizado_en"])
    return record


def send_text_message(to, body, client=None, reply_kind="", **kwargs):
    client = client or WhatsAppClient()
    content = {"text": body, "respuesta": reply_kind} if reply_kind else {"text": body}
    return _send_and_record(
        to, TipoMensaje.TEXT, content, lambda: client.send_text(clean_wa_id(to), body), **kwargs
    )


def send_template_message(to, template, body_params=None, header_document=None, client=None, **kwargs):
    client = client or WhatsAppClient()
    content = {"template": template.nombre, "language": template.idioma, "params": list(body_params or [])}
    return _send_and_record(
        to,
        TipoMensaje.TEMPLATE,
        content,
        lambda: client.send_template(
            clean_wa_id(to), template.nombre, template.idioma, body_params, header_document
        ),
        template=template,
        **kwargs,
    )


def send_document_message(to, document, caption="", client=None, **kwargs):
    client = client or WhatsAppClient()
    filename, file_bytes, mime_type = document
    content = {"filename": filename, "caption": caption}

    def send():
        media_id = client.upload_media(file_bytes, mime_type, filename)
        return client.send_document(clean_wa_id(to), media_id, filename, caption)

    return _send_and_record(to, TipoMensaje.DOCUMENT, content, send, **kwargs)


def is_service_window_open(phone="", bsuid="", now=None):
    now = now or timezone.now()
    key = phone_key(phone)
    query = Q()
    if key:
        query |= Q(telefono__endswith=key)
    if bsuid:
        query |= Q(bsuid=bsuid)
    if not query:
        return False
    return MensajeWhatsApp.objects.filter(
        query, direccion=DireccionMensaje.ENTRANTE, creado_en__gte=now - SERVICE_WINDOW
    ).exists()


SAMPLE_TEMPLATE_NAME = "hello_world"
SAMPLE_TEMPLATE_PREFIX = "jaspers"


def is_sample_template(name):
    name = str(name or "").lower()
    return name == SAMPLE_TEMPLATE_NAME or SAMPLE_TEMPLATE_PREFIX in name


def visible_templates():
    return PlantillaWhatsApp.objects.exclude(
        Q(nombre__iexact=SAMPLE_TEMPLATE_NAME) | Q(nombre__icontains=SAMPLE_TEMPLATE_PREFIX)
    )


def approved_template(usage):
    return (
        PlantillaWhatsApp.objects.filter(uso=usage, estado=EstadoPlantilla.APPROVED)
        .order_by("-sincronizada_en", "pk")
        .first()
    )


def has_document_header(template):
    return any(
        str(component.get("type", "")).upper() == "HEADER" and str(component.get("format", "")).upper() == "DOCUMENT"
        for component in template.componentes or []
    )


def sync_templates(client=None):
    client = client or WhatsAppClient()
    now = timezone.now()
    seen = set()
    for item in client.list_templates():
        name = item.get("name")
        language = item.get("language")
        if not name or not language or is_sample_template(name):
            continue
        template, created = PlantillaWhatsApp.objects.get_or_create(
            nombre=name,
            idioma=language,
            defaults={"categoria": str(item.get("category") or "").upper(), "uso": DEFAULT_USES.get(name, "")},
        )
        if not created:
            apply_category(template, item.get("category"))
        template.meta_id = str(item.get("id") or "")
        state = str(item.get("status") or "").upper()
        template.estado = state if state in EstadoPlantilla.values else EstadoPlantilla.DISABLED
        reason = str(item.get("rejected_reason") or "")
        template.motivo_rechazo = "" if reason.upper() == "NONE" else reason[:200]
        template.componentes = item.get("components") or []
        template.sincronizada_en = now
        template.save()
        seen.add(template.pk)
    missing = visible_templates().exclude(pk__in=seen).exclude(estado=EstadoPlantilla.DISABLED)
    removed = missing.update(estado=EstadoPlantilla.DISABLED, sincronizada_en=now)
    return {"sincronizadas": len(seen), "deshabilitadas": removed}


def month_start():
    return timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def monthly_spending(client):
    start = month_start()
    analytics = client.get_pricing_analytics(start.timestamp(), timezone.now().timestamp())
    groups = {}
    for point in analytics["points"]:
        key = (str(point.get("pricing_category") or "").lower(), str(point.get("pricing_type") or "").lower())
        group = groups.setdefault(key, {"categoria": key[0], "tipo": key[1], "mensajes": 0, "costo": Decimal("0")})
        group["mensajes"] += int(point.get("volume") or 0)
        group["costo"] += Decimal(str(point.get("cost") or 0))
    rows = sorted(groups.values(), key=lambda row: (-row["costo"], row["categoria"], row["tipo"]))
    return {
        "desde": start.date(),
        "moneda": analytics["currency"],
        "total": str(sum((row["costo"] for row in rows), Decimal("0"))),
        "mensajes": sum(row["mensajes"] for row in rows),
        "detalle": [{**row, "costo": str(row["costo"])} for row in rows],
    }


def integration_status(client=None):
    client = client or WhatsAppClient()
    configured = client.is_configured()
    data = {
        "configurado": configured,
        "numero": None,
        "cuenta": None,
        "error": "",
        "gasto_mes": None,
        "gasto_mes_error": "",
    }
    if configured:
        try:
            data["numero"] = client.get_phone_number_status()
            data["cuenta"] = client.get_account_status()
        except WhatsAppError as exc:
            data["error"] = exc.user_message
        try:
            data["gasto_mes"] = monthly_spending(client)
        except WhatsAppError as exc:
            data["gasto_mes_error"] = exc.user_message
    data["bloqueos"] = health_problems((data["cuenta"] or {}).get("health_status"))
    return data


def health_problems(health_status):
    problems = []
    for entity in (health_status or {}).get("entities") or []:
        for error in entity.get("errors") or []:
            problems.append(
                {
                    "entidad": entity.get("entity_type", ""),
                    "codigo": error.get("error_code"),
                    "descripcion": error.get("error_description", ""),
                    "solucion": error.get("possible_solution", ""),
                }
            )
    return problems

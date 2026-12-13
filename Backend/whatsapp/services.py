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
from .phones import clean_wa_id, find_persona_by_phone
from .webhook import apply_category

DEFAULT_USES = {
    "recibo_pago": UsoPlantilla.RECIBO_PAGO,
    "recordatorio_vencimiento_cuota": UsoPlantilla.RECORDATORIO_CUOTA,
    "documentacion_por_vencer": UsoPlantilla.DOCUMENTACION_POR_VENCER,
    "aviso_cuotas_vencidas": UsoPlantilla.CUOTAS_VENCIDAS,
    "aviso_deuda": UsoPlantilla.DEUDA,
    "documentacion_vencida": UsoPlantilla.DOCUMENTACION_VENCIDA,
    "comprobante_rechazado": UsoPlantilla.COMPROBANTE_RECHAZADO,
    "comunicado_general": UsoPlantilla.COMUNICADO,
}


def _send_and_record(to, tipo, contenido, send, persona=None, plantilla=None, envio=None):
    telefono = clean_wa_id(to)
    mensaje = MensajeWhatsApp.objects.create(
        direccion=DireccionMensaje.SALIENTE,
        telefono=telefono,
        persona=persona or find_persona_by_phone(telefono),
        tipo=tipo,
        plantilla=plantilla,
        contenido=contenido,
        estado=EstadoMensaje.PENDIENTE,
        envio_notificacion=envio,
    )
    try:
        wamid = send()
    except WhatsAppError as exc:
        mensaje.estado = EstadoMensaje.FALLIDO
        mensaje.error_codigo = str(exc.code or "")
        mensaje.error_detalle = exc.user_message
        mensaje.save(update_fields=["estado", "error_codigo", "error_detalle", "actualizado_en"])
        raise
    mensaje.wamid = wamid
    mensaje.estado = EstadoMensaje.ACEPTADO
    mensaje.save(update_fields=["wamid", "estado", "actualizado_en"])
    return mensaje


def send_text_message(to, body, client=None, **kwargs):
    client = client or WhatsAppClient()
    return _send_and_record(
        to, TipoMensaje.TEXT, {"text": body}, lambda: client.send_text(clean_wa_id(to), body), **kwargs
    )


def send_template_message(to, plantilla, body_params=None, header_document=None, client=None, **kwargs):
    client = client or WhatsAppClient()
    contenido = {"template": plantilla.nombre, "language": plantilla.idioma, "params": list(body_params or [])}
    return _send_and_record(
        to,
        TipoMensaje.TEMPLATE,
        contenido,
        lambda: client.send_template(
            clean_wa_id(to), plantilla.nombre, plantilla.idioma, body_params, header_document
        ),
        plantilla=plantilla,
        **kwargs,
    )


def sync_templates(client=None):
    client = client or WhatsAppClient()
    now = timezone.now()
    seen = set()
    for item in client.list_templates():
        nombre = item.get("name")
        idioma = item.get("language")
        if not nombre or not idioma:
            continue
        plantilla, created = PlantillaWhatsApp.objects.get_or_create(
            nombre=nombre,
            idioma=idioma,
            defaults={"categoria": str(item.get("category") or "").upper(), "uso": DEFAULT_USES.get(nombre, "")},
        )
        if not created:
            apply_category(plantilla, item.get("category"))
        plantilla.meta_id = str(item.get("id") or "")
        estado = str(item.get("status") or "").upper()
        plantilla.estado = estado if estado in EstadoPlantilla.values else EstadoPlantilla.DISABLED
        motivo = str(item.get("rejected_reason") or "")
        plantilla.motivo_rechazo = "" if motivo.upper() == "NONE" else motivo[:200]
        plantilla.componentes = item.get("components") or []
        plantilla.sincronizada_en = now
        plantilla.save()
        seen.add(plantilla.pk)
    missing = PlantillaWhatsApp.objects.exclude(pk__in=seen).exclude(estado=EstadoPlantilla.DISABLED)
    removed = missing.update(estado=EstadoPlantilla.DISABLED, sincronizada_en=now)
    return {"sincronizadas": len(seen), "deshabilitadas": removed}


def service_messages_this_month():
    start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return MensajeWhatsApp.objects.filter(
        direccion=DireccionMensaje.SALIENTE,
        plantilla__isnull=True,
        creado_en__gte=start,
        estado__in=[EstadoMensaje.ENTREGADO, EstadoMensaje.LEIDO],
    ).count()


def integration_status(client=None):
    client = client or WhatsAppClient()
    configured = client.is_configured()
    data = {
        "configurado": configured,
        "numero": None,
        "cuenta": None,
        "error": "",
        "servicio_mes": service_messages_this_month(),
        "servicio_cupo_gratis": 1000,
    }
    if configured:
        try:
            data["numero"] = client.get_phone_number_status()
            data["cuenta"] = client.get_account_status()
        except WhatsAppError as exc:
            data["error"] = exc.user_message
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

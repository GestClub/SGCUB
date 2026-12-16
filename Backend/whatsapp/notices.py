from django.db import transaction

from comunicaciones.mail_queue import refresh_notification_state
from comunicaciones.models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoNotificacion,
    Notificacion,
    OrigenNotificacion,
    PrioridadEnvio,
    TipoNotificacion,
)
from comunicaciones.services import full_name
from configuracion.models import ConfiguracionGeneral
from finanzas.models import Cuota
from padron.models import Socio

from .contacts import resolve_whatsapp_contact
from .messages import NoticeUnavailable, build_message
from .models import UsoPlantilla
from .queue import request_dispatch, whatsapp_available
from .services import approved_template

MANUAL_USES = (
    UsoPlantilla.RECORDATORIO_CUOTA,
    UsoPlantilla.CUOTAS_VENCIDAS,
    UsoPlantilla.DEUDA,
    UsoPlantilla.DOCUMENTACION_PENDIENTE,
    UsoPlantilla.DOCUMENTACION_POR_VENCER,
    UsoPlantilla.DOCUMENTACION_VENCIDA,
    UsoPlantilla.COMUNICADO,
)
ANNOUNCEMENT_MAX_LENGTH = 1000


class NoticeError(ValueError):
    pass


def notices_enabled(configuration=None):
    configuration = configuration or ConfiguracionGeneral.load()
    return configuration.mostrar_whatsapp_en_notificar and whatsapp_available(configuration)


def clean_announcement(usage, text):
    text = str(text or "").strip()
    if usage != UsoPlantilla.COMUNICADO:
        return ""
    if not text:
        raise NoticeError("Escribí el texto del comunicado.")
    if len(text) > ANNOUNCEMENT_MAX_LENGTH:
        raise NoticeError(f"El comunicado no puede superar los {ANNOUNCEMENT_MAX_LENGTH} caracteres.")
    return text


def notice_targets(usage, socio_ids=(), cuota_ids=()):
    if usage not in MANUAL_USES:
        raise NoticeError("Elegí un aviso válido.")
    cuotas = list(
        Cuota.objects.filter(pk__in=cuota_ids).select_related("movimiento__cuenta_corriente__socio__persona")
    )
    if usage == UsoPlantilla.RECORDATORIO_CUOTA:
        if not cuotas:
            raise NoticeError("Elegí las cuotas a recordar.")
        return [(cuota.movimiento.cuenta_corriente.socio, cuota) for cuota in cuotas]
    ids = set(socio_ids) | {cuota.movimiento.cuenta_corriente.socio_id for cuota in cuotas}
    if not ids:
        raise NoticeError("Elegí al menos un socio.")
    return [(socio, None) for socio in Socio.objects.filter(pk__in=ids).select_related("persona")]


def notice_priority(usage):
    return PrioridadEnvio.MASIVA if usage == UsoPlantilla.COMUNICADO else PrioridadEnvio.ALTA


def prepare_notice(usage, socio_ids=(), cuota_ids=(), text=""):
    text = clean_announcement(usage, text)
    recipients, excluded = [], []
    for socio, cuota in notice_targets(usage, socio_ids, cuota_ids):
        base = {"socio": socio.pk, "cuota": cuota.pk if cuota else None, "nombre": full_name(socio.persona)}
        contact = resolve_whatsapp_contact(socio)
        if not contact.phone:
            excluded.append({**base, "motivo": contact.motivo})
            continue
        delivery = EnvioNotificacion(
            socio=socio,
            cuota=cuota,
            canal=CanalNotificacion.WHATSAPP,
            estado=EstadoNotificacion.PROGRAMADA,
            prioridad=notice_priority(usage),
            datos_whatsapp={
                "telefono": contact.phone,
                "persona_id": contact.persona.pk,
                "nombre": contact.nombre,
                "destinatario": contact.destinatario,
                "uso": usage,
                **({"texto": text} if text else {}),
            },
        )
        try:
            message = build_message(delivery)
        except NoticeUnavailable as exc:
            excluded.append({**base, "motivo": str(exc)})
            continue
        recipients.append({
            **base,
            "destinatario": contact.destinatario,
            "telefono": contact.phone,
            "parametros": message.params,
            "texto": message.text,
            "envio": delivery,
        })
    sort_key = lambda item: item["nombre"].lower()
    return sorted(recipients, key=sort_key), sorted(excluded, key=sort_key)


def send_notice(usage, socio_ids=(), cuota_ids=(), user=None, text="", enabled=notices_enabled):
    if not enabled():
        raise NoticeError("Los avisos por WhatsApp no están habilitados.")
    template = approved_template(usage)
    if template is None:
        raise NoticeError(f"No hay una plantilla aprobada para «{UsoPlantilla(usage).label}».")
    recipients, excluded = prepare_notice(usage, socio_ids, cuota_ids, text)
    if not recipients:
        raise NoticeError("Ninguno de los socios puede recibir el aviso por WhatsApp.")
    with transaction.atomic():
        notificacion = Notificacion.objects.create(
            titulo=f"Aviso por WhatsApp: {UsoPlantilla(usage).label}",
            contenido=recipients[0]["texto"],
            estado=EstadoNotificacion.PROGRAMADA,
            origen=OrigenNotificacion.MANUAL,
            tipo=TipoNotificacion.MANUAL,
            usuario=user,
        )
        for recipient in recipients:
            delivery = recipient["envio"]
            delivery.notificacion = notificacion
            delivery.save()
        notificacion.estado = refresh_notification_state(notificacion.pk)
        request_dispatch()
    return notificacion, recipients, excluded

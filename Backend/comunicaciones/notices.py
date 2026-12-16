from django.db import transaction

from .mail_queue import queue_mail, refresh_notification_state, request_mail_dispatch
from .models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoNotificacion,
    Notificacion,
    OrigenNotificacion,
    PlantillaEmail,
    PrioridadEnvio,
    TipoAviso,
    TipoNotificacion,
)
from .services import club_display_name, full_name, personalize, resolve_mail_contact

SETTLED_CLOSING = "Si la situación ya fue normalizada, desestimá este mensaje."
DOCUMENT_CLOSING = "Si ya entregaste la documentación, desestimá este mensaje."
ACCOUNT_CONTACT = "Ante cualquier duda podés acercarte a la secretaría del club o escribirnos por WhatsApp: {enlace}"
DOCUMENT_CONTACT = "Podés presentarla en la secretaría del club o enviarla por WhatsApp: {enlace}"

DEFAULT_EMAIL_TEMPLATES = {
    TipoAviso.RECORDATORIO_CUOTA: (
        "Vencimiento de la cuota de {periodo}",
        "Hola {nombre}!\n\nTe escribimos del {club} para notificarte que la cuota de {periodo} de {socio} "
        "vence el {vencimiento}.\n\nPodés acercarte a la secretaría del club o enviarnos el comprobante de pago "
        f"por WhatsApp: {{enlace}}\n\n{SETTLED_CLOSING}",
    ),
    TipoAviso.CUOTAS_VENCIDAS: (
        "Cuotas vencidas de {socio}",
        "Hola {nombre}!\n\nTe escribimos del {club} para notificarte que {socio} registra {cantidad} cuota(s) "
        f"vencida(s) por un total de ${{monto}}.\n\n{ACCOUNT_CONTACT}\n\n{SETTLED_CLOSING}",
    ),
    TipoAviso.DEUDA: (
        "Saldo pendiente de {socio}",
        "Hola {nombre}!\n\nTe escribimos del {club} para notificarte que {socio} registra un saldo pendiente "
        f"de ${{monto}}.\n\n{ACCOUNT_CONTACT}\n\n{SETTLED_CLOSING}",
    ),
    TipoAviso.DOCUMENTACION_PENDIENTE: (
        "Documentación pendiente de {socio}",
        "Hola {nombre}!\n\nTe escribimos del {club} para recordarte que {socio} tiene la siguiente documentación "
        f"pendiente en el club: {{detalle}}.\n\n{DOCUMENT_CONTACT}\n\n{DOCUMENT_CLOSING}",
    ),
    TipoAviso.DOCUMENTACION_POR_VENCER: (
        "Documentación por vencer de {socio}",
        "Hola {nombre}!\n\nTe escribimos del {club} para notificarte que {socio} tiene la siguiente documentación "
        f"por vencer: {{detalle}}.\n\n{DOCUMENT_CONTACT}\n\n{DOCUMENT_CLOSING}",
    ),
    TipoAviso.DOCUMENTACION_VENCIDA: (
        "Documentación vencida de {socio}",
        "Hola {nombre}!\n\nTe escribimos del {club} para notificarte que {socio} tiene la siguiente documentación "
        f"vencida: {{detalle}}.\n\n{DOCUMENT_CONTACT}\n\n{DOCUMENT_CLOSING}",
    ),
    TipoAviso.COMUNICADO: ("Novedades", "Hola {nombre}!\n\n{texto}"),
}

EMAIL_TEMPLATE_VARIABLES = {
    TipoAviso.RECORDATORIO_CUOTA: ("nombre", "socio", "club", "periodo", "vencimiento", "enlace"),
    TipoAviso.CUOTAS_VENCIDAS: ("nombre", "socio", "club", "cantidad", "monto", "enlace"),
    TipoAviso.DEUDA: ("nombre", "socio", "club", "monto", "enlace"),
    TipoAviso.DOCUMENTACION_PENDIENTE: ("nombre", "socio", "club", "detalle", "enlace"),
    TipoAviso.DOCUMENTACION_POR_VENCER: ("nombre", "socio", "club", "detalle", "enlace"),
    TipoAviso.DOCUMENTACION_VENCIDA: ("nombre", "socio", "club", "detalle", "enlace"),
    TipoAviso.COMUNICADO: ("nombre", "socio", "club", "texto"),
}

SUBJECT_MAX_LENGTH = 150


def email_template(usage):
    subject, body = DEFAULT_EMAIL_TEMPLATES[usage]
    template, _ = PlantillaEmail.objects.get_or_create(uso=usage, defaults={"asunto": subject, "cuerpo": body})
    return template


def email_templates():
    return [email_template(usage) for usage in TipoAviso.values]


def notice_priority(usage):
    return PrioridadEnvio.MASIVA if usage == TipoAviso.COMUNICADO else PrioridadEnvio.ALTA


def email_values(contact, socio, message, text):
    values = {"club": club_display_name(), "nombre": contact.nombre, "socio": full_name(socio.persona)}
    values.update(named_message_values(message))
    if text:
        values["texto"] = text
    return values


def named_message_values(message):
    from whatsapp.messages import named_values

    return named_values(message)


def prepare_email_notice(usage, socio_ids=(), cuota_ids=(), text="", subject=""):
    from whatsapp.messages import NoticeUnavailable, build_message
    from whatsapp.notices import NoticeError, clean_announcement, notice_targets

    text = clean_announcement(usage, text)
    subject = str(subject or "").strip()
    if len(subject) > SUBJECT_MAX_LENGTH:
        raise NoticeError(f"El asunto no puede superar los {SUBJECT_MAX_LENGTH} caracteres.")
    template = email_template(usage)
    recipients, excluded = [], []
    for socio, cuota in notice_targets(usage, socio_ids, cuota_ids):
        base = {"socio": socio.pk, "cuota": cuota.pk if cuota else None, "nombre": full_name(socio.persona)}
        contact = resolve_mail_contact(socio)
        if not contact.email:
            excluded.append({**base, "motivo": contact.motivo})
            continue
        draft = EnvioNotificacion(socio=socio, cuota=cuota, datos_whatsapp={"uso": usage, "texto": text})
        try:
            message = build_message(draft)
        except NoticeUnavailable as exc:
            excluded.append({**base, "motivo": str(exc)})
            continue
        values = email_values(contact, socio, message, text)
        recipients.append({
            **base,
            "destinatario": contact.destinatario,
            "email": contact.email,
            "asunto": personalize(subject or template.asunto, values)[:SUBJECT_MAX_LENGTH],
            "texto": personalize(template.cuerpo, values),
        })
    sort_key = lambda item: item["nombre"].lower()
    return sorted(recipients, key=sort_key), sorted(excluded, key=sort_key)


def send_email_notice(usage, socio_ids=(), cuota_ids=(), user=None, text="", subject=""):
    from whatsapp.notices import NoticeError

    recipients, excluded = prepare_email_notice(usage, socio_ids, cuota_ids, text, subject)
    if not recipients:
        raise NoticeError("Ninguno de los socios puede recibir el aviso por email.")
    with transaction.atomic():
        notificacion = Notificacion.objects.create(
            titulo=f"Aviso por email: {TipoAviso(usage).label}",
            asunto=recipients[0]["asunto"],
            contenido=recipients[0]["texto"],
            estado=EstadoNotificacion.PROGRAMADA,
            origen=OrigenNotificacion.MANUAL,
            tipo=TipoNotificacion.MANUAL,
            usuario=user,
        )
        for recipient in recipients:
            queue_mail(
                notificacion,
                socio_id=recipient["socio"],
                cuota_id=recipient["cuota"],
                prioridad=notice_priority(usage),
                asunto=recipient["asunto"],
                contenido=recipient["texto"],
            )
        notificacion.estado = refresh_notification_state(notificacion.pk)
    request_mail_dispatch()
    return notificacion, recipients, excluded


def whatsapp_notices_available():
    from whatsapp.queue import whatsapp_available

    return whatsapp_available()


def notice_availability(usage):
    from whatsapp.services import approved_template

    channels = {CanalNotificacion.MAIL: ""}
    if not whatsapp_notices_available():
        channels[CanalNotificacion.WHATSAPP] = "WhatsApp no está habilitado."
    elif approved_template(usage) is None:
        channels[CanalNotificacion.WHATSAPP] = "No hay una plantilla de WhatsApp aprobada para este aviso."
    else:
        channels[CanalNotificacion.WHATSAPP] = ""
    return channels


def prepare_notice(channel, usage, socio_ids=(), cuota_ids=(), text="", subject=""):
    from whatsapp.notices import NoticeError, prepare_notice as prepare_whatsapp_notice

    if usage not in TipoAviso.values:
        raise NoticeError("Elegí un aviso válido.")
    if channel == CanalNotificacion.MAIL:
        return prepare_email_notice(usage, socio_ids, cuota_ids, text, subject)
    if channel == CanalNotificacion.WHATSAPP:
        return prepare_whatsapp_notice(usage, socio_ids, cuota_ids, text)
    raise NoticeError("Elegí por qué medio notificar.")


def send_notice(channel, usage, socio_ids=(), cuota_ids=(), user=None, text="", subject=""):
    from whatsapp.notices import NoticeError, send_notice as send_whatsapp_notice

    if usage not in TipoAviso.values:
        raise NoticeError("Elegí un aviso válido.")
    if channel == CanalNotificacion.MAIL:
        return send_email_notice(usage, socio_ids, cuota_ids, user, text, subject)
    if channel == CanalNotificacion.WHATSAPP:
        return send_whatsapp_notice(usage, socio_ids, cuota_ids, user, text, enabled=whatsapp_notices_available)
    raise NoticeError("Elegí por qué medio notificar.")

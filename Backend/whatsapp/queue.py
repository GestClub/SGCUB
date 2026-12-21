import logging
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.db import connection as db_connection
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from comunicaciones.mail_queue import cancellation_reason, mark_cancelled, mark_failed, mark_sent, refresh_notification_state
from comunicaciones.models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoNotificacion,
    Notificacion,
    OrigenNotificacion,
    PrioridadEnvio,
)
from configuracion.models import CanalEnvioChoices, ConfiguracionGeneral
from padron.models import Persona

from .client import WhatsAppClient, WhatsAppError
from .contacts import resolve_whatsapp_contact
from .messages import NoticeUnavailable, build_message
from .models import DireccionMensaje, EstadoMensaje, MensajeWhatsApp, UsoPlantilla
from .services import (
    approved_template,
    has_document_header,
    is_service_window_open,
    send_document_message,
    send_template_message,
    send_text_message,
)

logger = logging.getLogger(__name__)

DISPATCH_TASK = "whatsapp.tasks.dispatch_whatsapp_queue"
DISPATCH_LOCK_KEY = 731_042_027
BATCH_SIZE = 20
CHAT_RECEIPT_KEY = "recibo_en_chat"
WINDOW_CLOSED = "Se cerró la ventana de 24 horas: el recibo sale por el canal configurado"
MAX_ATTEMPTS = 5
RETRY_DELAY = timedelta(minutes=5)
SENDING_WINDOW = timedelta(hours=24)
RETRYABLE_CODES = {"130429", "131056", "131000", "131016", "131048", "1", "2"}

QUEUED = "queued"
SENT = "sent"
CANCELLED = "cancelled"


def whatsapp_available(configuration=None):
    configuration = configuration or ConfiguracionGeneral.load()
    return bool(settings.WHATSAPP_ENABLED and configuration.whatsapp_habilitado and WhatsAppClient().is_configured())


def notification_channels(channel, configuration=None):
    channels = set()
    if channel in (CanalEnvioChoices.MAIL, CanalEnvioChoices.AMBOS):
        channels.add(CanalNotificacion.MAIL)
    if channel in (CanalEnvioChoices.WHATSAPP, CanalEnvioChoices.AMBOS):
        channels.add(CanalNotificacion.WHATSAPP if whatsapp_available(configuration) else CanalNotificacion.MAIL)
    return channels


def queue_whatsapp(notificacion, socio, prioridad=PrioridadEnvio.ALTA, datos=None, **extra):
    delivery = EnvioNotificacion(
        notificacion=notificacion,
        socio=socio,
        canal=CanalNotificacion.WHATSAPP,
        estado=EstadoNotificacion.PROGRAMADA,
        prioridad=prioridad,
        **extra,
    )
    contact = resolve_whatsapp_contact(socio)
    if contact.phone:
        delivery.datos_whatsapp = {
            "telefono": contact.phone,
            "persona_id": contact.persona.pk,
            "nombre": contact.nombre,
            "destinatario": contact.destinatario,
            **(datos or {}),
        }
    else:
        delivery.estado = EstadoNotificacion.FALLIDA
        delivery.detalle_fallo = contact.motivo
    delivery.save()
    return delivery


def start_dispatch():
    from django_q.tasks import async_task

    try:
        async_task(DISPATCH_TASK, save=False)
    except Exception:
        logger.exception("No se pudo encolar el despacho de WhatsApp")


def request_dispatch():
    connection = transaction.get_connection()
    if connection.in_atomic_block and any(callback is start_dispatch for _, callback, _ in connection.run_on_commit):
        return
    transaction.on_commit(start_dispatch)


def enqueue_whatsapp_notification(
    titulo,
    contenido,
    tipo,
    socios=(),
    prioridad=PrioridadEnvio.ALTA,
    cuota=None,
    comprobante=None,
    expira_en=None,
    datos=None,
):
    notificacion = Notificacion.objects.create(
        titulo=titulo,
        contenido=contenido,
        estado=EstadoNotificacion.PROGRAMADA,
        origen=OrigenNotificacion.AUTOMATICA,
        tipo=tipo,
    )
    extra = {"cuota": cuota, "comprobante": comprobante, "expira_en": expira_en}
    for socio in socios:
        queue_whatsapp(notificacion, socio, prioridad=prioridad, datos=datos, **extra)
    notificacion.estado = refresh_notification_state(notificacion.pk)
    request_dispatch()
    return notificacion


def enqueue_chat_receipt(voucher, phone, persona=None):
    from comunicaciones.models import TipoNotificacion

    notificacion = Notificacion.objects.create(
        titulo=f"Comprobante de pago N° {voucher.numero:08d}",
        contenido="Recibo de pago enviado por el chat de WhatsApp en el que llegó el comprobante.",
        estado=EstadoNotificacion.PROGRAMADA,
        origen=OrigenNotificacion.AUTOMATICA,
        tipo=TipoNotificacion.COMPROBANTE_PAGO,
    )
    EnvioNotificacion.objects.create(
        notificacion=notificacion,
        socio=voucher.pago.movimiento.cuenta_corriente.socio,
        canal=CanalNotificacion.WHATSAPP,
        estado=EstadoNotificacion.PROGRAMADA,
        prioridad=PrioridadEnvio.CRITICA,
        comprobante=voucher,
        datos_whatsapp={"telefono": phone, "persona_id": getattr(persona, "pk", None), CHAT_RECEIPT_KEY: True},
    )
    refresh_notification_state(notificacion.pk)
    request_dispatch()
    return notificacion


def enqueue_rejection_notice(receipt):
    from comunicaciones.models import TipoNotificacion

    from .inbound import reader_name

    persona = receipt.mensaje.persona
    socios = list(receipt.socios.all()[:2])
    notificacion = Notificacion.objects.create(
        titulo=f"Comprobante de WhatsApp #{receipt.pk} rechazado",
        contenido="Aviso de rechazo del comprobante recibido por WhatsApp.",
        estado=EstadoNotificacion.PROGRAMADA,
        origen=OrigenNotificacion.AUTOMATICA,
        tipo=TipoNotificacion.COMPROBANTE_RECHAZADO,
    )
    EnvioNotificacion.objects.create(
        notificacion=notificacion,
        socio=socios[0] if len(socios) == 1 else None,
        canal=CanalNotificacion.WHATSAPP,
        estado=EstadoNotificacion.PROGRAMADA,
        prioridad=PrioridadEnvio.CRITICA,
        datos_whatsapp={
            "telefono": receipt.telefono,
            "persona_id": getattr(persona, "pk", None),
            "destinatario": reader_name(receipt.mensaje) or receipt.telefono,
            "uso": UsoPlantilla.COMPROBANTE_RECHAZADO,
            "comprobante_whatsapp_id": receipt.pk,
        },
    )
    refresh_notification_state(notificacion.pk)
    request_dispatch()
    return notificacion


def is_chat_receipt(delivery):
    return bool((delivery.datos_whatsapp or {}).get(CHAT_RECEIPT_KEY))


def send_receipt_by_configured_channel(delivery):
    from finanzas.services import notify_payment_receipt

    if delivery.comprobante_id:
        notify_payment_receipt(delivery.comprobante, validated=True)


def fail_delivery(delivery, detail):
    mark_failed(delivery, detail)
    if is_chat_receipt(delivery):
        send_receipt_by_configured_channel(delivery)


def business_initiated_recipients(now=None):
    now = now or timezone.now()
    return (
        MensajeWhatsApp.objects.filter(
            direccion=DireccionMensaje.SALIENTE,
            plantilla__isnull=False,
            creado_en__gte=now - SENDING_WINDOW,
        )
        .exclude(estado=EstadoMensaje.FALLIDO)
        .values("telefono")
        .distinct()
        .count()
    )


def quota_available(delivery, configuration, used):
    limit = configuration.whatsapp_limite_diario
    if delivery.prioridad != PrioridadEnvio.CRITICA:
        limit -= min(configuration.whatsapp_reserva_critica, limit)
    return used < limit


def due_deliveries(now):
    return (
        EnvioNotificacion.objects.filter(canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.PROGRAMADA)
        .filter(Q(proximo_intento__isnull=True) | Q(proximo_intento__lte=now))
        .select_related("notificacion", "socio__persona", "comprobante", "cuota")
        .order_by("prioridad", "pk")
    )


def schedule_retry(delivery, detail, now):
    attempts = delivery.intentos + 1
    if attempts >= MAX_ATTEMPTS:
        EnvioNotificacion.objects.filter(pk=delivery.pk).update(intentos=attempts)
        fail_delivery(delivery, f"Falló después de {attempts} intentos: {detail}")
        return
    EnvioNotificacion.objects.filter(pk=delivery.pk).update(
        intentos=attempts,
        proximo_intento=now + RETRY_DELAY * 2 ** (attempts - 1),
        detalle_fallo=detail[:500],
    )


def deliver(delivery, client, configuration, used):
    data = delivery.datos_whatsapp or {}
    phone = data.get("telefono")
    if not phone:
        mark_failed(delivery, "El envío no tiene un teléfono de destino")
        return None
    try:
        message = build_message(delivery)
    except NoticeUnavailable as exc:
        mark_cancelled(delivery, str(exc))
        return CANCELLED
    if message is None:
        mark_failed(delivery, "Este tipo de aviso todavía no se puede enviar por WhatsApp")
        return None
    record_kwargs = {"client": client, "person": Persona.objects.filter(pk=data.get("persona_id")).first(), "delivery": delivery}
    if message.allows_service and is_service_window_open(phone):
        if message.document:
            send_document_message(phone, message.document, message.text, **record_kwargs)
        else:
            send_text_message(phone, message.text, **record_kwargs)
        return SENT
    if is_chat_receipt(delivery):
        mark_cancelled(delivery, WINDOW_CLOSED)
        send_receipt_by_configured_channel(delivery)
        return CANCELLED
    if not quota_available(delivery, configuration, used):
        return QUEUED
    template = approved_template(message.usage)
    if template is None:
        mark_failed(delivery, f"No hay una plantilla aprobada para «{UsoPlantilla(message.usage).label}»")
        return None
    header_document = None
    if message.document and has_document_header(template):
        filename, file_bytes, mime_type = message.document
        header_document = {"media_id": client.upload_media(file_bytes, mime_type, filename), "filename": filename}
    send_template_message(phone, template, message.params, header_document, **record_kwargs)
    return SENT


@contextmanager
def dispatch_lock():
    if db_connection.vendor != "postgresql":
        yield True
        return
    with db_connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [DISPATCH_LOCK_KEY])
        acquired = cursor.fetchone()[0]
    try:
        yield acquired
    finally:
        if acquired:
            with db_connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [DISPATCH_LOCK_KEY])


def dispatch_batch(client=None):
    configuration = ConfiguracionGeneral.load()
    if not whatsapp_available(configuration):
        return {"enviados": 0, "motivo": "WhatsApp no está habilitado"}
    client = client or WhatsAppClient()
    now = timezone.now()
    used = business_initiated_recipients(now)
    summary = {"enviados": 0, "fallidos": 0, "cancelados": 0, "en_espera": 0}
    with dispatch_lock() as acquired:
        if not acquired:
            return {"enviados": 0, "motivo": "Hay otro despacho en curso"}
        for delivery in due_deliveries(now)[:BATCH_SIZE]:
            reason = cancellation_reason(delivery, now)
            if reason:
                mark_cancelled(delivery, reason)
                summary["cancelados"] += 1
                continue
            try:
                result = deliver(delivery, client, configuration, used)
            except WhatsAppError as exc:
                if str(exc.code or "") in RETRYABLE_CODES or (exc.status or 0) >= 500 or exc.code is None:
                    schedule_retry(delivery, exc.user_message, now)
                else:
                    fail_delivery(delivery, exc.user_message)
                    summary["fallidos"] += 1
                continue
            except Exception:
                logger.exception("WhatsApp: error al enviar el envío %s", delivery.pk)
                schedule_retry(delivery, "Error inesperado al preparar el mensaje", now)
                continue
            if result == SENT:
                mark_sent(delivery, timezone.now())
                summary["enviados"] += 1
                if delivery.mensajes_whatsapp.filter(plantilla__isnull=False).exists():
                    used += 1
            elif result == QUEUED:
                summary["en_espera"] += 1
            elif result == CANCELLED:
                summary["cancelados"] += 1
            else:
                summary["fallidos"] += 1
    return summary

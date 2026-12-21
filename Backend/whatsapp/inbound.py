import hashlib
import logging
import mimetypes
import re
from datetime import timedelta
from types import SimpleNamespace

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from configuracion.models import CanalReciboChoices, ConfiguracionGeneral
from finanzas.pdf_utils import format_amount

from .client import WhatsAppClient, WhatsAppError
from .matching import socios_named_in_texts, suggest_socios
from .models import (
    ComprobanteTransferencia,
    DireccionMensaje,
    EstadoComprobanteTransferencia,
    MensajeWhatsApp,
    TipoMensaje,
)
from .phones import phone_key
from .receipt_readers import ReceiptReadError, get_receipt_reader
from .receipt_readers.base import SUPPORTED_MIME_TYPES

logger = logging.getLogger(__name__)

INBOUND_GROUPS_TASK = "whatsapp.tasks.process_inbound_groups"
RECEIPT_REPLY = "comprobante"
NON_RECEIPT_REPLY = "no_comprobante"
NON_RECEIPT_REPLY_INTERVAL = timedelta(hours=12)
NEARBY_TEXT_WINDOW = timedelta(minutes=2)
LATE_TEXT_WINDOW = timedelta(minutes=10)
FAILED_DOWNLOAD_RETRY_WINDOW = timedelta(days=1)
ACKNOWLEDGE_BEFORE_CLOSE = timedelta(minutes=30)
IGNORED_TYPES = {"reaction", "system", "unsupported", "button", "interactive", "order"}
DUPLICATE_REPLY = "Este comprobante ya fue recibido. No hace falta que lo envíes de nuevo."
MANUAL_PROVIDER = "manual"
AMOUNT_FRAGMENT = re.compile(r"\s*(?:por\s*)?\$?\s*\{monto\}")
RECEIPT_CHANNEL_SENTENCE = re.compile(r"\s*[^.!?\n]*\{via_recibo\}[^.!?\n]*[.!?]?")
SPACE_BEFORE_PUNCTUATION = re.compile(r"[ \t]+([!?.,])")
RECEIPT_CHANNEL_TEXTS = {
    CanalReciboChoices.MAIL: "por correo electrónico",
    CanalReciboChoices.WHATSAPP: "por WhatsApp",
}
CHAT_RECEIPT_TEXTS = {
    CanalReciboChoices.MAIL: "por este medio o por correo electrónico",
    CanalReciboChoices.WHATSAPP: "por WhatsApp",
    CanalReciboChoices.NINGUNO: "por este medio",
}

ACTIVE_STATES = [
    EstadoComprobanteTransferencia.PROCESANDO,
    EstadoComprobanteTransferencia.PENDIENTE_APROBACION,
    EstadoComprobanteTransferencia.APROBADO,
]
OPEN_STATES = [
    EstadoComprobanteTransferencia.RECIBIDO,
    EstadoComprobanteTransferencia.PROCESANDO,
    EstadoComprobanteTransferencia.PENDIENTE_APROBACION,
]


def fill_reply(text, **values):
    if "monto" in values and values["monto"] is None:
        text = AMOUNT_FRAGMENT.sub("", text)
    if "via_recibo" in values and not values["via_recibo"]:
        text = RECEIPT_CHANNEL_SENTENCE.sub("", text).strip()
    for name, value in values.items():
        text = text.replace(f"{{{name}}}", str(value or ""))
    return SPACE_BEFORE_PUNCTUATION.sub(r"\1", text)


def compact(value):
    return "".join(char for char in str(value or "").lower() if char.isalnum())


def reader_name(message):
    persona = message.persona
    if persona and persona.nombre:
        return persona.nombre.strip().split(" ")[0]
    return str((message.contenido or {}).get("profile_name") or "").strip().split(" ")[0]


def reply(message, text, client, kind):
    if not message.telefono:
        logger.info("WhatsApp: no se responde al mensaje %s porque no trae teléfono", message.pk)
        return None
    from .services import send_text_message

    try:
        return send_text_message(message.telefono, text, client=client, reply_kind=kind, person=message.persona)
    except WhatsAppError as exc:
        logger.warning("WhatsApp: no se pudo responder al mensaje %s: %s", message.pk, exc.user_message)
        return None


def recently_replied(message, kind, now=None):
    now = now or timezone.now()
    key = phone_key(message.telefono)
    if not key:
        return True
    return MensajeWhatsApp.objects.filter(
        direccion=DireccionMensaje.SALIENTE,
        telefono__endswith=key,
        contenido__respuesta=kind,
        creado_en__gte=now - NON_RECEIPT_REPLY_INTERVAL,
    ).exists()


def same_sender(message):
    key = phone_key(message.telefono)
    if key:
        return Q(telefono__endswith=key)
    if message.bsuid:
        return Q(bsuid=message.bsuid)
    return None


def message_text(message):
    content = message.contenido or {}
    if message.tipo == TipoMensaje.TEXT:
        return str((content.get("text") or {}).get("body") or "").strip()
    return str(media_of(message).get("caption") or "").strip()


def nearby_texts(message):
    texts = [message_text(message)]
    sender = same_sender(message)
    if sender is not None:
        nearby = MensajeWhatsApp.objects.filter(
            sender,
            direccion=DireccionMensaje.ENTRANTE,
            tipo=TipoMensaje.TEXT,
            creado_en__gte=message.creado_en - NEARBY_TEXT_WINDOW,
            creado_en__lte=message.creado_en + NEARBY_TEXT_WINDOW,
        ).order_by("creado_en", "pk")
        texts += [message_text(item) for item in nearby]
    return [text for text in texts if text]


def earlier_texts(message):
    sender = same_sender(message)
    if sender is None:
        return []
    start = message.creado_en - LATE_TEXT_WINDOW
    previous_receipt_at = (
        ComprobanteTransferencia.objects.filter(sender, mensaje__creado_en__lt=message.creado_en)
        .order_by("-mensaje__creado_en")
        .values_list("mensaje__creado_en", flat=True)
        .first()
    )
    if previous_receipt_at:
        start = max(start, previous_receipt_at + LATE_TEXT_WINDOW)
    earlier = MensajeWhatsApp.objects.filter(
        sender,
        direccion=DireccionMensaje.ENTRANTE,
        tipo=TipoMensaje.TEXT,
        creado_en__gte=start,
        creado_en__lt=message.creado_en,
    ).order_by("creado_en", "pk")
    return [message_text(item) for item in earlier]


def unique_texts(texts):
    return list(dict.fromkeys(text for text in texts if text))


def observations_of(receipt):
    if receipt.observaciones is not None:
        return receipt.observaciones
    return nearby_texts(receipt.mensaje)


def stored_reading(receipt):
    return SimpleNamespace(payer_cuit=receipt.cuit_origen, payer_name=receipt.nombre_origen)


def receipt_received_just_before(message):
    sender = same_sender(message)
    if sender is None:
        return False
    files = MensajeWhatsApp.objects.filter(
        sender,
        direccion=DireccionMensaje.ENTRANTE,
        tipo__in=[TipoMensaje.IMAGE, TipoMensaje.DOCUMENT],
        creado_en__gte=message.creado_en - NEARBY_TEXT_WINDOW,
        creado_en__lte=message.creado_en,
    )
    return any(is_receipt_file(item) for item in files)


def media_of(message):
    content = message.contenido or {}
    return content.get(content.get("type") or "") or {}


def is_receipt_file(message):
    if message.tipo == TipoMensaje.IMAGE:
        return True
    return message.tipo == TipoMensaje.DOCUMENT and media_of(message).get("mime_type") in SUPPORTED_MIME_TYPES


def destination_matches(account, configuration):
    targets = [compact(configuration.club_cbu), compact(configuration.club_alias)]
    return any(target and target in compact(account) for target in targets)


def receipt_text(receipt):
    return (receipt.datos_extraidos or {}).get("text") or ""


def club_account_in(text, configuration):
    content = compact(text)
    if not content or not configuration.verificar_cuenta_destino:
        return ""
    return next(
        (account for account in (configuration.club_cbu, configuration.club_alias) if compact(account) and compact(account) in content),
        "",
    )


def receipt_warnings(receipt, configuration):
    warnings = []
    if not configuration.verificar_cuenta_destino or not (configuration.club_cbu or configuration.club_alias):
        return warnings
    if receipt.cuenta_destino:
        if not destination_matches(receipt.cuenta_destino, configuration):
            warnings.append("La cuenta de destino no coincide con el CBU ni el alias del club")
    elif receipt_text(receipt).strip():
        warnings.append("No se encontró el CBU/CVU ni el alias del club en el comprobante")
    return warnings


def save_file(receipt, file_bytes, mime_type, media):
    extension = mimetypes.guess_extension(mime_type or "") or ""
    filename = media.get("filename") or f"comprobante_{receipt.pk}{extension}"
    receipt.archivo.save(filename, ContentFile(file_bytes), save=False)


def sent_on(message):
    return timezone.localdate(message.creado_en)


def apply_reading(receipt, data):
    receipt.datos_extraidos = data.raw
    receipt.proveedor_lectura = data.provider
    receipt.monto = data.amount
    receipt.fecha_operacion = data.operation_date or sent_on(receipt.mensaje)
    receipt.numero_operacion = data.operation_number
    receipt.cuit_origen = data.payer_cuit
    receipt.nombre_origen = data.payer_name
    receipt.banco_origen = data.payer_bank
    receipt.cuenta_destino = data.destination_account


def operation_duplicate(receipt):
    if not receipt.numero_operacion or receipt.monto is None:
        return None
    return (
        ComprobanteTransferencia.objects.filter(
            numero_operacion=receipt.numero_operacion, monto=receipt.monto, estado__in=ACTIVE_STATES
        )
        .exclude(pk=receipt.pk)
        .first()
    )


def process_receipt(message, configuration, client, reader, texts=None, notify=True):
    existing = ComprobanteTransferencia.objects.filter(mensaje=message).first()
    if existing:
        return existing
    media = media_of(message)
    file_bytes, mime_type = client.download_media(media.get("id"))
    mime_type = (media.get("mime_type") or mime_type or "").split(";")[0].strip()
    file_hash = hashlib.sha256(file_bytes).hexdigest()
    receipt = ComprobanteTransferencia.objects.create(
        mensaje=message,
        telefono=message.telefono,
        bsuid=message.bsuid,
        hash_archivo=file_hash,
        tipo_mime=mime_type,
        observaciones=None if texts is None else unique_texts(texts),
        estado=EstadoComprobanteTransferencia.PROCESANDO,
    )
    original = (
        ComprobanteTransferencia.objects.filter(hash_archivo=file_hash, estado__in=ACTIVE_STATES)
        .exclude(pk=receipt.pk)
        .first()
    )
    if original:
        receipt.estado = EstadoComprobanteTransferencia.DUPLICADO
        receipt.duplicado_de = original
        receipt.save(update_fields=["estado", "duplicado_de", "actualizado_en"])
        if notify:
            reply(message, DUPLICATE_REPLY, client, RECEIPT_REPLY)
        return receipt
    save_file(receipt, file_bytes, mime_type, media)
    receipt.save(update_fields=["archivo", "actualizado_en"])
    return read_receipt(receipt, file_bytes, mime_type, configuration, client, reader, notify)


def receipt_channel_text(configuration):
    from .queue import whatsapp_available

    channel = configuration.canal_recibo_pago_validado
    if not whatsapp_available(configuration):
        return RECEIPT_CHANNEL_TEXTS[CanalReciboChoices.MAIL] if channel != CanalReciboChoices.NINGUNO else ""
    if configuration.enviar_recibo_en_ventana:
        return CHAT_RECEIPT_TEXTS[channel]
    return RECEIPT_CHANNEL_TEXTS.get(channel, "")


def send_receipt_reply(receipt, configuration, client, single=True):
    message = receipt.mensaje
    amount = None if receipt.monto is None or not single else format_amount(receipt.monto).replace("$ ", "")
    text = fill_reply(
        configuration.mensaje_respuesta_comprobante,
        nombre=reader_name(message),
        monto=amount,
        club=configuration.club_nombre,
        via_recibo=receipt_channel_text(configuration),
    )
    return reply(message, text, client, RECEIPT_REPLY)


def acknowledge(receipts, configuration, client):
    if not receipts:
        return None
    sent = send_receipt_reply(receipts[0], configuration, client, single=len(receipts) == 1)
    if sent:
        ComprobanteTransferencia.objects.filter(pk__in=[receipt.pk for receipt in receipts]).update(
            acuse_enviado_en=timezone.now()
        )
    return sent


def acknowledge_on_arrival(receipts, configuration, client):
    if configuration.responder_al_recibir_comprobante:
        return acknowledge(receipts, configuration, client)
    return None


def leave_for_manual_review(receipt, configuration, client, notify=True):
    message = receipt.mensaje
    receipt.proveedor_lectura = MANUAL_PROVIDER
    receipt.fecha_operacion = receipt.fecha_operacion or sent_on(message)
    receipt.socios_sugeridos = suggest_socios(message.telefono, message.bsuid, None, observations_of(receipt))
    receipt.advertencias = receipt_warnings(receipt, configuration)
    receipt.estado = EstadoComprobanteTransferencia.PENDIENTE_APROBACION
    receipt.save()
    if notify:
        acknowledge_on_arrival([receipt], configuration, client)
    return receipt


def read_receipt(receipt, file_bytes, mime_type, configuration, client, reader, notify=True):
    message = receipt.mensaje
    if reader is None:
        return leave_for_manual_review(receipt, configuration, client, notify)
    try:
        data = reader.read(file_bytes, mime_type)
    except ReceiptReadError as exc:
        logger.warning("WhatsApp: no se pudo leer el comprobante %s: %s", receipt.pk, exc)
        receipt.estado = EstadoComprobanteTransferencia.RECIBIDO
        receipt.advertencias = [str(exc)]
        receipt.fecha_operacion = receipt.fecha_operacion or sent_on(message)
        receipt.save(update_fields=["estado", "advertencias", "fecha_operacion", "actualizado_en"])
        return receipt
    apply_reading(receipt, data)
    original = operation_duplicate(receipt) if data.is_receipt else None
    if original:
        receipt.estado = EstadoComprobanteTransferencia.DUPLICADO
        receipt.duplicado_de = original
        receipt.save()
        if notify:
            reply(message, DUPLICATE_REPLY, client, RECEIPT_REPLY)
        return receipt
    receipt.socios_sugeridos = suggest_socios(message.telefono, message.bsuid, data, observations_of(receipt))
    receipt.cuenta_destino = receipt.cuenta_destino or club_account_in(receipt_text(receipt), configuration)
    receipt.advertencias = receipt_warnings(receipt, configuration)
    receipt.estado = EstadoComprobanteTransferencia.PENDIENTE_APROBACION
    receipt.save()
    if notify:
        acknowledge_on_arrival([receipt], configuration, client)
    return receipt


def answer_other_message(message, configuration, client):
    if recently_replied(message, NON_RECEIPT_REPLY):
        return None
    if message.tipo == TipoMensaje.TEXT and receipt_received_just_before(message):
        return None
    text = fill_reply(
        configuration.mensaje_respuesta_no_comprobante,
        nombre=reader_name(message),
        club=configuration.club_nombre,
        telefono_club=configuration.club_telefono,
        email_club=configuration.club_email,
    )
    return reply(message, text, client, NON_RECEIPT_REPLY)


def respond_to_receipts(receipts, configuration, client):
    pending = [receipt for receipt in receipts if receipt.estado == EstadoComprobanteTransferencia.PENDIENTE_APROBACION]
    if pending:
        acknowledge_on_arrival(pending, configuration, client)
        return
    duplicates = [receipt for receipt in receipts if receipt.estado == EstadoComprobanteTransferencia.DUPLICADO]
    if duplicates:
        reply(duplicates[0].mensaje, DUPLICATE_REPLY, client, RECEIPT_REPLY)


def attach_late_texts(message, texts):
    sender = same_sender(message)
    if sender is None or not texts:
        return None
    receipt = (
        ComprobanteTransferencia.objects.filter(
            sender,
            estado__in=OPEN_STATES,
            mensaje__creado_en__gte=message.creado_en - LATE_TEXT_WINDOW,
            mensaje__creado_en__lte=message.creado_en,
        )
        .select_related("mensaje")
        .order_by("-creado_en", "-pk")
        .first()
    )
    if receipt is None:
        return None
    receipt.observaciones = unique_texts([*observations_of(receipt), *texts])
    if receipt.estado == EstadoComprobanteTransferencia.PENDIENTE_APROBACION:
        receipt.socios_sugeridos = suggest_socios(
            receipt.telefono, receipt.bsuid, stored_reading(receipt), receipt.observaciones
        )
    receipt.save(update_fields=["observaciones", "socios_sugeridos", "actualizado_en"])
    return receipt


def release_failed_download(message, now=None):
    now = now or timezone.now()
    if message.creado_en >= now - FAILED_DOWNLOAD_RETRY_WINDOW:
        MensajeWhatsApp.objects.filter(pk=message.pk).update(procesado_en=None)


def receipts_of_group(files, texts, configuration, client, reader):
    receipts = []
    for message in files:
        try:
            receipts.append(process_receipt(message, configuration, client, reader, texts, notify=False))
        except WhatsAppError as exc:
            logger.warning("WhatsApp: no se pudo descargar el archivo del mensaje %s: %s", message.pk, exc.user_message)
            release_failed_download(message)
    return receipts


def process_group(messages, configuration, client, reader=None):
    messages = [message for message in messages if (message.contenido or {}).get("type") not in IGNORED_TYPES]
    if not messages:
        return None
    texts = [message_text(message) for message in messages]
    files = [message for message in messages if is_receipt_file(message)]
    if files:
        reader = reader if reader is not None else get_receipt_reader()
        texts = [*earlier_texts(files[0]), *texts]
        receipts = receipts_of_group(files, texts, configuration, client, reader)
        respond_to_receipts(receipts, configuration, client)
        return receipts[0] if len(receipts) == 1 else receipts
    if attach_late_texts(messages[0], unique_texts(texts)):
        return None
    if socios_named_in_texts(unique_texts(texts)):
        return None
    return answer_other_message(messages[0], configuration, client)


def claim_messages(message_ids, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        claimed = list(
            MensajeWhatsApp.objects.select_for_update(skip_locked=True)
            .filter(pk__in=message_ids, procesado_en__isnull=True)
            .values_list("pk", flat=True)
        )
        MensajeWhatsApp.objects.filter(pk__in=claimed).update(procesado_en=now)
    return list(MensajeWhatsApp.objects.select_related("persona").filter(pk__in=claimed).order_by("creado_en", "pk"))


def processing_enabled(configuration):
    from .queue import whatsapp_available

    return configuration.procesar_comprobantes_whatsapp and whatsapp_available(configuration)


def sender_key(message):
    return phone_key(message.telefono) or message.bsuid or f"mensaje-{message.pk}"


def ready_groups(now, wait):
    pending = MensajeWhatsApp.objects.filter(direccion=DireccionMensaje.ENTRANTE, procesado_en__isnull=True)
    groups = {}
    for message in pending.order_by("creado_en", "pk").only("pk", "telefono", "bsuid", "creado_en"):
        groups.setdefault(sender_key(message), []).append(message)
    return [[message.pk for message in group] for group in groups.values() if group[-1].creado_en <= now - wait]


def process_inbound_groups(client=None, reader=None, now=None):
    now = now or timezone.now()
    configuration = ConfiguracionGeneral.load()
    if not processing_enabled(configuration):
        MensajeWhatsApp.objects.filter(direccion=DireccionMensaje.ENTRANTE, procesado_en__isnull=True).update(procesado_en=now)
        return 0
    processed = 0
    for message_ids in ready_groups(now, timedelta(minutes=configuration.minutos_espera_respuesta)):
        messages = claim_messages(message_ids, now)
        if not messages:
            continue
        client = client or WhatsAppClient()
        try:
            process_group(messages, configuration, client, reader)
        except Exception:
            logger.exception("WhatsApp: no se pudieron procesar los mensajes %s", message_ids)
        processed += 1
    try:
        acknowledge_before_window_closes(configuration, client, now)
    except Exception:
        logger.exception("WhatsApp: no se pudieron enviar los acuses pendientes")
    return processed


def last_message_at(receipt):
    sender = same_sender(receipt.mensaje)
    if sender is None:
        return None
    last = (
        MensajeWhatsApp.objects.filter(sender, direccion=DireccionMensaje.ENTRANTE)
        .order_by("-creado_en")
        .values_list("creado_en", flat=True)
        .first()
    )
    return last


def acknowledge_before_window_closes(configuration, client=None, now=None):
    from .services import SERVICE_WINDOW

    now = now or timezone.now()
    receipts = (
        ComprobanteTransferencia.objects.filter(
            estado__in=OPEN_STATES, acuse_enviado_en__isnull=True, creado_en__gte=now - RETRY_WINDOW
        )
        .select_related("mensaje__persona")
        .order_by("creado_en", "pk")
    )
    by_sender = {}
    for receipt in receipts:
        by_sender.setdefault(sender_key(receipt), []).append(receipt)
    acknowledged = 0
    for group in by_sender.values():
        last = last_message_at(group[0])
        if last is None or not now - SERVICE_WINDOW < last <= now - SERVICE_WINDOW + ACKNOWLEDGE_BEFORE_CLOSE:
            continue
        client = client or WhatsAppClient()
        if acknowledge(group, configuration, client):
            acknowledged += 1
    return acknowledged


def process_inbound_message(message_id, client=None, reader=None):
    exists = MensajeWhatsApp.objects.filter(pk=message_id, direccion=DireccionMensaje.ENTRANTE).exists()
    if not exists:
        return None
    configuration = ConfiguracionGeneral.load()
    if not processing_enabled(configuration):
        return None
    messages = claim_messages([message_id])
    if not messages:
        return None
    return process_group(messages, configuration, client or WhatsAppClient(), reader)


RETRY_AFTER = timedelta(minutes=15)
RETRY_WINDOW = timedelta(days=7)


def retry_unread_receipts(client=None, reader=None, now=None):
    now = now or timezone.now()
    configuration = ConfiguracionGeneral.load()
    if not processing_enabled(configuration):
        return 0
    receipts = ComprobanteTransferencia.objects.filter(
        estado__in=[EstadoComprobanteTransferencia.RECIBIDO, EstadoComprobanteTransferencia.PROCESANDO],
        actualizado_en__lte=now - RETRY_AFTER,
        creado_en__gte=now - RETRY_WINDOW,
        archivo_eliminado_en__isnull=True,
    ).exclude(archivo="").select_related("mensaje__persona")
    reader = reader if reader is not None else get_receipt_reader()
    if reader is None:
        return 0
    client = client or WhatsAppClient()
    retried = 0
    for receipt in receipts:
        with receipt.archivo.open("rb") as stored:
            file_bytes = stored.read()
        read_receipt(receipt, file_bytes, receipt.tipo_mime, configuration, client, reader)
        retried += 1
    return retried


RESOLVED_STATES = [
    EstadoComprobanteTransferencia.APROBADO,
    EstadoComprobanteTransferencia.RECHAZADO,
    EstadoComprobanteTransferencia.DUPLICADO,
    EstadoComprobanteTransferencia.NO_ES_COMPROBANTE,
]


def purge_old_receipt_files(now=None):
    now = now or timezone.now()
    days = ConfiguracionGeneral.load().dias_retencion_comprobantes
    limit = now - timedelta(days=days)
    receipts = ComprobanteTransferencia.objects.filter(
        estado__in=RESOLVED_STATES, archivo_eliminado_en__isnull=True, actualizado_en__lte=limit
    ).exclude(archivo="")
    purged = 0
    for receipt in receipts:
        receipt.archivo.delete(save=False)
        ComprobanteTransferencia.objects.filter(pk=receipt.pk).update(archivo="", archivo_eliminado_en=now)
        purged += 1
    return purged

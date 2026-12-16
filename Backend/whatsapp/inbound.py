import hashlib
import logging
import mimetypes
import re
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone

from configuracion.models import CanalReciboChoices, ConfiguracionGeneral
from finanzas.pdf_utils import format_amount

from .client import WhatsAppClient, WhatsAppError
from .matching import suggest_socios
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

RECEIPT_REPLY = "comprobante"
NON_RECEIPT_REPLY = "no_comprobante"
NON_RECEIPT_REPLY_INTERVAL = timedelta(hours=12)
NEARBY_TEXT_WINDOW = timedelta(minutes=2)
LOW_CONFIDENCE = 0.7
IGNORED_TYPES = {"reaction", "system", "unsupported", "button", "interactive", "order"}
DUPLICATE_REPLY = "Este comprobante ya fue recibido. No hace falta que lo envíes de nuevo."
MANUAL_PROVIDER = "manual"
MANUAL_WARNING = "Cargá el monto, la fecha y el número de operación leyendo el comprobante"
AMOUNT_FRAGMENT = re.compile(r"\s*(?:por\s*)?\$?\s*\{monto\}")
RECEIPT_CHANNEL_SENTENCE = re.compile(r"\s*[^.!?\n]*\{via_recibo\}[^.!?\n]*[.!?]?")
SPACE_BEFORE_PUNCTUATION = re.compile(r"[ \t]+([!?.,])")
RECEIPT_CHANNEL_TEXTS = {
    CanalReciboChoices.MAIL: "por correo electrónico",
    CanalReciboChoices.WHATSAPP: "por WhatsApp",
}
NOT_RECEIPT_WARNING = "La lectura automática no reconoció un comprobante en el archivo: revisalo o marcalo como «No es un comprobante»"
NO_AMOUNT_WARNING = "La lectura automática no encontró el monto: cargalo leyendo el comprobante"

ACTIVE_STATES = [
    EstadoComprobanteTransferencia.PROCESANDO,
    EstadoComprobanteTransferencia.PENDIENTE_APROBACION,
    EstadoComprobanteTransferencia.APROBADO,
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


def receipt_warnings(receipt, configuration):
    warnings = []
    if receipt.cuenta_destino and (configuration.club_cbu or configuration.club_alias):
        if not destination_matches(receipt.cuenta_destino, configuration):
            warnings.append("La cuenta de destino no coincide con el CBU ni el alias del club")
    if receipt.confianza is not None and receipt.confianza < LOW_CONFIDENCE:
        warnings.append("La lectura tiene confianza baja: revisá los datos")
    return warnings


def save_file(receipt, file_bytes, mime_type, media):
    extension = mimetypes.guess_extension(mime_type or "") or ""
    filename = media.get("filename") or f"comprobante_{receipt.pk}{extension}"
    receipt.archivo.save(filename, ContentFile(file_bytes), save=False)


def apply_reading(receipt, data):
    receipt.datos_extraidos = data.raw
    receipt.proveedor_lectura = data.provider
    receipt.monto = data.amount
    receipt.fecha_operacion = data.operation_date
    receipt.numero_operacion = data.operation_number
    receipt.cuit_origen = data.payer_cuit
    receipt.nombre_origen = data.payer_name
    receipt.banco_origen = data.payer_bank
    receipt.cuenta_destino = data.destination_account
    receipt.confianza = data.confidence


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


def process_receipt(message, configuration, client, reader):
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
        reply(message, DUPLICATE_REPLY, client, RECEIPT_REPLY)
        return receipt
    save_file(receipt, file_bytes, mime_type, media)
    receipt.save(update_fields=["archivo", "actualizado_en"])
    return read_receipt(receipt, file_bytes, mime_type, configuration, client, reader)


def receipt_channel_text(configuration):
    from .queue import whatsapp_available

    channel = configuration.canal_recibo_pago_validado
    if channel == CanalReciboChoices.WHATSAPP and not whatsapp_available(configuration):
        channel = CanalReciboChoices.MAIL
    return RECEIPT_CHANNEL_TEXTS.get(channel, "")


def send_receipt_reply(receipt, configuration, client):
    message = receipt.mensaje
    amount = None if receipt.monto is None else format_amount(receipt.monto).replace("$ ", "")
    text = fill_reply(
        configuration.mensaje_respuesta_comprobante,
        nombre=reader_name(message),
        monto=amount,
        club=configuration.club_nombre,
        via_recibo=receipt_channel_text(configuration),
    )
    reply(message, text, client, RECEIPT_REPLY)


def leave_for_manual_review(receipt, configuration, client):
    message = receipt.mensaje
    receipt.proveedor_lectura = MANUAL_PROVIDER
    receipt.socios_sugeridos = suggest_socios(message.telefono, message.bsuid, None)
    receipt.advertencias = [MANUAL_WARNING, *receipt_warnings(receipt, configuration)]
    receipt.estado = EstadoComprobanteTransferencia.PENDIENTE_APROBACION
    receipt.save()
    send_receipt_reply(receipt, configuration, client)
    return receipt


def reading_warnings(data):
    if not data.is_receipt:
        return [NOT_RECEIPT_WARNING]
    if data.amount is None:
        return [NO_AMOUNT_WARNING]
    return []


def read_receipt(receipt, file_bytes, mime_type, configuration, client, reader):
    message = receipt.mensaje
    if reader is None:
        return leave_for_manual_review(receipt, configuration, client)
    try:
        data = reader.read(file_bytes, mime_type)
    except ReceiptReadError as exc:
        logger.warning("WhatsApp: no se pudo leer el comprobante %s: %s", receipt.pk, exc)
        receipt.estado = EstadoComprobanteTransferencia.RECIBIDO
        receipt.advertencias = [str(exc)]
        receipt.save(update_fields=["estado", "advertencias", "actualizado_en"])
        return receipt
    apply_reading(receipt, data)
    original = operation_duplicate(receipt) if data.is_receipt else None
    if original:
        receipt.estado = EstadoComprobanteTransferencia.DUPLICADO
        receipt.duplicado_de = original
        receipt.save()
        reply(message, DUPLICATE_REPLY, client, RECEIPT_REPLY)
        return receipt
    receipt.socios_sugeridos = suggest_socios(message.telefono, message.bsuid, data)
    receipt.advertencias = [*reading_warnings(data), *receipt_warnings(receipt, configuration)]
    receipt.estado = EstadoComprobanteTransferencia.PENDIENTE_APROBACION
    receipt.save()
    send_receipt_reply(receipt, configuration, client)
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


def process_inbound_message(message_id, client=None, reader=None):
    from .queue import whatsapp_available

    message = MensajeWhatsApp.objects.select_related("persona").filter(
        pk=message_id, direccion=DireccionMensaje.ENTRANTE
    ).first()
    if message is None:
        return None
    configuration = ConfiguracionGeneral.load()
    if not configuration.procesar_comprobantes_whatsapp or not whatsapp_available(configuration):
        return None
    if (message.contenido or {}).get("type") in IGNORED_TYPES:
        return None
    client = client or WhatsAppClient()
    if is_receipt_file(message):
        return process_receipt(message, configuration, client, reader if reader is not None else get_receipt_reader())
    return answer_other_message(message, configuration, client)


RETRY_AFTER = timedelta(minutes=15)
RETRY_WINDOW = timedelta(days=7)


def retry_unread_receipts(client=None, reader=None, now=None):
    from .queue import whatsapp_available

    now = now or timezone.now()
    configuration = ConfiguracionGeneral.load()
    if not configuration.procesar_comprobantes_whatsapp or not whatsapp_available(configuration):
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
    EstadoComprobanteTransferencia.ILEGIBLE,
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

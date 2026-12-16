import logging

from .client import WhatsAppClient
from .services import sync_templates as sync_templates_service

logger = logging.getLogger(__name__)


def sync_templates():
    client = WhatsAppClient()
    if not client.is_configured():
        return "WhatsApp no está configurado"
    result = sync_templates_service(client)
    logger.info("WhatsApp: plantillas sincronizadas %s", result)
    return result


def dispatch_whatsapp_queue():
    from .queue import dispatch_batch

    return dispatch_batch()


def send_payment_receipt(comprobante_id):
    from comunicaciones.models import PrioridadEnvio, TipoNotificacion
    from finanzas.models import Comprobante

    from .queue import enqueue_whatsapp_notification

    receipt = (
        Comprobante.objects.select_related("pago__movimiento__cuenta_corriente__socio__persona")
        .filter(pk=comprobante_id)
        .first()
    )
    if receipt is None:
        logger.error("WhatsApp: comprobante %s no encontrado", comprobante_id)
        return None
    socio = receipt.pago.movimiento.cuenta_corriente.socio
    return enqueue_whatsapp_notification(
        titulo=f"Comprobante de pago N° {receipt.numero:08d}",
        contenido="Recibo de pago enviado por WhatsApp.",
        tipo=TipoNotificacion.COMPROBANTE_PAGO,
        socios=[socio],
        prioridad=PrioridadEnvio.CRITICA,
        comprobante=receipt,
    )


def process_inbound_message(mensaje_id):
    from .inbound import process_inbound_message as process

    result = process(mensaje_id)
    return getattr(result, "pk", None)


def process_inbound_groups():
    from .inbound import process_inbound_groups as process

    return process()


def notify_receipt_rejection(comprobante_id):
    from .approval import notify_receipt_rejection as notify

    result = notify(comprobante_id)
    return getattr(result, "pk", None)


def retry_unread_receipts():
    from .inbound import retry_unread_receipts as retry

    return retry()


def purge_old_receipt_files():
    from .inbound import purge_old_receipt_files as purge

    return purge()

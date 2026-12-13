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

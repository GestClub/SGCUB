import time

import requests
from django.conf import settings

from .phones import outbound_wa_id

RETRYABLE_STATUS = {429, 500, 502, 503, 504}

ERROR_MESSAGES = {
    131047: "La ventana de 24 horas está cerrada: solo se puede enviar una plantilla aprobada.",
    131026: "El mensaje no se pudo entregar: el número no usa WhatsApp o no aceptó las condiciones.",
    131049: "Meta no entregó el mensaje para cuidar la experiencia del destinatario (límite por usuario).",
    130429: "Se superó el límite de velocidad de envío. Se reintentará más tarde.",
    131056: "Se enviaron demasiados mensajes al mismo número en poco tiempo.",
    131064: "Meta restringió el envío de plantillas de utilidad por mal uso.",
    131031: "La cuenta de WhatsApp Business está bloqueada para enviar. Revisá el estado de salud de la cuenta (medio de pago, perfil o verificación del negocio).",
    131030: "El destinatario no está en la lista de números autorizados del número de prueba.",
    131051: "Tipo de mensaje no admitido.",
    190: "El token de acceso de WhatsApp venció o no es válido.",
}

TEMPLATE_ERROR_RANGE = range(132000, 132016)


class WhatsAppError(Exception):
    def __init__(self, message, code=None, status=None, details=""):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.details = details

    @property
    def user_message(self):
        return describe_error(self.code, self.details or self.message)


def describe_error(code, fallback=""):
    try:
        code = int(code)
    except (TypeError, ValueError):
        return fallback or "Error desconocido de WhatsApp."
    if code in ERROR_MESSAGES:
        return ERROR_MESSAGES[code]
    if code in TEMPLATE_ERROR_RANGE:
        return f"Problema con la plantilla de WhatsApp: {fallback}".strip()
    return fallback or f"Error {code} de WhatsApp."


class WhatsAppClient:
    def __init__(
        self,
        token=None,
        phone_number_id=None,
        waba_id=None,
        api_version=None,
        base_url=None,
        timeout=None,
        session=None,
        retries=2,
        backoff=1.0,
    ):
        self.token = token if token is not None else settings.WHATSAPP_ACCESS_TOKEN
        self.phone_number_id = phone_number_id if phone_number_id is not None else settings.WHATSAPP_PHONE_NUMBER_ID
        self.waba_id = waba_id if waba_id is not None else settings.WHATSAPP_WABA_ID
        self.api_version = api_version or settings.WHATSAPP_API_VERSION
        self.base_url = (base_url or settings.WHATSAPP_GRAPH_URL).rstrip("/")
        self.timeout = timeout or settings.WHATSAPP_TIMEOUT
        self.session = session or requests.Session()
        self.retries = retries
        self.backoff = backoff

    def is_configured(self):
        return bool(self.token and self.phone_number_id and self.waba_id)

    def _url(self, path):
        return f"{self.base_url}/{self.api_version}/{path.lstrip('/')}"

    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    def _raise_for_response(self, response):
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        error = payload.get("error") or {}
        details = (error.get("error_data") or {}).get("details", "")
        raise WhatsAppError(
            error.get("message") or f"HTTP {response.status_code}",
            code=error.get("code"),
            status=response.status_code,
            details=details,
        )

    def _send(self, method, url, **kwargs):
        if not self.token:
            raise WhatsAppError("Falta configurar WHATSAPP_ACCESS_TOKEN.")
        attempt = 0
        while True:
            try:
                response = self.session.request(
                    method, url, headers=self._headers(), timeout=self.timeout, **kwargs
                )
            except requests.RequestException as exc:
                if attempt >= self.retries:
                    raise WhatsAppError(f"No se pudo conectar con WhatsApp: {exc}") from exc
            else:
                if response.status_code < 400:
                    return response
                if response.status_code not in RETRYABLE_STATUS or attempt >= self.retries:
                    self._raise_for_response(response)
            attempt += 1
            time.sleep(self.backoff * attempt)

    def _json(self, method, path, **kwargs):
        return self._send(method, self._url(path), **kwargs).json()

    def _send_message(self, to, payload):
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": outbound_wa_id(to), **payload}
        data = self._json("POST", f"{self.phone_number_id}/messages", json=body)
        messages = data.get("messages") or [{}]
        return messages[0].get("id")

    def send_text(self, to, body):
        return self._send_message(to, {"type": "text", "text": {"preview_url": False, "body": body}})

    def send_document(self, to, media_id, filename, caption=None):
        document = {"id": media_id, "filename": filename}
        if caption:
            document["caption"] = caption
        return self._send_message(to, {"type": "document", "document": document})

    def send_template(self, to, template_name, language, body_params=None, header_document=None):
        components = []
        if header_document:
            components.append(
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "document",
                            "document": {
                                "id": header_document["media_id"],
                                "filename": header_document.get("filename", "documento.pdf"),
                            },
                        }
                    ],
                }
            )
        if body_params:
            components.append(
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": str(value)} for value in body_params],
                }
            )
        template = {"name": template_name, "language": {"code": language}}
        if components:
            template["components"] = components
        return self._send_message(to, {"type": "template", "template": template})

    def upload_media(self, file_bytes, mime_type, filename):
        data = self._json(
            "POST",
            f"{self.phone_number_id}/media",
            data={"messaging_product": "whatsapp", "type": mime_type},
            files={"file": (filename, file_bytes, mime_type)},
        )
        return data.get("id")

    def download_media(self, media_id):
        info = self._json("GET", media_id)
        url = info.get("url")
        if not url:
            raise WhatsAppError("Meta no devolvió la URL del archivo.")
        response = self._send("GET", url)
        return response.content, info.get("mime_type") or response.headers.get("Content-Type", "")

    def list_templates(self):
        templates = []
        url = self._url(f"{self.waba_id}/message_templates")
        params = {"fields": "id,name,language,status,category,components,rejected_reason", "limit": 100}
        while url:
            data = self._send("GET", url, params=params).json()
            templates.extend(data.get("data") or [])
            url = (data.get("paging") or {}).get("next")
            params = None
        return templates

    def _get_fields(self, node, fields, fallback_fields=None):
        try:
            return self._json("GET", node, params={"fields": ",".join(fields)})
        except WhatsAppError as exc:
            if not fallback_fields or exc.code != 100:
                raise
            return self._json("GET", node, params={"fields": ",".join(fallback_fields)})

    def get_phone_number_status(self):
        basic = ["display_phone_number", "verified_name", "quality_rating", "name_status"]
        return self._get_fields(
            self.phone_number_id,
            basic + ["whatsapp_business_manager_messaging_limit", "throughput"],
            fallback_fields=basic,
        )

    def get_pricing_analytics(self, start, end):
        field = (
            f"pricing_analytics.start({int(start)}).end({int(end)}).granularity(DAILY)"
            '.dimensions(["PRICING_CATEGORY","PRICING_TYPE"])'
        )
        data = self._get_fields(self.waba_id, [field, "currency"])
        points = [
            point
            for group in (data.get("pricing_analytics") or {}).get("data", [])
            for point in group.get("data_points", [])
        ]
        return {"currency": data.get("currency") or "", "points": points}

    def get_account_status(self):
        return self._get_fields(
            self.waba_id,
            ["name", "service_pricing_policy", "health_status", "business_verification_status"],
            fallback_fields=["name", "health_status"],
        )

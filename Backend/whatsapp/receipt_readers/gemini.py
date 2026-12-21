import base64
import json

import requests

from .base import PROMPT, SCHEMA, ReceiptReader, ReceiptReadError, receipt_from_json

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiReceiptReader(ReceiptReader):
    provider = "gemini"

    def __init__(self, api_key="", model="", timeout=60, session=None):
        if not api_key or not model:
            raise ReceiptReadError("Faltan RECEIPT_READER_API_KEY o RECEIPT_READER_MODEL para usar Gemini.")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.session = session or requests.Session()

    def read(self, file_bytes, mime_type):
        body = {
            "systemInstruction": {"parts": [{"text": f"{PROMPT}\n\nJSON schema:\n{json.dumps(SCHEMA)}"}]},
            "contents": [{
                "role": "user",
                "parts": [
                    {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(file_bytes).decode("ascii")}},
                    {"text": "Extract the receipt data from this file."},
                ],
            }],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        try:
            response = self.session.post(
                ENDPOINT.format(model=self.model),
                headers={"x-goog-api-key": self.api_key},
                json=body,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ReceiptReadError("No se pudo conectar con el lector de Gemini.") from exc
        if response.status_code >= 400:
            raise ReceiptReadError(f"El lector de Gemini respondió con error {response.status_code}.")
        try:
            parts = response.json()["candidates"][0]["content"]["parts"]
        except (ValueError, KeyError, IndexError) as exc:
            raise ReceiptReadError("El lector de Gemini no devolvió datos.") from exc
        return receipt_from_json("".join(part.get("text", "") for part in parts), self.provider)

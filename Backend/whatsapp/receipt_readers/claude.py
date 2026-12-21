import base64

from .base import PROMPT, SCHEMA, ReceiptReader, ReceiptReadError, receipt_from_json

DEFAULT_MODEL = "claude-opus-5-5"


class ClaudeReceiptReader(ReceiptReader):
    provider = "anthropic"

    def __init__(self, api_key="", model="", timeout=60):
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key or None, timeout=timeout)
        self.model = model or DEFAULT_MODEL

    def file_block(self, file_bytes, mime_type):
        data = base64.standard_b64encode(file_bytes).decode("ascii")
        block_type = "document" if mime_type == "application/pdf" else "image"
        return {"type": block_type, "source": {"type": "base64", "media_type": mime_type, "data": data}}

    def read(self, file_bytes, mime_type):
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=PROMPT,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{
                    "role": "user",
                    "content": [
                        self.file_block(file_bytes, mime_type),
                        {"type": "text", "text": "Extract the receipt data from this file."},
                    ],
                }],
            )
        except self.anthropic.APIStatusError as exc:
            raise ReceiptReadError(f"El lector de Anthropic respondió con error {exc.status_code}.") from exc
        except self.anthropic.APIConnectionError as exc:
            raise ReceiptReadError("No se pudo conectar con el lector de Anthropic.") from exc
        if response.stop_reason == "refusal":
            raise ReceiptReadError("El lector de Anthropic se negó a leer el archivo.")
        if response.stop_reason == "max_tokens":
            raise ReceiptReadError("La respuesta del lector de Anthropic quedó incompleta.")
        text = next((block.text for block in response.content if block.type == "text"), "")
        return receipt_from_json(text, self.provider)

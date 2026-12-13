import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf"}

PROMPT = """You read payment receipts sent by members of an Argentine sports club over WhatsApp.
The file may be a bank transfer receipt or something else entirely (a photo, a meme, a document that is not a payment).
Common sources: Mercado Pago, Ualá, Brubank, Naranja X, Cuenta DNI, and the home banking apps of Argentine banks.
Amounts are in Argentine pesos and usually written with a dot for thousands and a comma for decimals (for example $ 15.000,50).

Return only the JSON object described by the schema:
- is_receipt: true only if the file is a completed transfer or payment receipt.
- amount: the transferred amount as plain digits with a dot as decimal separator (for example "15000.50"), or null.
- operation_date: the operation date as YYYY-MM-DD, or null.
- operation_number: the operation, transaction or control number exactly as printed, or null.
- payer_cuit: the payer's CUIT or CUIL digits without separators, or null.
- payer_name: the payer's name as printed, or null.
- payer_bank: the payer's bank or wallet, or null.
- destination_account: the destination CBU, CVU or alias as printed, or null.
- confidence: a number between 0 and 1 with how sure you are about the amount and the date.
Never guess a value that is not printed on the file: use null instead."""

NULLABLE_STRING = {"anyOf": [{"type": "string"}, {"type": "null"}]}

SCHEMA = {
    "type": "object",
    "properties": {
        "is_receipt": {"type": "boolean"},
        "amount": NULLABLE_STRING,
        "operation_date": NULLABLE_STRING,
        "operation_number": NULLABLE_STRING,
        "payer_cuit": NULLABLE_STRING,
        "payer_name": NULLABLE_STRING,
        "payer_bank": NULLABLE_STRING,
        "destination_account": NULLABLE_STRING,
        "confidence": {"type": "number"},
    },
    "required": [
        "is_receipt",
        "amount",
        "operation_date",
        "operation_number",
        "payer_cuit",
        "payer_name",
        "payer_bank",
        "destination_account",
        "confidence",
    ],
    "additionalProperties": False,
}


class ReceiptReadError(Exception):
    pass


@dataclass
class ReceiptData:
    is_receipt: bool
    amount: Decimal | None = None
    operation_date: date | None = None
    operation_number: str = ""
    payer_cuit: str = ""
    payer_name: str = ""
    payer_bank: str = ""
    destination_account: str = ""
    confidence: Decimal = Decimal("0")
    provider: str = ""
    raw: dict = field(default_factory=dict)


def _text(value, limit):
    return str(value or "").strip()[:limit]


def parse_amount(value):
    if value in (None, ""):
        return None
    text = re.sub(r"[^\d,.\-]", "", str(value))
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        amount = Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


def parse_date(value):
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def parse_confidence(value):
    try:
        confidence = Decimal(str(value))
    except (InvalidOperation, TypeError):
        return Decimal("0")
    return min(max(confidence, Decimal("0")), Decimal("1")).quantize(Decimal("0.001"))


def receipt_from_json(payload, provider):
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError as exc:
            raise ReceiptReadError("El lector devolvió una respuesta que no es JSON.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("is_receipt"), bool):
        raise ReceiptReadError("El lector devolvió una respuesta incompleta.")
    return ReceiptData(
        is_receipt=payload["is_receipt"],
        amount=parse_amount(payload.get("amount")),
        operation_date=parse_date(payload.get("operation_date")),
        operation_number=_text(payload.get("operation_number"), 100),
        payer_cuit=re.sub(r"\D", "", str(payload.get("payer_cuit") or ""))[:20],
        payer_name=_text(payload.get("payer_name"), 150),
        payer_bank=_text(payload.get("payer_bank"), 100),
        destination_account=_text(payload.get("destination_account"), 60),
        confidence=parse_confidence(payload.get("confidence")),
        provider=provider,
        raw=payload,
    )


class ReceiptReader:
    provider = ""

    def read(self, file_bytes, mime_type):
        raise NotImplementedError

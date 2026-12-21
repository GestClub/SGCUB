import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf"}
THOUSANDS_WITH_DOTS = re.compile(r"\d{1,3}(?:\.\d{3})+")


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
    provider: str = ""
    raw: dict = field(default_factory=dict)


def parse_amount(value):
    if value in (None, ""):
        return None
    text = re.sub(r"[^\d,.\-]", "", str(value))
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    elif THOUSANDS_WITH_DOTS.fullmatch(text):
        text = text.replace(".", "")
    try:
        amount = Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


class ReceiptReader:
    provider = ""

    def read(self, file_bytes, mime_type):
        raise NotImplementedError

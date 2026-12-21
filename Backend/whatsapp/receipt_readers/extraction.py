import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

from .base import ReceiptData, parse_amount

MAX_RAW_TEXT = 20000
MAX_DATE_AGE = timedelta(days=400)

MONTHS = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}
MONTH_NAMES = {
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
}

MONEY = r"\d{1,3}(?:[. ]\d{3})+(?:,\d{1,2}|, \d{2}(?![\d%])|\d{2}(?!\d))?|\d+(?:[.,]\d{1,2})?"
GLUED_CENTS = re.compile(r"(\d{1,3}(?:\.\d{3})+)(\d{2})")
CURRENCY_AMOUNT = re.compile(rf"(?:\$|\bars\b)\s*({MONEY})")
PLAIN_AMOUNT = re.compile(rf"(?<![\d.,])({MONEY})(?![\d.,]*\d)")
AMOUNT_LABEL = re.compile(r"\b(?:importe|monto|total|transferiste|enviaste|pagaste|valor)\b")
IGNORED_AMOUNT_LABEL = re.compile(r"\b(?:saldo|disponible|comision|limite|impuesto)\b")

NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b")
TEXT_DATE = re.compile(r"\b(\d{1,2})(?:\s+de\s+|[\s/\-]+)([a-z]{3,10})\.?(?:(?:\s+de\s+|\s+del\s+|[\s/\-]+)(\d{4}))?\b")
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
DATE_LABEL = re.compile(r"\bfecha\b")

OPERATION_LABELS = [
    re.compile(r"\boperacion\b"),
    re.compile(r"\btransaccion\b"),
    re.compile(r"\bcomprobante\b"),
    re.compile(r"\breferencia\b"),
    re.compile(r"\bcontrol\b"),
    re.compile(r"\bid\b"),
]
TOKEN = re.compile(r"[a-z0-9][a-z0-9\-]{3,}")
TOKEN_EDGES = ".,;:()[]"
OCR_J = re.compile(r"(?<=[0-9A-Za-z])\](?=[0-9A-Za-z])")
CBU = re.compile(r"\d{22}")
DASHED_CUIT = re.compile(r"\d{2}-\d{7,8}-\d")
MIN_TOKEN_DIGITS = 3


@dataclass(frozen=True)
class Issuer:
    name: str
    pattern: re.Pattern
    operation_labels: tuple | None = None


ISSUERS = (
    Issuer("Cuenta DNI", re.compile(r"cuenta\W+(?:\w\W+)?dni\b|codigo de referencia"), (re.compile(r"codigo de referencia"),)),
    Issuer("Ualá", re.compile(r"uala\b"), (re.compile(r"\boperacion\b"),)),
    Issuer("ICBC", re.compile(r"\bicbc\b"), ()),
    Issuer("Mercado Pago", re.compile(r"operacion de mercado pago|^mercado pago\b"), (re.compile(r"operacion de mercado pago"),)),
    Issuer("Santander", re.compile(r"online banking personas|\bsantander rio\b"), (re.compile(r"\bcomprobante\b"),)),
)

RECEIPT_KEYWORDS = re.compile(
    r"\b(?:transferencia|transferiste|enviaste|pagaste|comprobante|operacion|cbu|cvu|alias|destinatario|"
    r"importe|monto)\b"
)


def normalize(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[ \t\u00a0]+", " ", text.lower()).strip()


def text_lines(text):
    return [(line, normalize(line)) for line in (text or "").splitlines() if line.strip()]


def money(value):
    value = value.replace(" ", "")
    glued = GLUED_CENTS.fullmatch(value)
    if glued:
        value = f"{glued.group(1)},{glued.group(2)}"
    return parse_amount(value)


def amount_in(segment, allow_plain):
    match = CURRENCY_AMOUNT.search(segment)
    if match:
        return money(match.group(1))
    if allow_plain:
        match = PLAIN_AMOUNT.search(segment)
        if match:
            return money(match.group(1))
    return None


def labeled_amount(lines):
    for index, (_, line) in enumerate(lines):
        label = AMOUNT_LABEL.search(line)
        if not label or IGNORED_AMOUNT_LABEL.search(line):
            continue
        amount = amount_in(line[label.end():], allow_plain=True)
        if amount is None and index + 1 < len(lines):
            amount = amount_in(lines[index + 1][1], allow_plain=False)
        if amount is not None:
            return amount
    return None


def largest_amount(lines):
    amounts = [
        money(match.group(1))
        for _, line in lines
        if not IGNORED_AMOUNT_LABEL.search(line)
        for match in CURRENCY_AMOUNT.finditer(line)
    ]
    amounts = [amount for amount in amounts if amount is not None]
    return max(amounts) if amounts else None


def extract_amount(lines):
    amount = labeled_amount(lines)
    return amount if amount is not None else largest_amount(lines)


def safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def full_year(value):
    year = int(value)
    return year + 2000 if year < 100 else year


def month_number(word):
    if word in MONTH_NAMES or (len(word) == 3 and word in MONTHS):
        return MONTHS.get(word[:3])
    return None


def dates_in(line, today):
    found = []
    for match in ISO_DATE.finditer(line):
        found.append((match.start(), safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))))
    for match in NUMERIC_DATE.finditer(line):
        found.append((match.start(), safe_date(full_year(match.group(3)), int(match.group(2)), int(match.group(1)))))
    for match in TEXT_DATE.finditer(line):
        month = month_number(match.group(2))
        if month is None:
            continue
        day = int(match.group(1))
        if match.group(3):
            found.append((match.start(), safe_date(int(match.group(3)), month, day)))
            continue
        guess = safe_date(today.year, month, day)
        if guess and guess > today:
            guess = safe_date(today.year - 1, month, day)
        found.append((match.start(), guess))
    return [value for _, value in sorted(found, key=lambda item: item[0]) if value]


def plausible(value, today):
    return today - MAX_DATE_AGE <= value <= today + timedelta(days=1)


def extract_date(lines, today):
    labeled = [value for _, line in lines if DATE_LABEL.search(line) for value in dates_in(line, today)]
    every = [value for _, line in lines for value in dates_in(line, today)]
    for candidates in (labeled, every):
        for value in candidates:
            if plausible(value, today):
                return value
    return every[0] if every else None


def without_dates_and_amounts(segment):
    for pattern in (ISO_DATE, NUMERIC_DATE, TEXT_DATE, TIME, CURRENCY_AMOUNT):
        segment = pattern.sub(" ", segment)
    return segment


def valid_token(token):
    if sum(char.isdigit() for char in token) < MIN_TOKEN_DIGITS:
        return False
    return not CBU.fullmatch(token) and not DASHED_CUIT.fullmatch(token)


def first_token(segment):
    for word in without_dates_and_amounts(segment).split():
        token = word.strip(TOKEN_EDGES).strip("-")
        if TOKEN.fullmatch(token) and valid_token(token):
            return token
    return ""


def as_printed(token, original):
    match = re.search(re.escape(token), original, re.IGNORECASE)
    return match.group(0) if match else token.upper()


def extract_operation_number(lines, labels=OPERATION_LABELS):
    for label in labels:
        for index, (original, line) in enumerate(lines):
            match = label.search(line)
            if not match:
                continue
            token = first_token(line[match.end():])
            if token:
                return as_printed(token, original)
            if index + 1 < len(lines):
                next_original, next_line = lines[index + 1]
                token = first_token(next_line)
                if token:
                    return as_printed(token, next_original)
    return ""


def detect_issuer(normalized):
    return next((issuer for issuer in ISSUERS if issuer.pattern.search(normalized)), None)


def extract_receipt(text, provider, source, today=None):
    today = today or date.today()
    lines = text_lines(OCR_J.sub("J", text or ""))
    normalized = " ".join(line for _, line in lines)
    issuer = detect_issuer(normalized)
    amount = extract_amount(lines)
    labels = issuer.operation_labels if issuer and issuer.operation_labels is not None else OPERATION_LABELS
    return ReceiptData(
        is_receipt=amount is not None and bool(RECEIPT_KEYWORDS.search(normalized)),
        amount=amount,
        operation_date=extract_date(lines, today),
        operation_number=extract_operation_number(lines, labels),
        payer_bank=issuer.name if issuer else "",
        provider=provider,
        raw={"source": source, "issuer": issuer.name if issuer else "", "text": (text or "")[:MAX_RAW_TEXT]},
    )

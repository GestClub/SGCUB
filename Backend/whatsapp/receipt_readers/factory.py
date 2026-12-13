from django.conf import settings

from .base import ReceiptReadError


def get_receipt_reader():
    provider = (settings.RECEIPT_READER_PROVIDER or "manual").lower()
    if provider == "manual":
        return None
    api_key = settings.RECEIPT_READER_API_KEY
    model = settings.RECEIPT_READER_MODEL
    if provider == "anthropic":
        from .claude import ClaudeReceiptReader

        return ClaudeReceiptReader(api_key=api_key, model=model)
    if provider == "gemini":
        from .gemini import GeminiReceiptReader

        return GeminiReceiptReader(api_key=api_key, model=model)
    if provider == "fake":
        from .fake import FakeReceiptReader

        return FakeReceiptReader()
    raise ReceiptReadError(f"El lector de comprobantes «{provider}» no existe.")

from django.conf import settings

from .base import ReceiptReadError


def get_receipt_reader():
    provider = (settings.RECEIPT_READER_PROVIDER or "manual").lower()
    if provider == "manual":
        return None
    if provider == "local":
        from .local import LocalReceiptReader

        return LocalReceiptReader()
    if provider == "fake":
        from .fake import FakeReceiptReader

        return FakeReceiptReader()
    raise ReceiptReadError(f"El lector de comprobantes «{provider}» no existe.")

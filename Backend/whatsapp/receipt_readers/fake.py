from .base import ReceiptData, ReceiptReader


class FakeReceiptReader(ReceiptReader):
    provider = "fake"

    def __init__(self, result=None):
        self.result = result

    def read(self, file_bytes, mime_type):
        return self.result or ReceiptData(is_receipt=False, provider=self.provider)

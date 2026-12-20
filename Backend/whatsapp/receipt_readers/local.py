import logging

from .base import ReceiptReader
from .extraction import extract_receipt

logger = logging.getLogger(__name__)

PDF_MIME_TYPE = "application/pdf"
MAX_PDF_PAGES = 2


def pdf_text(file_bytes):
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(file_bytes)
    except pdfium.PdfiumError:
        logger.warning("Comprobantes: no se pudo abrir el PDF")
        return ""
    try:
        pages = []
        for index in range(min(len(pdf), MAX_PDF_PAGES)):
            page = pdf[index]
            text_page = page.get_textpage()
            pages.append(text_page.get_text_bounded())
            text_page.close()
            page.close()
        return "\n".join(pages)
    finally:
        pdf.close()


class LocalReceiptReader(ReceiptReader):
    provider = "local"

    def read(self, file_bytes, mime_type):
        if mime_type == PDF_MIME_TYPE:
            return extract_receipt(pdf_text(file_bytes), self.provider, "pdf")
        return extract_receipt("", self.provider, "none")

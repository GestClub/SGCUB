import logging
import os
import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from django.conf import settings

from .base import ReceiptReader, ReceiptReadError
from .extraction import extract_receipt

logger = logging.getLogger(__name__)

PDF_MIME_TYPE = "application/pdf"
MAX_PDF_PAGES = 2
MIN_PDF_TEXT = 30
MAX_IMAGE_BYTES = 10 * 1024 * 1024
OCR_WIDTH = 1500
OCR_TIMEOUT = 60
OCR_LANGUAGE = "spa"
WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def tesseract_command():
    configured = settings.TESSERACT_CMD
    if configured:
        return configured if Path(configured).is_file() else None
    found = shutil.which("tesseract")
    if found:
        return found
    return str(WINDOWS_TESSERACT) if os.name == "nt" and WINDOWS_TESSERACT.is_file() else None


def low_priority():
    if os.name == "nt":
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW}
    return {"preexec_fn": lambda: os.nice(10)}


def run_tesseract(command, *arguments, timeout=OCR_TIMEOUT):
    return subprocess.run(
        [command, *arguments],
        capture_output=True,
        timeout=timeout,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        **low_priority(),
    )


def open_pdf(file_bytes):
    import pypdfium2 as pdfium

    try:
        return pdfium.PdfDocument(file_bytes)
    except pdfium.PdfiumError:
        logger.warning("Comprobantes: no se pudo abrir el PDF")
        return None


def pdf_text(file_bytes):
    pdf = open_pdf(file_bytes)
    if pdf is None:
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


def pdf_images(file_bytes):
    pdf = open_pdf(file_bytes)
    if pdf is None:
        return []
    try:
        images = []
        for index in range(min(len(pdf), MAX_PDF_PAGES)):
            page = pdf[index]
            images.append(page.render(scale=OCR_WIDTH / page.get_width()).to_pil())
            page.close()
        return images
    finally:
        pdf.close()


def file_image(file_bytes):
    from PIL import Image, UnidentifiedImageError

    if len(file_bytes) > MAX_IMAGE_BYTES:
        logger.warning("Comprobantes: la imagen supera el tamaño máximo para leerla")
        return []
    try:
        image = Image.open(BytesIO(file_bytes))
        image.load()
    except (UnidentifiedImageError, OSError):
        logger.warning("Comprobantes: no se pudo abrir la imagen")
        return []
    return [image]


def prepared(image):
    from PIL import Image, ImageOps, ImageStat

    image = ImageOps.exif_transpose(image).convert("L")
    ratio = OCR_WIDTH / image.width
    if ratio > 1.2 or ratio < 0.8:
        image = image.resize((OCR_WIDTH, round(image.height * ratio)), Image.Resampling.LANCZOS)
    if ImageStat.Stat(image).mean[0] < 128:
        image = ImageOps.invert(image)
    return ImageOps.autocontrast(image)


def image_text(command, image):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "comprobante.png")
        prepared(image).save(path)
        try:
            result = run_tesseract(command, path, "stdout", "-l", OCR_LANGUAGE, "--psm", "3")
        except subprocess.TimeoutExpired as exc:
            raise ReceiptReadError("La lectura del comprobante tardó demasiado. Se va a reintentar.") from exc
        except OSError:
            logger.exception("Comprobantes: no se pudo ejecutar Tesseract")
            return ""
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[:300]
        logger.error("Comprobantes: Tesseract terminó con error: %s", detail)
        return ""
    return result.stdout.decode("utf-8", errors="replace")


def ocr(images_of):
    command = tesseract_command()
    if command is None:
        logger.warning("Comprobantes: Tesseract no está instalado; el comprobante queda para carga manual")
        return "", "ocr_unavailable"
    return "\n".join(image_text(command, image) for image in images_of()), "ocr"


def meaningful(text):
    return sum(char.isalnum() for char in text) >= MIN_PDF_TEXT


class LocalReceiptReader(ReceiptReader):
    provider = "local"

    def read(self, file_bytes, mime_type):
        if mime_type == PDF_MIME_TYPE:
            text = pdf_text(file_bytes)
            if meaningful(text):
                return extract_receipt(text, self.provider, "pdf")
            text, source = ocr(lambda: pdf_images(file_bytes))
            return extract_receipt(text, self.provider, f"pdf_{source}")
        text, source = ocr(lambda: file_image(file_bytes))
        return extract_receipt(text, self.provider, source)

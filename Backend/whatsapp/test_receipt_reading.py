import subprocess
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from .receipt_readers import ReceiptReadError
from .receipt_readers.extraction import extract_receipt
from .receipt_readers.local import LocalReceiptReader, tesseract_command

TODAY = date(2026, 12, 20)

WALLET_RECEIPT = """Comprobante de transferencia
Viernes, 18 de diciembre de 2026 a las 14:32 hs
$ 15.000,50
Motivo: Varios
De
Juan Pérez
CUIT/CUIL: 20-30111222-3
CVU: 0000003100012345678901
Para
Club Universitario de Berisso
CBU: 0110012345678901234567
Número de operación de Mercado Pago
123456789012
"""

BANK_RECEIPT = """Transferencia realizada
Fecha: 15/12/2026   Hora: 09:41
Importe: $ 8.500,00
Cuenta destino: CBU 0110012345678901234567
Nro. de comprobante: A-00012345
Saldo disponible: $ 250.000,00
"""

APP_RECEIPT = """¡Listo! Transferiste
$ 12.000
a CLUB UNIVERSITARIO
16/12/26 18:05
ID de transacción
TRX9F8E7D6C5
"""


MERCADO_PAGO_PDF = """Comprobante de pago
Lunes, 14 de diciembre de 2026, 14:43 hs.
$ 16.48550
Origen y destino
Ana Paz
CUIL: 27111222333
Mercado Pago
Club Universitario
CUIL: 30111222334
N.° de operación de Mercado Pago
111222333444
"""

MERCADO_PAGO_SCREENSHOT = """mercado
pago

Comprobante de transferencia
18/diciembre/2026 a las 23:34.

$ 5.000

Origen y destino | Misma titularidad
<S Mercado Pago
CVU: 0000003100011122233344
CUIT/CUIL: 20-11122233-4
» Banco Santander
CBU: 0720000000000000000000
N.* de operación de Mercado Pago
555666777888

Código de identificación
3161961543982DD85B
"""

CUENTA_DNI = """¿1 Cuenta
3 DNI

ES) Comprobante de transferencia

Importe

$ 9.000,00

Origen
Ana Paz
11.122.233

Referencia

Varios

Código de referencia
000000000]AB12C3Dxy

20/12/2026 - 15:55:41hs
"""

UALA = """wualá

Comprobante de transferencia

5$428.676, 9%

28/03/2026 - 01:51 hs

Operación Transferencia
Tipo Enviada
Destino CLUB UNIVERSITARIO
Ccvu 0000003100011122233344
CUIT/CUIL destino 20-11122233-4

ID. Operación PDX4ABCD18VYLV4V20L6EY
"""

ICBC = """Detalle de movimiento ICBC
Cuenta: 0872/01001111/57
Importe: $ 87197.78
Operación: PP SIST ABIER
Fecha y hora: 14-dic-2026 23:28
CBU: 001100010000000000
Referencia: 2601111111 2
"""

SANTANDER = """Comprobante de transferencia

Importe debitado $ 25.000,00
Cuenta destino 0000003100011122233344
Cuenta débito CTA $ 501-000000/7
Fecha de ejecución 20/12/2026
N* comprobante 99911122

Recuerde que puede consultar e imprimir este comprobante ingresando al
módulo de Pagos y Transferencias en Online Banking Personas.
"""


def extract(text):
    return extract_receipt(text, "local", "test", today=TODAY)


class ReceiptExtractionTest(SimpleTestCase):
    def test_wallet_receipt(self):
        data = extract(WALLET_RECEIPT)

        self.assertTrue(data.is_receipt)
        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number),
            (Decimal("15000.50"), date(2026, 12, 18), "123456789012"),
        )

    def test_bank_receipt_skips_the_balance(self):
        data = extract(BANK_RECEIPT)

        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number),
            (Decimal("8500.00"), date(2026, 12, 15), "A-00012345"),
        )

    def test_values_on_the_line_after_their_label(self):
        data = extract(APP_RECEIPT)

        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number),
            (Decimal("12000.00"), date(2026, 12, 16), "TRX9F8E7D6C5"),
        )

    def assert_issuer(self, text, issuer, amount, operation_date, operation_number):
        data = extract(text)

        self.assertTrue(data.is_receipt)
        self.assertEqual(
            (data.payer_bank, data.amount, data.operation_date, data.operation_number),
            (issuer, Decimal(amount), operation_date, operation_number),
        )
        self.assertEqual(data.raw["issuer"], issuer)

    def test_mercado_pago_pdf_with_cents_next_to_the_amount(self):
        self.assert_issuer(MERCADO_PAGO_PDF, "Mercado Pago", "16485.50", date(2026, 12, 14), "111222333444")

    def test_mercado_pago_screenshot_ignores_the_identification_code(self):
        self.assert_issuer(MERCADO_PAGO_SCREENSHOT, "Mercado Pago", "5000", date(2026, 12, 18), "555666777888")

    def test_cuenta_dni_reference_code_fixes_a_j_read_as_bracket(self):
        self.assert_issuer(CUENTA_DNI, "Cuenta DNI", "9000", date(2026, 12, 20), "000000000JAB12C3Dxy")

    def test_uala_drops_cents_it_could_not_read(self):
        self.assert_issuer(UALA, "Ualá", "428676", date(2026, 3, 28), "PDX4ABCD18VYLV4V20L6EY")

    def test_icbc_has_no_operation_number(self):
        self.assert_issuer(ICBC, "ICBC", "87197.78", date(2026, 12, 14), "")

    def test_santander_receipt_number(self):
        self.assert_issuer(SANTANDER, "Santander", "25000", date(2026, 12, 20), "99911122")

    def test_unknown_issuer_uses_the_generic_rules(self):
        data = extract(BANK_RECEIPT)

        self.assertEqual((data.payer_bank, data.raw["issuer"]), ("", ""))

    def test_without_labels_the_largest_amount_wins_except_balances(self):
        data = extract("Transferencia\n$ 500\nEnviado $ 15.000\nSaldo $ 900.000")

        self.assertEqual(data.amount, Decimal("15000.00"))

    def test_dates_prefer_the_labeled_one_and_skip_impossible_ones(self):
        self.assertEqual(extract("Vence 10/01/2027\nFecha: 02/12/2026").operation_date, date(2026, 12, 2))
        self.assertEqual(extract("31/02/2026\n03-12-2026").operation_date, date(2026, 12, 3))
        self.assertEqual(extract("2026-12-01").operation_date, date(2026, 12, 1))

    def test_dates_without_year_belong_to_the_last_twelve_months(self):
        self.assertEqual(extract("19 de diciembre 10:15").operation_date, date(2026, 12, 19))
        self.assertEqual(extract("21 dic").operation_date, date(2025, 12, 21))

    def test_operation_number_ignores_dates_amounts_and_cuits(self):
        text = "Comprobante de pago\n18/12/2026 $ 1500\nCUIT 20-30111222-3\nOperación: 98765432"

        self.assertEqual(extract(text).operation_number, "98765432")

    def test_text_that_is_not_a_receipt(self):
        data = extract("Hola! Te mando la foto del partido del sábado")

        self.assertFalse(data.is_receipt)
        self.assertEqual((data.amount, data.operation_date, data.operation_number), (None, None, ""))

    def test_raw_text_is_kept(self):
        data = extract(BANK_RECEIPT)

        self.assertEqual(data.raw, {"source": "test", "issuer": "", "text": BANK_RECEIPT})
        self.assertEqual(data.provider, "local")


def pdf_with_lines(lines):
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    for index, line in enumerate(lines):
        pdf.drawString(72, 760 - index * 18, line)
    if not lines:
        pdf.rect(72, 600, 200, 100, fill=1)
    pdf.save()
    return buffer.getvalue()


def receipt_image(lines, dark=False):
    from PIL import Image, ImageDraw, ImageFont

    background, ink = ("black", "white") if dark else ("white", "black")
    image = Image.new("RGB", (1080, 120 + 80 * len(lines)), background)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=44)
    for index, line in enumerate(lines):
        draw.text((60, 60 + index * 80), line, fill=ink, font=font)
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def tesseract_output(text, returncode=0, stderr=b""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=text.encode(), stderr=stderr)


class LocalReceiptReaderTest(SimpleTestCase):
    def test_pdf_text_is_extracted(self):
        sent = date.today() - timedelta(days=1)
        file_bytes = pdf_with_lines([
            "Comprobante de transferencia",
            f"Fecha: {sent:%d/%m/%Y}",
            "Importe: $ 4.250,00",
            "Nro. de operacion: 55512345",
        ])

        data = LocalReceiptReader().read(file_bytes, "application/pdf")

        self.assertTrue(data.is_receipt)
        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number, data.raw["source"]),
            (Decimal("4250.00"), sent, "55512345", "pdf"),
        )

    def test_unreadable_pdf_leaves_the_fields_empty(self):
        data = LocalReceiptReader().read(b"not a pdf", "application/pdf")

        self.assertFalse(data.is_receipt)
        self.assertIsNone(data.amount)


@patch("whatsapp.receipt_readers.local.tesseract_command", return_value="tesseract")
class LocalReceiptOcrTest(SimpleTestCase):
    def read(self, file_bytes, mime_type="image/png"):
        return LocalReceiptReader().read(file_bytes, mime_type)

    def test_image_text_comes_from_tesseract_in_spanish_with_one_thread(self, _):
        with patch("whatsapp.receipt_readers.local.subprocess.run", return_value=tesseract_output(BANK_RECEIPT)) as run:
            data = self.read(receipt_image(["Comprobante"]))

        command = run.call_args.args[0]
        self.assertEqual((command[0], command[2:5]), ("tesseract", ["stdout", "-l", "spa"]))
        self.assertEqual(run.call_args.kwargs["env"]["OMP_THREAD_LIMIT"], "1")
        self.assertEqual((data.amount, data.operation_number, data.raw["source"]), (Decimal("8500.00"), "A-00012345", "ocr"))

    def test_scanned_pdf_pages_go_through_ocr(self, _):
        with patch("whatsapp.receipt_readers.local.subprocess.run", return_value=tesseract_output(BANK_RECEIPT)) as run:
            data = self.read(pdf_with_lines([]), "application/pdf")

        self.assertEqual(run.call_count, 1)
        self.assertEqual((data.amount, data.raw["source"]), (Decimal("8500.00"), "pdf_ocr"))

    def test_without_tesseract_the_fields_stay_empty(self, command):
        command.return_value = None
        with patch("whatsapp.receipt_readers.local.subprocess.run") as run:
            data = self.read(receipt_image(["Comprobante"]))

        run.assert_not_called()
        self.assertEqual((data.is_receipt, data.amount, data.raw["source"]), (False, None, "ocr_unavailable"))

    def test_a_tesseract_error_leaves_the_fields_empty(self, _):
        failed = tesseract_output("", returncode=1, stderr=b"Failed loading language 'spa'")
        with patch("whatsapp.receipt_readers.local.subprocess.run", return_value=failed):
            data = self.read(receipt_image(["Comprobante"]))

        self.assertIsNone(data.amount)

    def test_a_slow_reading_is_retried_later(self, _):
        timeout = subprocess.TimeoutExpired(cmd="tesseract", timeout=60)
        with patch("whatsapp.receipt_readers.local.subprocess.run", side_effect=timeout):
            with self.assertRaises(ReceiptReadError):
                self.read(receipt_image(["Comprobante"]))

    def test_files_that_are_not_images_are_not_read(self, _):
        with patch("whatsapp.receipt_readers.local.subprocess.run") as run:
            data = self.read(b"not an image")

        run.assert_not_called()
        self.assertIsNone(data.amount)


class CheckOcrCommandTest(SimpleTestCase):
    def test_without_tesseract_the_command_fails(self):
        with patch("whatsapp.management.commands.check_ocr.tesseract_command", return_value=None):
            with self.assertRaises(CommandError):
                call_command("check_ocr")

    def test_missing_spanish_language_fails(self):
        outputs = [tesseract_output("tesseract 5.3.0"), tesseract_output("List of available languages:\neng\nosd")]
        with patch("whatsapp.management.commands.check_ocr.tesseract_command", return_value="tesseract"):
            with patch("whatsapp.management.commands.check_ocr.run_tesseract", side_effect=outputs):
                with self.assertRaisesMessage(CommandError, "spa"):
                    call_command("check_ocr", stdout=StringIO())


@skipUnless(tesseract_command(), "Tesseract no está instalado")
class RealOcrTest(SimpleTestCase):
    LINES = ["Transferencia realizada", "Fecha: 15/12/2026", "Importe: $ 8.500,00", "Nro. de comprobante: 55512345"]

    def assert_read(self, file_bytes):
        data = extract_receipt(LocalReceiptReader().read(file_bytes, "image/png").raw["text"], "local", "ocr", today=TODAY)

        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number),
            (Decimal("8500.00"), date(2026, 12, 15), "55512345"),
        )

    def test_light_screenshot(self):
        self.assert_read(receipt_image(self.LINES))

    def test_dark_mode_screenshot(self):
        self.assert_read(receipt_image(self.LINES, dark=True))

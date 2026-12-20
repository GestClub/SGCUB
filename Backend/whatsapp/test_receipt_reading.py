from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from django.test import SimpleTestCase

from .receipt_readers.extraction import extract_receipt
from .receipt_readers.local import LocalReceiptReader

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

        self.assertEqual(data.raw, {"source": "test", "text": BANK_RECEIPT})
        self.assertEqual(data.provider, "local")


def pdf_with_lines(lines):
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    for index, line in enumerate(lines):
        pdf.drawString(72, 760 - index * 18, line)
    pdf.save()
    return buffer.getvalue()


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

from dataclasses import dataclass, field

from comunicaciones.models import TipoNotificacion
from comunicaciones.services import club_display_name, full_name
from finanzas.pdf_utils import format_amount

from .models import UsoPlantilla


@dataclass
class OutgoingMessage:
    usage: str
    params: list = field(default_factory=list)
    text: str = ""
    document: tuple | None = None
    allows_service: bool = True


def plain_amount(value):
    return format_amount(value).replace("$ ", "")


def receipt_message(delivery):
    from finanzas.receipts import receipt_filename, render_receipt_pdf

    receipt = delivery.comprobante
    data = delivery.datos_whatsapp or {}
    member_name = full_name(delivery.socio.persona)
    reader = data.get("nombre") or delivery.socio.persona.nombre.strip()
    amount = plain_amount(receipt.monto_total)
    number = f"{receipt.numero:08d}"
    club = club_display_name()
    text = (
        f"Hola {reader}, registramos tu pago de ${amount} correspondiente a {member_name}. "
        f"Te adjuntamos el recibo N° {number}. {club}."
    )
    return OutgoingMessage(
        usage=UsoPlantilla.RECIBO_PAGO,
        params=[reader, amount, member_name, number],
        text=text,
        document=(receipt_filename(receipt), render_receipt_pdf(receipt), "application/pdf"),
    )


MESSAGE_BUILDERS = {
    TipoNotificacion.COMPROBANTE_PAGO: receipt_message,
}


def build_message(delivery):
    builder = MESSAGE_BUILDERS.get(delivery.notificacion.tipo)
    return builder(delivery) if builder else None

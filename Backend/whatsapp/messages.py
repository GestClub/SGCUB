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


def reader_and_member(delivery):
    data = delivery.datos_whatsapp or {}
    persona = delivery.socio.persona
    return data.get("nombre") or persona.nombre.strip(), full_name(persona)


def due_reminder_message(delivery):
    from finanzas.receipts import render_period_label
    from finanzas.services import pending_amounts

    cuota = delivery.cuota
    reader, member = reader_and_member(delivery)
    period = render_period_label(str(cuota.periodo))
    amount = plain_amount(pending_amounts([cuota]).get(cuota.pk, 0))
    due_date = (delivery.datos_whatsapp or {}).get("vencimiento", "")
    text = (
        f"Hola {reader}, te recordamos que la cuota {period} de {member} por ${amount} vence el {due_date}. "
        f"Si ya la abonaste, desestimá este mensaje. {club_display_name()}."
    )
    return OutgoingMessage(
        usage=UsoPlantilla.RECORDATORIO_CUOTA,
        params=[reader, period, member, amount, due_date],
        text=text,
    )


def document_message(delivery):
    data = delivery.datos_whatsapp or {}
    reader, member = reader_and_member(delivery)
    document = data.get("documento", "")
    due_date = data.get("vencimiento", "")
    if data.get("vencido"):
        text = (
            f"Hola {reader}, el documento {document} de {member} se encuentra vencido desde el {due_date}. "
            "Presentá la documentación actualizada en la secretaría del club."
        )
        usage = UsoPlantilla.DOCUMENTACION_VENCIDA
    else:
        text = (
            f"Hola {reader}, el documento {document} de {member} vence el {due_date}. "
            "Para mantener la habilitación, presentá la documentación actualizada en la secretaría del club."
        )
        usage = UsoPlantilla.DOCUMENTACION_POR_VENCER
    return OutgoingMessage(usage=usage, params=[reader, document, member, due_date], text=text)


MESSAGE_BUILDERS = {
    TipoNotificacion.COMPROBANTE_PAGO: receipt_message,
    TipoNotificacion.RECORDATORIO_VENCIMIENTO: due_reminder_message,
    TipoNotificacion.DOCUMENTACION: document_message,
}


def build_message(delivery):
    builder = MESSAGE_BUILDERS.get(delivery.notificacion.tipo)
    return builder(delivery) if builder else None

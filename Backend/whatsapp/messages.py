from dataclasses import dataclass, field
from decimal import Decimal

from django.utils import timezone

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


class NoticeUnavailable(Exception):
    pass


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
    pending = pending_amounts([cuota]).get(cuota.pk, 0)
    if pending <= 0:
        raise NoticeUnavailable("La cuota ya está paga")
    amount = plain_amount(pending)
    due_date = (delivery.datos_whatsapp or {}).get("vencimiento")
    if not due_date:
        if timezone.localdate() > cuota.fecha_venc1:
            raise NoticeUnavailable("La cuota ya venció")
        due_date = cuota.fecha_venc1.strftime("%d/%m/%Y")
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


def overdue_summary(socio):
    from finanzas.delinquency import overdue_cuotas_by_account

    by_account, pending = overdue_cuotas_by_account([socio])
    cuotas = next(iter(by_account.values()), [])
    return len(cuotas), sum((pending[cuota.pk] for cuota in cuotas), Decimal("0.00"))


def overdue_message(delivery):
    count, total = overdue_summary(delivery.socio)
    if not count:
        raise NoticeUnavailable("No tiene cuotas vencidas")
    reader, member = reader_and_member(delivery)
    amount = plain_amount(total)
    text = (
        f"Hola {reader}, registramos {count} cuota(s) vencida(s) de {member} por un total de ${amount}. "
        "Ante cualquier duda comunicate con la secretaría del club."
    )
    return OutgoingMessage(usage=UsoPlantilla.CUOTAS_VENCIDAS, params=[reader, str(count), member, amount], text=text)


def debt_message(delivery):
    count, total = overdue_summary(delivery.socio)
    if total <= 0:
        raise NoticeUnavailable("No registra deuda vencida")
    reader, member = reader_and_member(delivery)
    amount = plain_amount(total)
    today = timezone.localdate().strftime("%d/%m/%Y")
    text = (
        f"Hola {reader}, la cuenta de {member} registra un saldo pendiente de ${amount} al {today}. "
        "Ante cualquier duda comunicate con la secretaría del club."
    )
    return OutgoingMessage(usage=UsoPlantilla.DEUDA, params=[reader, member, amount, today], text=text)


def pending_documents_message(delivery):
    from documental.services import pending_documents_text

    detail = pending_documents_text(delivery.socio.persona)
    if not detail:
        raise NoticeUnavailable("No tiene documentación pendiente")
    reader, member = reader_and_member(delivery)
    text = (
        f"Hola {reader}, te recordamos que {member} tiene documentación pendiente en el club: {detail}. "
        "Podés presentarla en la secretaría del club."
    )
    return OutgoingMessage(usage=UsoPlantilla.DOCUMENTACION_PENDIENTE, params=[reader, member, detail], text=text)


USAGE_BUILDERS = {
    UsoPlantilla.RECORDATORIO_CUOTA: due_reminder_message,
    UsoPlantilla.CUOTAS_VENCIDAS: overdue_message,
    UsoPlantilla.DEUDA: debt_message,
    UsoPlantilla.DOCUMENTACION_PENDIENTE: pending_documents_message,
}


MESSAGE_BUILDERS = {
    TipoNotificacion.COMPROBANTE_PAGO: receipt_message,
    TipoNotificacion.RECORDATORIO_VENCIMIENTO: due_reminder_message,
    TipoNotificacion.DOCUMENTACION: document_message,
}


def build_message(delivery):
    usage = (delivery.datos_whatsapp or {}).get("uso")
    builder = USAGE_BUILDERS.get(usage) if usage else MESSAGE_BUILDERS.get(delivery.notificacion.tipo)
    return builder(delivery) if builder else None

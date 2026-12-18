import re
from dataclasses import dataclass, field
from datetime import datetime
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
    member = full_name(delivery.socio.persona)
    amount = plain_amount(receipt.monto_total)
    number = f"{receipt.numero:08d}"
    text = (
        f"{notice_intro('notificarte')} que registramos el pago de *{member}* por un total de *${amount}*. "
        f"Te adjuntamos el recibo N°{number}.\nSaludos!"
    )
    return OutgoingMessage(
        usage=UsoPlantilla.RECIBO_PAGO,
        params=[member, amount, number],
        text=text,
        document=(receipt_filename(receipt), render_receipt_pdf(receipt), "application/pdf"),
    )


MISSING_CLUB_PHONE = "Falta cargar el teléfono del club en Configuración"
DOCUMENT_CLOSING = "_Si ya entregaste la documentación, desestima este mensaje_"
SETTLED_CLOSING = "_Si la situación ya fue normalizada, desestima este mensaje_"


def member_name(delivery):
    return full_name(delivery.socio.persona)


def club_contact_link():
    from comunicaciones.services import whatsapp_url
    from configuracion.models import ConfiguracionGeneral

    link = whatsapp_url(ConfiguracionGeneral.load().club_telefono).removeprefix("https://")
    if not link:
        raise NoticeUnavailable(MISSING_CLUB_PHONE)
    return link


def notice_intro(action):
    return f"Hola! Te escribimos del *{club_display_name()}* para {action}"


def document_text(action, member, detail, link):
    return (
        f"{notice_intro(action)} que *{member}* {detail}\n\n"
        f"Podés presentarla en la secretaría del club o enviarla al siguiente número:\n{link}\n\n"
        f"Saludos!\n\n{DOCUMENT_CLOSING}"
    )


def account_text(detail, link):
    return (
        f"{notice_intro('notificarte')} que {detail}\n\n"
        "Ante cualquier duda podés acercarte a la secretaría del club o comunicarte al siguiente número:\n"
        f"{link}\n\nSaludos!\n\n{SETTLED_CLOSING}"
    )


def days_left_label(days):
    return "falta 1 día" if days == 1 else f"faltan {days} días"


def document_detail(document, due_date, expired, today=None):
    if expired:
        return f"{document} (venció el {due_date})"
    try:
        days = (datetime.strptime(due_date, "%d/%m/%Y").date() - (today or timezone.localdate())).days
    except ValueError:
        return f"{document} (vence el {due_date})"
    if days <= 0:
        return f"{document} (vence hoy, {due_date})"
    return f"{document} (vence el {due_date}, {days_left_label(days)})"


def due_reminder_message(delivery):
    from finanzas.receipts import render_period_label
    from finanzas.services import pending_amounts

    cuota = delivery.cuota
    member = member_name(delivery)
    period = render_period_label(str(cuota.periodo))
    pending = pending_amounts([cuota]).get(cuota.pk, 0)
    if pending <= 0:
        raise NoticeUnavailable("La cuota ya está paga")
    due_date = (delivery.datos_whatsapp or {}).get("vencimiento")
    if not due_date:
        if timezone.localdate() > cuota.fecha_venc1:
            raise NoticeUnavailable("La cuota ya venció")
        due_date = cuota.fecha_venc1.strftime("%d/%m/%Y")
    text = (
        f"{notice_intro('notificarte')} que la cuota de *{period}* de *{member}* vence el *{due_date}*\n\n"
        "Podés presentarte en la secretaría del club o enviar el comprobante a este numero\n\n"
        f"Saludos!\n\n{SETTLED_CLOSING}"
    )
    return OutgoingMessage(usage=UsoPlantilla.RECORDATORIO_CUOTA, params=[member, period, due_date], text=text)


def document_message(delivery):
    data = delivery.datos_whatsapp or {}
    member = member_name(delivery)
    expired = bool(data.get("vencido"))
    detail = document_detail(data.get("documento", ""), data.get("vencimiento", ""), expired)
    link = club_contact_link()
    state = "vencida" if expired else "por vencer"
    text = document_text("notificarte", member, f"tiene la siguiente documentación {state}:\n*{detail}*", link)
    usage = UsoPlantilla.DOCUMENTACION_VENCIDA if expired else UsoPlantilla.DOCUMENTACION_POR_VENCER
    return OutgoingMessage(usage=usage, params=[member, detail, link], text=text)


def overdue_summary(socio):
    from finanzas.delinquency import overdue_cuotas_by_account

    by_account, pending = overdue_cuotas_by_account([socio])
    cuotas = next(iter(by_account.values()), [])
    return len(cuotas), sum((pending[cuota.pk] for cuota in cuotas), Decimal("0.00"))


def overdue_message(delivery):
    count, total = overdue_summary(delivery.socio)
    if not count:
        raise NoticeUnavailable("No tiene cuotas vencidas")
    member = member_name(delivery)
    amount = plain_amount(total)
    link = club_contact_link()
    text = account_text(
        f"*{member}* registra *{count} cuota(s) vencida(s)* por un total de *${amount}*", link
    )
    return OutgoingMessage(usage=UsoPlantilla.CUOTAS_VENCIDAS, params=[member, str(count), amount, link], text=text)


def debt_message(delivery):
    count, total = overdue_summary(delivery.socio)
    if total <= 0:
        raise NoticeUnavailable("No registra deuda vencida")
    member = member_name(delivery)
    amount = plain_amount(total)
    link = club_contact_link()
    text = account_text(f"*{member}* registra un saldo pendiente de *${amount}*", link)
    return OutgoingMessage(usage=UsoPlantilla.DEUDA, params=[member, amount, link], text=text)


def pending_documents_message(delivery):
    from documental.services import pending_documents_text

    detail = pending_documents_text(delivery.socio.persona)
    if not detail:
        raise NoticeUnavailable("No tiene documentación pendiente")
    member = member_name(delivery)
    link = club_contact_link()
    text = document_text(
        "recordarte", member, f"tiene la siguiente documentación pendiente en el club:\n*{detail}*", link
    )
    return OutgoingMessage(usage=UsoPlantilla.DOCUMENTACION_PENDIENTE, params=[member, detail, link], text=text)


def documents_in_state(persona, state):
    from documental.services import persona_pending_documents

    return [document for document in persona_pending_documents(persona) if document["estado"] == state]


def documents_detail(documents, expired):
    return ", ".join(
        document_detail(document["tipo_documento_nombre"], f"{document['fecha_vencimiento']:%d/%m/%Y}", expired)
        for document in documents
    )


def documents_state_message(delivery, expired):
    from documental.services import POR_VENCER, VENCIDO

    documents = documents_in_state(delivery.socio.persona, VENCIDO if expired else POR_VENCER)
    if not documents:
        raise NoticeUnavailable("No tiene documentación vencida" if expired else "No tiene documentación por vencer")
    member = member_name(delivery)
    detail = documents_detail(documents, expired)
    link = club_contact_link()
    state = "vencida" if expired else "por vencer"
    text = document_text("notificarte", member, f"tiene la siguiente documentación {state}:\n*{detail}*", link)
    usage = UsoPlantilla.DOCUMENTACION_VENCIDA if expired else UsoPlantilla.DOCUMENTACION_POR_VENCER
    return OutgoingMessage(usage=usage, params=[member, detail, link], text=text)


def expiring_documents_message(delivery):
    return documents_state_message(delivery, expired=False)


def expired_documents_message(delivery):
    return documents_state_message(delivery, expired=True)


ANNOUNCEMENT_HEADER = "Novedades:"
TEMPLATE_PARAM = re.compile(r"\{\{(\d+)\}\}")


def single_line(text):
    return " ".join(str(text or "").split())


def template_parts(template):
    parts = {"encabezado": "", "cuerpo": "", "pie": ""}
    keys = {"HEADER": "encabezado", "BODY": "cuerpo", "FOOTER": "pie"}
    for component in (template.componentes if template else None) or []:
        key = keys.get(str(component.get("type", "")).upper())
        if key and component.get("text"):
            parts[key] = component["text"]
    return parts


def fill_template_params(text, values):
    return TEMPLATE_PARAM.sub(lambda match: values[int(match.group(1)) - 1] if int(match.group(1)) <= len(values) else match.group(0), text)


def announcement_text(template, text):
    parts = template_parts(template)
    if not parts["cuerpo"]:
        return f"*{ANNOUNCEMENT_HEADER}*\n\n{text}\n\n_{club_display_name()}_"
    lines = [f"*{parts['encabezado']}*" if parts["encabezado"] else "", fill_template_params(parts["cuerpo"], [text])]
    if parts["pie"]:
        lines.append(f"_{parts['pie']}_")
    return "\n\n".join(line for line in lines if line)


def announcement_message(delivery):
    from .services import approved_template

    text = str((delivery.datos_whatsapp or {}).get("texto") or "").strip()
    if not text:
        raise NoticeUnavailable("Falta el texto del comunicado")
    return OutgoingMessage(
        usage=UsoPlantilla.COMUNICADO,
        params=[single_line(text)],
        text=announcement_text(approved_template(UsoPlantilla.COMUNICADO), text),
    )


def rejection_reason(text):
    return single_line(text).rstrip(" .")


def rejection_message(delivery):
    from django.utils import timezone

    from .inbound import reader_name
    from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia

    receipt_id = (delivery.datos_whatsapp or {}).get("comprobante_whatsapp_id")
    receipt = ComprobanteTransferencia.objects.select_related("mensaje").filter(pk=receipt_id).first()
    if receipt is None or receipt.estado != EstadoComprobanteTransferencia.RECHAZADO:
        raise NoticeUnavailable("El comprobante ya no está rechazado")
    reader = reader_name(receipt.mensaje) or "socio"
    amount = plain_amount(receipt.monto) if receipt.monto is not None else "-"
    sent_on = timezone.localtime(receipt.mensaje.creado_en).strftime("%d/%m/%Y")
    reason = rejection_reason(receipt.motivo_rechazo)
    text = (
        f"Hola *{reader}*, no pudimos validar el comprobante de transferencia por *${amount}* enviado el *{sent_on}*.\n"
        f"*Motivo:* {reason}.\n\nPor favor, comunicate con la secretaría del club."
    )
    return OutgoingMessage(usage=UsoPlantilla.COMPROBANTE_RECHAZADO, params=[reader, amount, sent_on, reason], text=text)


USAGE_BUILDERS = {
    UsoPlantilla.RECORDATORIO_CUOTA: due_reminder_message,
    UsoPlantilla.CUOTAS_VENCIDAS: overdue_message,
    UsoPlantilla.DEUDA: debt_message,
    UsoPlantilla.DOCUMENTACION_PENDIENTE: pending_documents_message,
    UsoPlantilla.DOCUMENTACION_POR_VENCER: expiring_documents_message,
    UsoPlantilla.DOCUMENTACION_VENCIDA: expired_documents_message,
    UsoPlantilla.COMUNICADO: announcement_message,
    UsoPlantilla.COMPROBANTE_RECHAZADO: rejection_message,
}

PARAM_NAMES = {
    UsoPlantilla.RECORDATORIO_CUOTA: ("socio", "periodo", "vencimiento"),
    UsoPlantilla.CUOTAS_VENCIDAS: ("socio", "cantidad", "monto", "enlace"),
    UsoPlantilla.DEUDA: ("socio", "monto", "enlace"),
    UsoPlantilla.DOCUMENTACION_PENDIENTE: ("socio", "detalle", "enlace"),
    UsoPlantilla.DOCUMENTACION_POR_VENCER: ("socio", "detalle", "enlace"),
    UsoPlantilla.DOCUMENTACION_VENCIDA: ("socio", "detalle", "enlace"),
    UsoPlantilla.COMUNICADO: ("texto",),
    UsoPlantilla.COMPROBANTE_RECHAZADO: ("nombre", "monto", "fecha", "motivo"),
}


def named_values(message):
    return dict(zip(PARAM_NAMES.get(message.usage, ()), message.params))


def template_model(template, usage):
    names = PARAM_NAMES.get(usage, ())
    tokens = [f"{{{name}}}" for name in names]
    return {key: fill_template_params(value, tokens) for key, value in template_parts(template).items()}


MESSAGE_BUILDERS = {
    TipoNotificacion.COMPROBANTE_PAGO: receipt_message,
    TipoNotificacion.RECORDATORIO_VENCIMIENTO: due_reminder_message,
    TipoNotificacion.DOCUMENTACION: document_message,
}


def build_message(delivery):
    usage = (delivery.datos_whatsapp or {}).get("uso")
    builder = USAGE_BUILDERS.get(usage) if usage else MESSAGE_BUILDERS.get(delivery.notificacion.tipo)
    return builder(delivery) if builder else None

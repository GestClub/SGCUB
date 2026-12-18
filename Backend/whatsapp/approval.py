import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from auditoria.models import AccionAuditoriaChoices, EntidadAuditoriaChoices, ModuloAuditoriaChoices
from auditoria.services import AuditEntity, record_event
from configuracion.models import ConfiguracionGeneral
from finanzas.models import MedioPago
from finanzas.pdf_utils import format_amount
from finanzas.services import drop_late_fees_not_due, register_payment

from .matching import AllocationError, allocate_payment
from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia, UsoPlantilla
from .messages import plain_amount

logger = logging.getLogger(__name__)

PENDING_STATES = [
    EstadoComprobanteTransferencia.PENDIENTE_APROBACION,
    EstadoComprobanteTransferencia.RECIBIDO,
    EstadoComprobanteTransferencia.DUPLICADO,
]
TRANSFER_METHOD = "Transferencia"


class ApprovalError(ValueError):
    pass


def default_payment_method():
    methods = MedioPago.objects.filter(activo=True)
    method = methods.filter(codigo=TRANSFER_METHOD).first() or methods.filter(nombre__icontains="transfer").first()
    return method.codigo if method else ""


def lock_pending(receipt_id):
    receipt = ComprobanteTransferencia.objects.select_for_update().filter(pk=receipt_id).first()
    if receipt is None:
        raise ApprovalError("El comprobante no existe.")
    if receipt.estado not in PENDING_STATES:
        raise ApprovalError(f"Este comprobante ya fue {receipt.get_estado_display().lower()}.")
    return receipt


def audit_entity(receipt):
    return AuditEntity(EntidadAuditoriaChoices.COMPROBANTE_WHATSAPP, receipt.pk, f"WhatsApp #{receipt.pk}")


def ensure_not_approved_before(receipt, amount):
    if not receipt.numero_operacion:
        return
    previous = (
        ComprobanteTransferencia.objects.filter(
            numero_operacion=receipt.numero_operacion,
            monto=amount,
            estado=EstadoComprobanteTransferencia.APROBADO,
        )
        .exclude(pk=receipt.pk)
        .first()
    )
    if previous:
        raise ApprovalError(
            f"La operación {receipt.numero_operacion} por ese monto ya se aprobó en el comprobante N° {previous.pk}."
        )


def ensure_operation_date(receipt, operation_date):
    from .inbound import sent_on

    sent = sent_on(receipt.mensaje)
    if operation_date > sent:
        raise ApprovalError(
            f"La fecha de operación no puede ser posterior al {sent:%d/%m/%Y}, el día en que se envió el comprobante."
        )


def apply_operation_data(receipt, amount, operation_date, operation_number):
    ensure_operation_date(receipt, operation_date)
    receipt.monto = amount
    receipt.fecha_operacion = operation_date
    receipt.numero_operacion = (operation_number or "").strip()


def receipt_goes_by_chat(receipt):
    from .queue import whatsapp_available
    from .services import is_service_window_open

    configuration = ConfiguracionGeneral.load()
    return (
        configuration.enviar_recibo_en_ventana
        and bool(receipt.telefono)
        and whatsapp_available(configuration)
        and is_service_window_open(receipt.telefono, receipt.bsuid)
    )


def payment_parts(socio_ids, amount, paid_on):
    if len(set(socio_ids)) != len(socio_ids):
        raise ApprovalError("Elegiste el mismo socio más de una vez.")
    try:
        allocation = allocate_payment(socio_ids, amount, paid_on)
    except AllocationError as exc:
        raise ApprovalError(str(exc)) from exc
    surplus = Decimal(allocation["sobrante"])
    if surplus > 0:
        raise ApprovalError(f"El monto supera la deuda de los socios elegidos por {format_amount(surplus)}.")
    return [part for part in allocation["socios"] if Decimal(part["monto"]) > 0]


@transaction.atomic
def approve_receipt(
    receipt_id, socio_ids, amount, operation_date, operation_number="", payment_method="", note="", user=None
):
    receipt = lock_pending(receipt_id)
    apply_operation_data(receipt, amount, operation_date, operation_number)
    ensure_not_approved_before(receipt, amount)
    payment_method = payment_method or default_payment_method()
    if not payment_method:
        raise ApprovalError("No hay un medio de pago de transferencia habilitado.")
    operation = f" (operación {receipt.numero_operacion})" if receipt.numero_operacion else ""
    note = (note or f"Transferencia del {operation_date:%d/%m/%Y} recibida por WhatsApp{operation}")[:200]
    by_chat = receipt_goes_by_chat(receipt)
    vouchers = []
    for part in payment_parts(socio_ids, amount, operation_date):
        part_amount = Decimal(part["monto"])
        for cuota in part["cuotas"]:
            if Decimal(cuota["recargos_quitados"]) > 0:
                drop_late_fees_not_due(cuota["cuota_id"], operation_date, user)
        payment, voucher = register_payment(
            part["socio_id"],
            [cuota["cuota_id"] for cuota in part["cuotas"]],
            [{"medio_de_pago": payment_method, "monto": part_amount}],
            part_amount,
            note,
            user,
            validated_receipt=True,
            notify_receipt=not by_chat,
        )
        receipt.pagos.add(payment)
        vouchers.append(voucher)
        record_event(
            ModuloAuditoriaChoices.FINANZAS,
            AccionAuditoriaChoices.COMPROBANTE_WHATSAPP_APROBADO,
            f"Comprobante de WhatsApp aprobado como recibo N° {voucher.numero:08d}",
            entity=audit_entity(receipt),
            socio=payment.movimiento.cuenta_corriente.socio,
            amount=part_amount,
            detail={"pago_id": payment.pk, "comprobante_id": voucher.pk, "telefono": receipt.telefono},
            user=user,
        )
    if by_chat:
        from .queue import enqueue_chat_receipt

        for voucher in vouchers:
            enqueue_chat_receipt(voucher, receipt.telefono, receipt.mensaje.persona)
    receipt.socios.set({voucher.pago.movimiento.cuenta_corriente.socio_id for voucher in vouchers})
    receipt.estado = EstadoComprobanteTransferencia.APROBADO
    receipt.resuelto_por = user
    receipt.resuelto_en = timezone.now()
    receipt.save()
    return receipt, vouchers


def reject_receipt(receipt_id, reason, amount, operation_date, operation_number="", user=None, socio_ids=()):
    from padron.models import Socio

    reason = (reason or "").strip()
    if not reason:
        raise ApprovalError("Ingresá el motivo del rechazo.")
    socio_ids = set(socio_ids)
    if Socio.objects.filter(pk__in=socio_ids).count() != len(socio_ids):
        raise ApprovalError("Uno de los socios elegidos no existe.")
    with transaction.atomic():
        receipt = lock_pending(receipt_id)
        apply_operation_data(receipt, amount, operation_date, operation_number)
        receipt.socios.set(socio_ids)
        receipt.estado = EstadoComprobanteTransferencia.RECHAZADO
        receipt.motivo_rechazo = reason[:300]
        receipt.resuelto_por = user
        receipt.resuelto_en = timezone.now()
        receipt.save()
        record_event(
            ModuloAuditoriaChoices.FINANZAS,
            AccionAuditoriaChoices.COMPROBANTE_WHATSAPP_RECHAZADO,
            "Comprobante de WhatsApp rechazado",
            entity=audit_entity(receipt),
            reason=reason,
            amount=receipt.monto,
            detail={"telefono": receipt.telefono},
            user=user,
        )
        if ConfiguracionGeneral.load().notificar_rechazo_comprobante and receipt.telefono:
            transaction.on_commit(lambda: queue_rejection_notice(receipt.pk))
    return receipt


def discard_receipt(receipt_id, user=None):
    with transaction.atomic():
        receipt = lock_pending(receipt_id)
        receipt.estado = EstadoComprobanteTransferencia.NO_ES_COMPROBANTE
        receipt.resuelto_por = user
        receipt.resuelto_en = timezone.now()
        receipt.save()
        record_event(
            ModuloAuditoriaChoices.FINANZAS,
            AccionAuditoriaChoices.COMPROBANTE_WHATSAPP_DESCARTADO,
            "Archivo de WhatsApp marcado como «No es un comprobante»",
            entity=audit_entity(receipt),
            detail={"telefono": receipt.telefono},
            user=user,
        )
    return receipt


def queue_rejection_notice(receipt_id):
    from django_q.tasks import async_task

    try:
        async_task("whatsapp.tasks.notify_receipt_rejection", receipt_id)
    except Exception:
        logger.exception("WhatsApp: no se pudo encolar el aviso de rechazo del comprobante %s", receipt_id)


def notify_receipt_rejection(receipt_id, client=None):
    from .client import WhatsAppClient
    from .inbound import reader_name
    from .services import approved_template, is_service_window_open, send_template_message, send_text_message

    receipt = ComprobanteTransferencia.objects.select_related("mensaje__persona").filter(pk=receipt_id).first()
    if receipt is None or receipt.estado != EstadoComprobanteTransferencia.RECHAZADO or not receipt.telefono:
        return None
    client = client or WhatsAppClient()
    reader = reader_name(receipt.mensaje) or "socio"
    amount = plain_amount(receipt.monto) if receipt.monto is not None else "-"
    sent_on = timezone.localtime(receipt.mensaje.creado_en).strftime("%d/%m/%Y")
    reason = receipt.motivo_rechazo.replace("\n", " ")
    if is_service_window_open(receipt.telefono, receipt.bsuid):
        text = (
            f"Hola *{reader}*, no pudimos validar el comprobante de transferencia por *${amount}* enviado el *{sent_on}*.\n"
            f"*Motivo:* {reason}.\n\nPor favor, comunicate con la secretaría del club."
        )
        return send_text_message(receipt.telefono, text, client=client, person=receipt.mensaje.persona)
    template = approved_template(UsoPlantilla.COMPROBANTE_RECHAZADO)
    if template is None:
        logger.warning("WhatsApp: no hay plantilla aprobada para avisar el rechazo del comprobante %s", receipt.pk)
        return None
    return send_template_message(
        receipt.telefono, template, [reader, amount, sent_on, reason], client=client, person=receipt.mensaje.persona
    )

import json
import logging
from decimal import Decimal

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .client import WhatsAppError
from .inbound import INBOUND_GROUPS_TASK
from .models import CategoriaPlantilla, UsoPlantilla
from .notices import NoticeError, notices_enabled, prepare_notice, send_notice
from .serializers import (
    ComprobanteTransferenciaListSerializer,
    ComprobanteTransferenciaSerializer,
    EnvioWhatsAppSerializer,
    PlantillaWhatsAppSerializer,
)
from .services import approved_template, integration_status, sync_templates, visible_templates
from .webhook import handle_payload, verify_signature

logger = logging.getLogger(__name__)


def _enqueue_inbound(message_ids):
    from django_q.tasks import async_task

    from configuracion.models import ConfiguracionGeneral

    if not message_ids or ConfiguracionGeneral.load().minutos_espera_respuesta:
        return
    try:
        async_task(INBOUND_GROUPS_TASK, save=False)
    except Exception:
        logger.exception("WhatsApp: no se pudieron encolar los mensajes entrantes %s", message_ids)


@csrf_exempt
def webhook(request):
    if request.method == "GET":
        mode = request.GET.get("hub.mode")
        token = request.GET.get("hub.verify_token")
        challenge = request.GET.get("hub.challenge", "")
        if mode == "subscribe" and settings.WHATSAPP_VERIFY_TOKEN and token == settings.WHATSAPP_VERIFY_TOKEN:
            return HttpResponse(challenge, content_type="text/plain")
        return HttpResponseForbidden()
    if request.method != "POST":
        return HttpResponse(status=405)
    if not verify_signature(request.body, request.headers.get("X-Hub-Signature-256", "")):
        return HttpResponseForbidden()
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponseBadRequest()
    try:
        result = handle_payload(payload)
    except Exception:
        logger.exception("WhatsApp: error al procesar el webhook")
        return HttpResponse(status=500)
    _enqueue_inbound(result["messages"])
    return JsonResponse({"ok": True})


def _alerts():
    recategorized = visible_templates().filter(
        categoria=CategoriaPlantilla.MARKETING,
        categoria_anterior=CategoriaPlantilla.UTILITY,
    )
    return [
        f"La plantilla {template.nombre} ({template.idioma}) pasó de utilidad a marketing y ahora tiene otro costo."
        for template in recategorized
    ]


@extend_schema(tags=["WhatsApp"], summary="Estado de la integración con WhatsApp")
@api_view(["GET"])
def status_view(request):
    data = integration_status()
    data["habilitado_entorno"] = settings.WHATSAPP_ENABLED
    data["plantillas"] = PlantillaWhatsAppSerializer(visible_templates(), many=True).data
    data["alertas"] = _alerts()
    return Response(data)


@extend_schema(tags=["WhatsApp"], summary="Listado de plantillas de WhatsApp")
@api_view(["GET"])
def template_list(request):
    queryset = visible_templates()
    usage = request.query_params.get("uso")
    if usage:
        queryset = queryset.filter(uso=usage)
    state = request.query_params.get("estado")
    if state:
        queryset = queryset.filter(estado=state)
    return Response(PlantillaWhatsAppSerializer(queryset, many=True).data)


@extend_schema(tags=["WhatsApp"], summary="Asigna el uso de una plantilla")
@api_view(["PATCH"])
def template_detail(request, pk):
    template = get_object_or_404(visible_templates(), pk=pk)
    serializer = PlantillaWhatsAppSerializer(template, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@extend_schema(tags=["WhatsApp"], summary="Sincroniza las plantillas desde Meta")
@api_view(["POST"])
def sync_templates_view(request):
    try:
        result = sync_templates()
    except WhatsAppError as exc:
        return Response({"detail": exc.user_message}, status=502)
    return Response(result)


def _id_list(value):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise NoticeError("Se esperaba una lista de identificadores.")
    try:
        return [int(item) for item in value]
    except (TypeError, ValueError):
        raise NoticeError("Los identificadores deben ser números.")


def _notice_request(data):
    return str(data.get("uso") or ""), _id_list(data.get("socios")), _id_list(data.get("cuotas"))


def _public(recipient):
    return {key: value for key, value in recipient.items() if key != "envio"}


@extend_schema(tags=["WhatsApp"], summary="Indica si se pueden enviar avisos por WhatsApp desde las tablas")
@api_view(["GET"])
def notice_availability(request):
    return Response({"habilitado": notices_enabled()})


@extend_schema(tags=["WhatsApp"], summary="Prepara un aviso por WhatsApp y muestra a quiénes llega")
@api_view(["POST"])
def notice_preview(request):
    try:
        usage, socio_ids, cuota_ids = _notice_request(request.data)
        recipients, excluded = prepare_notice(usage, socio_ids, cuota_ids)
    except NoticeError as exc:
        return Response({"detail": str(exc)}, status=400)
    template = approved_template(usage)
    return Response({
        "uso": usage,
        "uso_display": UsoPlantilla(usage).label,
        "habilitado": notices_enabled(),
        "plantilla": PlantillaWhatsAppSerializer(template).data if template else None,
        "destinatarios": [_public(recipient) for recipient in recipients],
        "excluidos": excluded,
    })


@extend_schema(tags=["WhatsApp"], summary="Encola un aviso por WhatsApp con una plantilla aprobada")
@api_view(["POST"])
def notice_send(request):
    user = request.user if request.user.is_authenticated else None
    try:
        usage, socio_ids, cuota_ids = _notice_request(request.data)
        notificacion, recipients, excluded = send_notice(usage, socio_ids, cuota_ids, user=user)
    except NoticeError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response({"id": notificacion.pk, "enviados": len(recipients), "excluidos": len(excluded)}, status=201)


DELIVERY_HISTORY_LIMIT = 500


@extend_schema(tags=["WhatsApp"], summary="Historial de envíos por WhatsApp")
@api_view(["GET"])
def delivery_list(request):
    from django.db.models import Prefetch

    from comunicaciones.models import CanalNotificacion, EnvioNotificacion

    from .models import MensajeWhatsApp

    deliveries = (
        EnvioNotificacion.objects.filter(canal=CanalNotificacion.WHATSAPP)
        .select_related("notificacion", "socio__persona")
        .prefetch_related(Prefetch("mensajes_whatsapp", queryset=MensajeWhatsApp.objects.select_related("plantilla")))
        .order_by("-notificacion__fecha_creacion", "-pk")[:DELIVERY_HISTORY_LIMIT]
    )
    return Response(EnvioWhatsAppSerializer(deliveries, many=True).data)


RECEIPT_LIST_LIMIT = 300


def _receipts():
    from .models import ComprobanteTransferencia

    return ComprobanteTransferencia.objects.select_related("mensaje__persona", "resuelto_por").prefetch_related("socios__persona")


@extend_schema(tags=["WhatsApp"], summary="Comprobantes de transferencia recibidos por WhatsApp")
@api_view(["GET"])
def receipt_list(request):
    receipts = _receipts()
    state = request.query_params.get("estado")
    if state:
        receipts = receipts.filter(estado__in=state.split(","))
    return Response(ComprobanteTransferenciaListSerializer(receipts[:RECEIPT_LIST_LIMIT], many=True).data)


@extend_schema(tags=["WhatsApp"], summary="Cantidad de comprobantes pendientes de aprobación")
@api_view(["GET"])
def pending_receipt_count(request):
    from .approval import PENDING_STATES

    return Response({"cantidad": _receipts().filter(estado__in=PENDING_STATES).count()})


@extend_schema(tags=["WhatsApp"], summary="Detalle de un comprobante recibido por WhatsApp")
@api_view(["GET"])
def receipt_detail(request, pk):
    return Response(ComprobanteTransferenciaSerializer(get_object_or_404(_receipts(), pk=pk)).data)


@extend_schema(tags=["WhatsApp"], summary="Archivo de un comprobante recibido por WhatsApp")
@api_view(["GET"])
def receipt_file(request, pk):
    from django.http import FileResponse, Http404

    receipt = get_object_or_404(_receipts(), pk=pk)
    if not receipt.archivo or receipt.archivo_eliminado_en:
        raise Http404("El archivo ya no está disponible.")
    return FileResponse(receipt.archivo.open("rb"), content_type=receipt.tipo_mime or "application/octet-stream")


class OperationDataSerializer(serializers.Serializer):
    monto = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    fecha_operacion = serializers.DateField()
    numero_operacion = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


class ApproveReceiptSerializer(OperationDataSerializer):
    socio_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)
    medio_de_pago = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    observacion = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class RejectReceiptSerializer(OperationDataSerializer):
    motivo = serializers.CharField(max_length=300, allow_blank=True)
    socio_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, default=list)


@extend_schema(tags=["WhatsApp"], summary="Aprueba un comprobante y registra el pago", request=ApproveReceiptSerializer)
@api_view(["POST"])
def approve_receipt_view(request, pk):
    from finanzas.models import CuentaCorriente
    from finanzas.services import ComprobanteInvalidoError, PagoInvalidoError

    from .approval import ApprovalError, approve_receipt

    serializer = ApproveReceiptSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = request.user if request.user.is_authenticated else None
    try:
        receipt, _ = approve_receipt(
            pk, data["socio_ids"], data["monto"], data["fecha_operacion"], data["numero_operacion"],
            data["medio_de_pago"], data["observacion"], user,
        )
    except CuentaCorriente.DoesNotExist:
        return Response({"detail": "Uno de los socios no tiene cuenta corriente."}, status=400)
    except (ApprovalError, PagoInvalidoError, ComprobanteInvalidoError) as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(ComprobanteTransferenciaSerializer(_receipts().get(pk=receipt.pk)).data)


@extend_schema(tags=["WhatsApp"], summary="Rechaza un comprobante recibido por WhatsApp", request=RejectReceiptSerializer)
@api_view(["POST"])
def reject_receipt_view(request, pk):
    from .approval import ApprovalError, reject_receipt

    serializer = RejectReceiptSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = request.user if request.user.is_authenticated else None
    try:
        receipt = reject_receipt(
            pk, data["motivo"], data["monto"], data["fecha_operacion"], data["numero_operacion"], user, data["socio_ids"]
        )
    except ApprovalError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(ComprobanteTransferenciaSerializer(_receipts().get(pk=receipt.pk)).data)


@extend_schema(tags=["WhatsApp"], summary="Marca un archivo recibido por WhatsApp como «No es un comprobante»", request=None)
@api_view(["POST"])
def discard_receipt_view(request, pk):
    from .approval import ApprovalError, discard_receipt

    user = request.user if request.user.is_authenticated else None
    try:
        receipt = discard_receipt(pk, user)
    except ApprovalError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(ComprobanteTransferenciaSerializer(_receipts().get(pk=receipt.pk)).data)


def _socio_ids(request):
    return [int(value) for value in request.query_params.get("socios", "").split(",") if value]


@extend_schema(tags=["WhatsApp"], summary="Valor de la cuota más antigua de cada socio a la fecha de la transferencia")
@api_view(["GET"])
def receipt_suggested_amount(request):
    from .matching import suggested_amount

    try:
        socio_ids = _socio_ids(request)
    except ValueError:
        return Response({"detail": "Los socios deben ser números."}, status=400)
    try:
        paid_on = parse_date(request.query_params.get("fecha") or "")
    except ValueError:
        paid_on = None
    if not socio_ids or paid_on is None:
        return Response({"detail": "Indicá los socios y la fecha."}, status=400)
    return Response(suggested_amount(socio_ids, paid_on))


@extend_schema(tags=["WhatsApp"], summary="Cómo se imputaría un comprobante entre los socios elegidos")
@api_view(["GET"])
def receipt_allocation(request):
    from .matching import AllocationError, allocate_payment
    from .receipt_readers.base import parse_amount

    try:
        socio_ids = _socio_ids(request)
    except ValueError:
        return Response({"detail": "Los socios deben ser números."}, status=400)
    amount = parse_amount(request.query_params.get("monto"))
    if not socio_ids or amount is None or amount <= 0:
        return Response({"detail": "Indicá los socios y el monto."}, status=400)
    try:
        paid_on = parse_date(request.query_params.get("fecha") or "")
    except ValueError:
        return Response({"detail": "La fecha no es válida."}, status=400)
    try:
        return Response(allocate_payment(socio_ids, amount, paid_on))
    except AllocationError as exc:
        return Response({"detail": str(exc)}, status=400)

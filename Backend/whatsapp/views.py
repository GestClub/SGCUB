import json
import logging

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .client import WhatsAppError
from .models import CategoriaPlantilla, PlantillaWhatsApp, UsoPlantilla
from .notices import NoticeError, notices_enabled, prepare_notice, send_notice
from .serializers import EnvioWhatsAppSerializer, PlantillaWhatsAppSerializer
from .services import approved_template, integration_status, sync_templates
from .webhook import handle_payload, verify_signature

logger = logging.getLogger(__name__)


def _enqueue_inbound(message_ids):
    from django_q.tasks import async_task

    for message_id in message_ids:
        try:
            async_task("whatsapp.tasks.process_inbound_message", message_id)
        except Exception:
            logger.exception("WhatsApp: no se pudo encolar el mensaje entrante %s", message_id)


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
    recategorized = PlantillaWhatsApp.objects.filter(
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
    data["plantillas"] = PlantillaWhatsAppSerializer(PlantillaWhatsApp.objects.all(), many=True).data
    data["alertas"] = _alerts()
    return Response(data)


@extend_schema(tags=["WhatsApp"], summary="Listado de plantillas de WhatsApp")
@api_view(["GET"])
def template_list(request):
    queryset = PlantillaWhatsApp.objects.all()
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
    template = get_object_or_404(PlantillaWhatsApp, pk=pk)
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

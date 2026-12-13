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
from .models import CategoriaPlantilla, PlantillaWhatsApp
from .serializers import PlantillaWhatsAppSerializer
from .services import integration_status, sync_templates
from .webhook import handle_payload, verify_signature

logger = logging.getLogger(__name__)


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
        handle_payload(payload)
    except Exception:
        logger.exception("WhatsApp: error al procesar el webhook")
        return HttpResponse(status=500)
    return JsonResponse({"ok": True})


def _alerts():
    recategorizadas = PlantillaWhatsApp.objects.filter(
        categoria=CategoriaPlantilla.MARKETING,
        categoria_anterior=CategoriaPlantilla.UTILITY,
    )
    return [
        f"La plantilla {plantilla.nombre} ({plantilla.idioma}) pasó de utilidad a marketing y ahora tiene otro costo."
        for plantilla in recategorizadas
    ]


@extend_schema(tags=["WhatsApp"], summary="Estado de la integración con WhatsApp")
@api_view(["GET"])
def estado(request):
    data = integration_status()
    data["habilitado_entorno"] = settings.WHATSAPP_ENABLED
    data["plantillas"] = PlantillaWhatsAppSerializer(PlantillaWhatsApp.objects.all(), many=True).data
    data["alertas"] = _alerts()
    return Response(data)


@extend_schema(tags=["WhatsApp"], summary="Listado de plantillas de WhatsApp")
@api_view(["GET"])
def plantillas(request):
    queryset = PlantillaWhatsApp.objects.all()
    uso = request.query_params.get("uso")
    if uso:
        queryset = queryset.filter(uso=uso)
    estado_param = request.query_params.get("estado")
    if estado_param:
        queryset = queryset.filter(estado=estado_param)
    return Response(PlantillaWhatsAppSerializer(queryset, many=True).data)


@extend_schema(tags=["WhatsApp"], summary="Asigna el uso de una plantilla")
@api_view(["PATCH"])
def plantilla_detalle(request, pk):
    plantilla = get_object_or_404(PlantillaWhatsApp, pk=pk)
    serializer = PlantillaWhatsAppSerializer(plantilla, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@extend_schema(tags=["WhatsApp"], summary="Sincroniza las plantillas desde Meta")
@api_view(["POST"])
def sincronizar_plantillas(request):
    try:
        result = sync_templates()
    except WhatsAppError as exc:
        return Response({"detail": exc.user_message}, status=502)
    return Response(result)

import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from configuracion.models import ConfiguracionGeneral
from finanzas.pdf_utils import format_phone
from padron.models import ESTADO_ADMINISTRATIVO_ACTIVO, Socio, VinculoFamiliar

from .models import CanalNotificacion, EnvioNotificacion, EstadoNotificacion, Notificacion
from .serializers import EnvioNotificacionSerializer, NotificacionSerializer
from .mail_queue import cancel_queued, queue_manual_notification, queue_summary
from .services import email_preview, mail_contacts, whatsapp_url

logger = logging.getLogger(__name__)


@extend_schema(
    tags=["Comunicaciones / Resumen"],
    summary="Resumen e indicadores de comunicaciones",
    description="Devuelve métricas reales de envíos, tasa de entrega, cobertura de contacto del padrón activo, configuración del remitente y uso del cupo de mails de las últimas 24 horas.",
)
@api_view(["GET"])
def resumen_comunicaciones(request):
    now = timezone.localtime()
    notificaciones_qs = Notificacion.objects.all()
    notificaciones_mes_qs = notificaciones_qs.filter(
        fecha_creacion__year=now.year,
        fecha_creacion__month=now.month,
    )

    envios_qs = EnvioNotificacion.objects.all()
    envios_mes_qs = envios_qs.filter(
        notificacion__fecha_creacion__year=now.year,
        notificacion__fecha_creacion__month=now.month,
    )

    total_envios = envios_qs.count()
    envios_exitosos = envios_qs.filter(estado=EstadoNotificacion.ENVIADA).count()
    envios_fallidos = envios_qs.filter(estado=EstadoNotificacion.FALLIDA).count()

    envios_mes_exitosos = envios_mes_qs.filter(estado=EstadoNotificacion.ENVIADA).count()
    envios_mes_fallidos = envios_mes_qs.filter(estado=EstadoNotificacion.FALLIDA).count()

    envios_resueltos = envios_exitosos + envios_fallidos
    tasa_entrega = round((envios_exitosos / envios_resueltos) * 100, 1) if envios_resueltos > 0 else 0.0

    socios_activos = Socio.objects.select_related("persona", "estado_administrativo").filter(
        estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_ACTIVO
    )
    padron_total = socios_activos.count()
    con_email_q = Q(persona__email__isnull=False) & ~Q(persona__email="") & Q(persona__email__contains="@")
    con_telefono_q = Q(persona__telefono__isnull=False) & ~Q(persona__telefono="")

    contactos = mail_contacts(socios_activos)
    con_email = sum(1 for contacto in contactos.values() if contacto["email"])
    con_telefono = socios_activos.filter(con_telefono_q).count()
    con_ambos = socios_activos.filter(con_email_q & con_telefono_q).count()
    sin_contacto = socios_activos.exclude(con_email_q | con_telefono_q).count()

    configuracion = ConfiguracionGeneral.load()
    default_from = getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
    smtp_host = getattr(settings, "EMAIL_HOST", "") or ""
    smtp_user = getattr(settings, "EMAIL_HOST_USER", "") or ""
    smtp_pass = getattr(settings, "EMAIL_HOST_PASSWORD", "") or ""

    return Response(
        {
            "envios_mes": notificaciones_mes_qs.count(),
            "notificaciones_totales": notificaciones_qs.count(),
            "notificaciones_enviadas": notificaciones_qs.filter(estado=EstadoNotificacion.ENVIADA).count(),
            "notificaciones_fallidas": notificaciones_qs.filter(estado=EstadoNotificacion.FALLIDA).count(),
            "mensajes_entregados": envios_exitosos,
            "mensajes_entregados_mes": envios_mes_exitosos,
            "mensajes_fallidos": envios_fallidos,
            "mensajes_fallidos_mes": envios_mes_fallidos,
            "mensajes_totales": total_envios,
            "tasa_entrega": tasa_entrega,
            "por_canal": {
                "mail_enviados": envios_qs.filter(
                    canal=CanalNotificacion.MAIL, estado=EstadoNotificacion.ENVIADA
                ).count(),
                "mail_fallidos": envios_qs.filter(
                    canal=CanalNotificacion.MAIL, estado=EstadoNotificacion.FALLIDA
                ).count(),
                "whatsapp_enviados": envios_qs.filter(
                    canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.ENVIADA
                ).count(),
                "whatsapp_fallidos": envios_qs.filter(
                    canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.FALLIDA
                ).count(),
            },
            "cobertura": {
                "padron_total": padron_total,
                "con_email": con_email,
                "con_telefono": con_telefono,
                "con_ambos": con_ambos,
                "sin_email": max(0, padron_total - con_email),
                "sin_telefono": max(0, padron_total - con_telefono),
                "sin_contacto": sin_contacto,
            },
            "sin_contacto": sin_contacto,
            "remitente": {
                "club_nombre": configuracion.club_nombre,
                "nombre_remitente": configuracion.email_nombre_remitente or configuracion.club_nombre,
                "email_remitente": default_from,
                "club_email": configuracion.club_email or "",
                "club_whatsapp_url": whatsapp_url(configuracion.club_telefono),
                "club_whatsapp_display": format_phone(configuracion.club_telefono) if configuracion.club_telefono else "",
                "firma": configuracion.email_firma,
                "smtp_host": smtp_host,
                "smtp_configurado": bool(smtp_host and smtp_user and smtp_pass),
            },
            "cuota_diaria": queue_summary(),
        }
    )


@extend_schema(
    tags=["Comunicaciones / Resumen"],
    summary="Cupo de mails y estado de la cola",
    description="Devuelve el uso del cupo de mails de las últimas 24 horas, los mails pendientes en cola por prioridad y si el despacho está pausado.",
)
@api_view(["GET"])
def cupo_mails(request):
    return Response(queue_summary())


@extend_schema(
    tags=["Comunicaciones / Resumen"],
    summary="Contactos de mail del padrón activo",
    description="Devuelve, por socio, la dirección a la que se le envían los mails. A los menores se les escribe al responsable legal o a un familiar con email, igual que en el envío real. Sin el parámetro socios (ids separados por coma) devuelve el padrón activo.",
)
@api_view(["GET"])
def contactos_mail(request):
    ids = [value for value in request.query_params.get("socios", "").split(",") if value.strip().isdigit()]
    socios = (
        Socio.objects.filter(pk__in=ids)
        if ids
        else Socio.objects.filter(estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_ACTIVO)
    )
    return Response([{"socio_id": socio_id, **contacto} for socio_id, contacto in mail_contacts(socios).items()])


@extend_schema(
    tags=["Comunicaciones / Envíos"],
    summary="Vista previa de un mail",
    description="Devuelve el HTML exacto que recibe el socio, con el remitente, el asunto y la dirección de respuesta. Las variables {nombre}, {socio} y {club} se completan con el socio indicado en socio, o con datos de ejemplo si no se indica.",
)
@api_view(["POST"])
def vista_previa_mail(request):
    asunto = str(request.data.get("asunto", "")).strip()
    contenido = str(request.data.get("contenido", "")).strip()
    socio_id = str(request.data.get("socio") or "")
    socio = (
        Socio.objects.select_related("persona", "jugador").filter(pk=socio_id).first() if socio_id.isdigit() else None
    )
    return Response(email_preview(asunto, contenido, socio))


@extend_schema(
    tags=["Comunicaciones / Opciones"],
    summary="Listar opciones de comunicación",
    description="Devuelve las opciones disponibles de canales (WhatsApp, Email) y estados (Programada, Enviada, Fallida).",
    responses={
        200: {
            "type": "object",
            "properties": {
                "canales": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "string"},
                            "label": {"type": "string"},
                        },
                    },
                },
                "estados": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "string"},
                            "label": {"type": "string"},
                        },
                    },
                },
            },
        }
    },
)
@api_view(["GET"])
def opciones_comunicacion(request):
    return Response(
        {
            "canales": [
                {"value": value, "label": label}
                for value, label in CanalNotificacion.choices
            ],
            "estados": [
                {"value": value, "label": label}
                for value, label in EstadoNotificacion.choices
            ],
        }
    )


@extend_schema(
    methods=["GET"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_list",
    summary="Listar notificaciones",
    description="Devuelve el listado de todas las notificaciones institucionales ordenadas por fecha de creación descendente.",
    responses=NotificacionSerializer(many=True),
)
@extend_schema(
    methods=["POST"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_create",
    summary="Crear y persistir notificación",
    description="Crea y persiste una nueva notificación institucional en la base de datos.",
    request=NotificacionSerializer,
    responses={201: NotificacionSerializer},
)
@api_view(["GET", "POST"])
def notificacion_list_create(request):
    if request.method == "GET":
        envios = EnvioNotificacion.objects.select_related("socio__persona", "socio__jugador").prefetch_related(
            Prefetch("socio__jugador__vinculos_familiares", queryset=VinculoFamiliar.objects.select_related("persona"))
        ).order_by("pk")
        notificaciones = (
            Notificacion.objects.select_related("usuario")
            .prefetch_related(Prefetch("envios", queryset=envios))
            .order_by("-fecha_creacion")
        )
        canal = request.query_params.get("canal")
        if canal in CanalNotificacion.values:
            notificaciones = notificaciones.filter(envios__canal=canal).distinct()
        serializer = NotificacionSerializer(notificaciones, many=True)
        return Response(serializer.data)

    serializer = NotificacionSerializer(data=request.data)
    if serializer.is_valid():
        envios_data = request.data.get("envios", [])
        if not isinstance(envios_data, list):
            return Response(
                {"envios": ["Se esperaba una lista de envíos."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
                notificacion = serializer.save(usuario=user)
                for index, item in enumerate(envios_data):
                    if not isinstance(item, dict):
                        raise ValidationError(
                            {"envios": {index: ["Cada envío debe ser un objeto."]}}
                        )
                    envio_serializer = EnvioNotificacionSerializer(
                        data={**item, "notificacion": notificacion.pk}
                    )
                    if not envio_serializer.is_valid():
                        raise ValidationError({"envios": {index: envio_serializer.errors}})
                    envio_serializer.save()
                queue_manual_notification(notificacion)
        except ValidationError as exc:
            return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)

        notificacion = (
            Notificacion.objects.select_related("usuario")
            .prefetch_related("envios__socio__persona")
            .get(pk=notificacion.pk)
        )
        return Response(NotificacionSerializer(notificacion).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    methods=["GET"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_retrieve",
    summary="Obtener notificación por ID",
    description="Devuelve el detalle de una notificación junto con sus envíos asociados.",
    responses=NotificacionSerializer,
)
@extend_schema(
    methods=["PUT"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_update",
    summary="Actualizar notificación completa",
    description="Actualiza todos los campos de una notificación existente.",
    request=NotificacionSerializer,
    responses=NotificacionSerializer,
)
@extend_schema(
    methods=["PATCH"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_partial_update",
    summary="Actualizar notificación parcialmente",
    description="Actualiza uno o varios campos de una notificación existente.",
    request=NotificacionSerializer,
    responses=NotificacionSerializer,
)
@extend_schema(
    methods=["DELETE"],
    tags=["Comunicaciones / Notificaciones"],
    operation_id="comunicaciones_notificacion_destroy",
    summary="Eliminar notificación",
    description="Elimina la notificación especificada.",
    responses={204: None},
)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def notificacion_detail(request, pk):
    notificacion = get_object_or_404(
        Notificacion.objects.select_related("usuario").prefetch_related("envios__socio__persona"), pk=pk
    )

    if request.method == "GET":
        serializer = NotificacionSerializer(notificacion)
        return Response(serializer.data)

    if request.method in ["PUT", "PATCH"]:
        serializer = NotificacionSerializer(notificacion, data=request.data, partial=request.method == "PATCH")
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    notificacion.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    tags=["Comunicaciones / Envíos"],
    summary="Cancelar emails en cola",
    description="Cancela los emails del comunicado que todavía no salieron. Sin cuerpo cancela todos; con envios (lista de ids) solo esos destinatarios. Los enviados, fallidos o ya cancelados no cambian.",
)
@api_view(["POST"])
def cancelar_cola_notificacion(request, pk):
    get_object_or_404(Notificacion, pk=pk)
    envio_ids = request.data.get("envios") if hasattr(request.data, "get") else None
    if envio_ids is not None and (
        not isinstance(envio_ids, list) or not envio_ids or not all(type(value) is int for value in envio_ids)
    ):
        raise ValidationError({"envios": "Indicá una lista de ids de envío."})
    cancelados = cancel_queued(pk, request.user, envio_ids)
    if not cancelados:
        return Response(
            {"detail": "No quedan emails en cola para cancelar: ya salieron o se cancelaron."},
            status=status.HTTP_409_CONFLICT,
        )
    notificacion = Notificacion.objects.select_related("usuario").prefetch_related("envios__socio__persona").get(pk=pk)
    return Response({"cancelados": cancelados, "notificacion": NotificacionSerializer(notificacion).data})


@extend_schema(
    methods=["GET"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_list",
    summary="Listar envíos de notificaciones",
    description="Devuelve el historial de envíos individuales de notificaciones ordenados por fecha de envío descendente.",
    responses=EnvioNotificacionSerializer(many=True),
)
@extend_schema(
    methods=["POST"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_create",
    summary="Registrar envío de notificación",
    description="Registra un envío individual asociado a una notificación en la base de datos.",
    request=EnvioNotificacionSerializer,
    responses={201: EnvioNotificacionSerializer},
    examples=[
        OpenApiExample(
            "Envio de notificación",
            value={
                "notificacion": 1,
                "socio": 1,
                "canal": "WHATSAPP",
                "estado": "ENVIADA",
                "detalle_fallo": "",
            },
            request_only=True,
        )
    ],
)

@extend_schema(
    methods=["GET"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_retrieve",
    summary="Obtener detalle de envío",
    description="Devuelve la información de un envío de notificación por su ID.",
    responses=EnvioNotificacionSerializer,
)
@extend_schema(
    methods=["PUT"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_update",
    summary="Actualizar envío completo",
    description="Actualiza todos los campos de un envío existente.",
    request=EnvioNotificacionSerializer,
    responses=EnvioNotificacionSerializer,
    examples=[
        OpenApiExample(
            "Actualizar envio",
            value={
                "notificacion": 1,
                "socio": 1,
                "canal": "MAIL",
                "estado": "ENVIADA",
                "detalle_fallo": "",
            },
            request_only=True,
        )
    ],
)
@extend_schema(
    methods=["PATCH"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_partial_update",
    summary="Actualizar envío parcialmente",
    description="Actualiza uno o varios campos de un envío existente.",
    request=EnvioNotificacionSerializer,
    responses=EnvioNotificacionSerializer,
)
@extend_schema(
    methods=["DELETE"],
    tags=["Comunicaciones / Envíos"],
    operation_id="comunicaciones_envio_notificacion_destroy",
    summary="Eliminar envío",
    description="Elimina el registro de un envío de notificación.",
    responses={204: None},
)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def envio_notificacion_detail(request, pk):
    envio = get_object_or_404(
        EnvioNotificacion.objects.select_related(
            "notificacion", "socio__persona"
        ),
        pk=pk,
    )

    if request.method == "GET":
        serializer = EnvioNotificacionSerializer(envio)
        return Response(serializer.data)

    if request.method in ["PUT", "PATCH"]:
        serializer = EnvioNotificacionSerializer(envio, data=request.data, partial=request.method == "PATCH")
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    envio.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


NOTICE_CATEGORIES = {"COMUNICADO": "MARKETING"}


def _notice_ids(value):
    from whatsapp.notices import NoticeError

    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise NoticeError("Se esperaba una lista de identificadores.")
    try:
        return [int(item) for item in value]
    except (TypeError, ValueError):
        raise NoticeError("Los identificadores deben ser números.")


def _notice_request(data):
    return {
        "channel": str(data.get("canal") or ""),
        "usage": str(data.get("uso") or ""),
        "socio_ids": _notice_ids(data.get("socios")),
        "cuota_ids": _notice_ids(data.get("cuotas")),
        "text": str(data.get("texto") or ""),
        "subject": str(data.get("asunto") or ""),
    }


def _public_recipient(recipient):
    return {key: value for key, value in recipient.items() if key not in ("envio", "parametros")}


@extend_schema(tags=["Comunicaciones / Avisos"], summary="Tipos de aviso y si se pueden enviar por cada medio")
@api_view(["GET"])
def notice_types(request):
    from .models import TipoAviso
    from .notices import notice_availability, notice_models

    return Response([
        {
            "uso": usage,
            "nombre": label,
            "categoria": NOTICE_CATEGORIES.get(usage, "UTILITY"),
            "canales": notice_availability(usage),
            "modelos": notice_models(usage),
        }
        for usage, label in TipoAviso.choices
    ])


@extend_schema(tags=["Comunicaciones / Avisos"], summary="Vista previa de un aviso: ejemplo, destinatarios y excluidos")
@api_view(["POST"])
def notice_preview(request):
    from whatsapp.notices import NoticeError

    from .models import TipoAviso
    from .notices import notice_availability, prepare_notice

    try:
        data = _notice_request(request.data)
        recipients, excluded = prepare_notice(
            data["channel"], data["usage"], data["socio_ids"], data["cuota_ids"], data["text"], data["subject"]
        )
    except NoticeError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    public = [_public_recipient(recipient) for recipient in recipients]
    return Response({
        "canal": data["channel"],
        "uso": data["usage"],
        "uso_display": TipoAviso(data["usage"]).label,
        "no_disponible": notice_availability(data["usage"]).get(data["channel"], ""),
        "ejemplo": public[0] if public else None,
        "destinatarios": public,
        "excluidos": excluded,
    })


@extend_schema(tags=["Comunicaciones / Avisos"], summary="Envía un aviso por email o WhatsApp")
@api_view(["POST"])
def notice_send(request):
    from whatsapp.notices import NoticeError

    from .notices import send_notice

    user = request.user if request.user.is_authenticated else None
    try:
        data = _notice_request(request.data)
        notificacion, recipients, excluded = send_notice(
            data["channel"], data["usage"], data["socio_ids"], data["cuota_ids"], user, data["text"], data["subject"]
        )
    except NoticeError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        {"id": notificacion.pk, "enviados": len(recipients), "excluidos": len(excluded)},
        status=status.HTTP_201_CREATED,
    )


@extend_schema(
    tags=["Comunicaciones / Avisos"],
    summary="Destinatarios posibles de un aviso, con filtros",
    description=(
        "uso: tipo de aviso. Filtros: entidad (socios, jugadores, todos), categoria (ids, none o gender:M/F, "
        "incluye la categoría secundaria), liga (ids), edad_min, edad_max, financiero (al_dia, por_vencer, vencido), "
        "documental (al_dia, por_vencer, inhabilitada) y periodo (solo para el recordatorio de cuota). No incluye docentes."
    ),
)
@api_view(["GET"])
def notice_recipient_list(request):
    from padron.reports import ReportFilterError

    from .recipients import notice_recipients, parse_recipient_filters

    try:
        filters = parse_recipient_filters(request.query_params)
    except ReportFilterError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    rows = notice_recipients(filters)
    data = {"uso": filters["usage"]}
    if filters["usage"] == "RECORDATORIO_CUOTA":
        periods = sorted({row["periodo"] for row in rows})
        period = filters["period"] or (periods[0] if periods else "")
        rows = [row for row in rows if row["periodo"] == period]
        data.update(periodos=periods, periodo=period)
    return Response({**data, "total": len(rows), "filas": rows})


@extend_schema(tags=["Comunicaciones / Plantillas de email"], summary="Plantillas de email de los avisos")
@api_view(["GET"])
def email_template_list(request):
    from .notices import email_templates, serialize_email_template

    return Response([serialize_email_template(template) for template in email_templates()])


@extend_schema(tags=["Comunicaciones / Plantillas de email"], summary="Edita el asunto y el texto de una plantilla de email")
@api_view(["PATCH"])
def email_template_detail(request, uso):
    from .models import TipoAviso
    from .notices import EmailTemplateError, serialize_email_template, update_email_template

    if uso not in TipoAviso.values:
        return Response({"detail": "La plantilla no existe."}, status=status.HTTP_404_NOT_FOUND)
    user = request.user if request.user.is_authenticated else None
    try:
        template = update_email_template(uso, request.data.get("asunto"), request.data.get("cuerpo"), user)
    except EmailTemplateError as exc:
        return Response(exc.errors, status=status.HTTP_400_BAD_REQUEST)
    return Response(serialize_email_template(template))

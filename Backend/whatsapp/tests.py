import hashlib
import hmac
import json
from unittest.mock import MagicMock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from comunicaciones.models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoNotificacion,
    Notificacion,
)
from padron.models import Persona

from .client import WhatsAppClient, WhatsAppError
from .models import (
    CategoriaPlantilla,
    DireccionMensaje,
    EstadoMensaje,
    EstadoPlantilla,
    MensajeWhatsApp,
    PlantillaWhatsApp,
    TipoMensaje,
    UsoPlantilla,
)
from .phones import find_persona_by_phone, phone_key
from .services import send_template_message, send_text_message, sync_templates

SECRET = "app-secret"
VERIFY = "verify-token"


def signed(body, secret=SECRET):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def fake_response(status=200, payload=None, content=b"", headers=None):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = payload if payload is not None else {}
    response.content = content
    response.headers = headers or {}
    return response


def client_with(*responses):
    session = MagicMock()
    session.request.side_effect = list(responses)
    client = WhatsAppClient(
        token="token",
        phone_number_id="PN",
        waba_id="WABA",
        api_version="v23.0",
        base_url="https://graph.test",
        session=session,
        backoff=0,
    )
    return client, session


def messages_payload(messages, contacts=None):
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": contacts or [],
                            "messages": messages,
                        },
                    }
                ],
            }
        ],
    }


def statuses_payload(statuses):
    return {
        "entry": [{"changes": [{"field": "messages", "value": {"statuses": statuses}}]}],
    }


@override_settings(WHATSAPP_APP_SECRET=SECRET, WHATSAPP_VERIFY_TOKEN=VERIFY)
class WebhookViewTest(TestCase):
    def setUp(self):
        self.url = reverse("whatsapp-webhook")

    def post(self, payload, signature=None):
        body = json.dumps(payload).encode()
        return self.client.post(
            self.url,
            data=body,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=signature if signature is not None else signed(body),
        )

    def test_verificacion_con_token_correcto_devuelve_challenge(self):
        response = self.client.get(
            self.url, {"hub.mode": "subscribe", "hub.verify_token": VERIFY, "hub.challenge": "1234"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"1234")

    def test_verificacion_con_token_incorrecto_es_rechazada(self):
        response = self.client.get(
            self.url, {"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "1234"}
        )
        self.assertEqual(response.status_code, 403)

    def test_firma_invalida_es_rechazada(self):
        response = self.post(messages_payload([]), signature="sha256=000")
        self.assertEqual(response.status_code, 403)

    def test_sin_firma_es_rechazada(self):
        response = self.post(messages_payload([]), signature="")
        self.assertEqual(response.status_code, 403)

    @override_settings(WHATSAPP_APP_SECRET="")
    def test_sin_secreto_configurado_rechaza_todo(self):
        body = json.dumps(messages_payload([])).encode()
        response = self.client.post(
            self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body, "")
        )
        self.assertEqual(response.status_code, 403)

    def test_mensaje_entrante_se_registra_y_vincula_persona(self):
        persona = Persona.objects.create(nombre="Ana", apellido="Paz", dni="30111222", telefono="(221) 15-555-1234")
        payload = messages_payload(
            [{"from": "5492215551234", "id": "wamid.A", "timestamp": "1765500000", "type": "text", "text": {"body": "hola"}}],
            contacts=[{"wa_id": "5492215551234", "profile": {"name": "Ana P"}}],
        )
        response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        mensaje = MensajeWhatsApp.objects.get(wamid="wamid.A")
        self.assertEqual(mensaje.direccion, DireccionMensaje.ENTRANTE)
        self.assertEqual(mensaje.estado, EstadoMensaje.RECIBIDO)
        self.assertEqual(mensaje.tipo, TipoMensaje.TEXT)
        self.assertEqual(mensaje.telefono, "5492215551234")
        self.assertEqual(mensaje.persona, persona)
        self.assertEqual(mensaje.contenido["profile_name"], "Ana P")

    def test_mensaje_repetido_no_se_duplica(self):
        payload = messages_payload([{"from": "5492215551234", "id": "wamid.A", "timestamp": "1765500000", "type": "image"}])
        self.post(payload)
        self.post(payload)
        self.assertEqual(MensajeWhatsApp.objects.filter(wamid="wamid.A").count(), 1)

    def test_mensaje_sin_telefono_guarda_bsuid(self):
        payload = messages_payload(
            [{"from_user_id": "AR.123456", "id": "wamid.B", "timestamp": "1765500000", "type": "document"}],
            contacts=[{"user_id": "AR.123456", "profile": {"name": "Usuario"}}],
        )
        response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        mensaje = MensajeWhatsApp.objects.get(wamid="wamid.B")
        self.assertEqual(mensaje.telefono, "")
        self.assertEqual(mensaje.bsuid, "AR.123456")
        self.assertIsNone(mensaje.persona)
        self.assertEqual(mensaje.tipo, TipoMensaje.DOCUMENT)

    def test_json_invalido_devuelve_400(self):
        body = b"no-json"
        response = self.client.post(
            self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body)
        )
        self.assertEqual(response.status_code, 400)


@override_settings(WHATSAPP_APP_SECRET=SECRET)
class WebhookStatusTest(TestCase):
    def setUp(self):
        self.url = reverse("whatsapp-webhook")
        notificacion = Notificacion.objects.create(titulo="Recibo", contenido="x")
        self.envio = EnvioNotificacion.objects.create(
            notificacion=notificacion, canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.PROGRAMADA
        )
        self.mensaje = MensajeWhatsApp.objects.create(
            wamid="wamid.S",
            direccion=DireccionMensaje.SALIENTE,
            telefono="5492215551234",
            tipo=TipoMensaje.TEMPLATE,
            estado=EstadoMensaje.ACEPTADO,
            envio_notificacion=self.envio,
        )

    def post(self, statuses):
        body = json.dumps(statuses_payload(statuses)).encode()
        return self.client.post(self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body))

    def test_entregado_actualiza_mensaje_tarifa_y_envio(self):
        self.post(
            [
                {
                    "id": "wamid.S",
                    "status": "delivered",
                    "timestamp": "1765500000",
                    "recipient_id": "5492215551234",
                    "pricing": {"billable": True, "pricing_model": "PMP", "category": "utility", "type": "regular"},
                }
            ]
        )
        self.mensaje.refresh_from_db()
        self.envio.refresh_from_db()
        self.assertEqual(self.mensaje.estado, EstadoMensaje.ENTREGADO)
        self.assertEqual(self.mensaje.categoria_tarifa, "utility")
        self.assertEqual(self.mensaje.tipo_tarifa, "regular")
        self.assertEqual(self.envio.estado, EstadoNotificacion.ENVIADA)
        self.assertIsNotNone(self.envio.fecha_envio)

    def test_estado_atrasado_no_retrocede(self):
        self.post([{"id": "wamid.S", "status": "read", "timestamp": "1765500100"}])
        self.post([{"id": "wamid.S", "status": "sent", "timestamp": "1765500000"}])
        self.mensaje.refresh_from_db()
        self.assertEqual(self.mensaje.estado, EstadoMensaje.LEIDO)

    def test_fallido_registra_error_y_marca_envio(self):
        self.post(
            [
                {
                    "id": "wamid.S",
                    "status": "failed",
                    "timestamp": "1765500000",
                    "errors": [{"code": 131047, "title": "Re-engagement message", "error_data": {"details": "x"}}],
                }
            ]
        )
        self.mensaje.refresh_from_db()
        self.envio.refresh_from_db()
        self.assertEqual(self.mensaje.estado, EstadoMensaje.FALLIDO)
        self.assertEqual(self.mensaje.error_codigo, "131047")
        self.assertIn("24 horas", self.mensaje.error_detalle)
        self.assertEqual(self.envio.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("24 horas", self.envio.detalle_fallo)

    def test_estado_de_mensaje_desconocido_se_ignora(self):
        response = self.post([{"id": "wamid.otro", "status": "sent", "timestamp": "1765500000"}])
        self.assertEqual(response.status_code, 200)

    def test_estado_completa_bsuid(self):
        self.post([{"id": "wamid.S", "status": "sent", "timestamp": "1765500000", "recipient_user_id": "AR.9"}])
        self.mensaje.refresh_from_db()
        self.assertEqual(self.mensaje.bsuid, "AR.9")


@override_settings(WHATSAPP_APP_SECRET=SECRET)
class WebhookTemplateTest(TestCase):
    def setUp(self):
        self.url = reverse("whatsapp-webhook")
        self.plantilla = PlantillaWhatsApp.objects.create(
            meta_id="111",
            nombre="recibo_pago",
            idioma="es_AR",
            categoria=CategoriaPlantilla.UTILITY,
            estado=EstadoPlantilla.PENDING,
        )

    def post(self, field, value):
        body = json.dumps({"entry": [{"changes": [{"field": field, "value": value}]}]}).encode()
        return self.client.post(self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body))

    def test_aprobacion_de_plantilla(self):
        self.post(
            "message_template_status_update",
            {"event": "APPROVED", "message_template_id": 111, "message_template_name": "recibo_pago",
             "message_template_language": "es_AR", "reason": "NONE"},
        )
        self.plantilla.refresh_from_db()
        self.assertEqual(self.plantilla.estado, EstadoPlantilla.APPROVED)
        self.assertEqual(self.plantilla.motivo_rechazo, "")

    def test_rechazo_guarda_motivo(self):
        self.post(
            "message_template_status_update",
            {"event": "REJECTED", "message_template_id": 111, "reason": "INVALID_FORMAT"},
        )
        self.plantilla.refresh_from_db()
        self.assertEqual(self.plantilla.estado, EstadoPlantilla.REJECTED)
        self.assertEqual(self.plantilla.motivo_rechazo, "INVALID_FORMAT")

    def test_recategorizacion_a_marketing_genera_alerta(self):
        self.post(
            "template_category_update",
            {"message_template_id": 111, "message_template_name": "recibo_pago", "message_template_language": "es_AR",
             "previous_category": "UTILITY", "new_category": "MARKETING"},
        )
        self.plantilla.refresh_from_db()
        self.assertEqual(self.plantilla.categoria, CategoriaPlantilla.MARKETING)
        self.assertEqual(self.plantilla.categoria_anterior, CategoriaPlantilla.UTILITY)
        self.assertIsNotNone(self.plantilla.recategorizada_en)

        api = APIClient()
        api.force_authenticate(get_user_model().objects.create_user(username="secretaria"))
        response = api.get(reverse("whatsapp-estado"))
        self.assertEqual(len(response.data["alertas"]), 1)


class ClientTest(TestCase):
    def test_envio_de_plantilla_con_documento_y_variables(self):
        client, session = client_with(fake_response(payload={"messages": [{"id": "wamid.X"}]}))
        wamid = client.send_template(
            "5492215551234", "recibo_pago", "es_AR", ["Ana", "1000"], {"media_id": "M1", "filename": "recibo.pdf"}
        )
        self.assertEqual(wamid, "wamid.X")
        method, url = session.request.call_args.args
        body = session.request.call_args.kwargs["json"]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://graph.test/v23.0/PN/messages")
        self.assertEqual(body["template"]["name"], "recibo_pago")
        self.assertEqual(body["template"]["components"][0]["parameters"][0]["document"]["id"], "M1")
        self.assertEqual(body["template"]["components"][1]["parameters"][1]["text"], "1000")
        self.assertEqual(session.request.call_args.kwargs["headers"]["Authorization"], "Bearer token")

    def test_reintenta_ante_429_y_5xx(self):
        client, session = client_with(
            fake_response(status=429),
            fake_response(status=503),
            fake_response(payload={"messages": [{"id": "wamid.R"}]}),
        )
        self.assertEqual(client.send_text("549221", "hola"), "wamid.R")
        self.assertEqual(session.request.call_count, 3)

    def test_no_reintenta_errores_de_negocio(self):
        client, session = client_with(
            fake_response(status=400, payload={"error": {"code": 131030, "message": "Recipient not in allowed list"}})
        )
        with self.assertRaises(WhatsAppError) as ctx:
            client.send_text("549221", "hola")
        self.assertEqual(session.request.call_count, 1)
        self.assertEqual(ctx.exception.code, 131030)
        self.assertIn("número de prueba", ctx.exception.user_message)

    def test_descarga_de_archivo_en_dos_pasos(self):
        client, session = client_with(
            fake_response(payload={"url": "https://lookaside.test/m1", "mime_type": "image/jpeg"}),
            fake_response(content=b"jpeg-bytes"),
        )
        content, mime = client.download_media("M1")
        self.assertEqual(content, b"jpeg-bytes")
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual(session.request.call_args_list[1].args[1], "https://lookaside.test/m1")

    def test_listado_de_plantillas_sigue_paginas(self):
        client, session = client_with(
            fake_response(payload={"data": [{"name": "a"}], "paging": {"next": "https://graph.test/next"}}),
            fake_response(payload={"data": [{"name": "b"}], "paging": {}}),
        )
        self.assertEqual([item["name"] for item in client.list_templates()], ["a", "b"])

    def test_estado_del_numero_reintenta_sin_campos_nuevos(self):
        client, session = client_with(
            fake_response(status=400, payload={"error": {"code": 100, "message": "Tried accessing nonexisting field"}}),
            fake_response(payload={"display_phone_number": "+54 221", "quality_rating": "GREEN"}),
        )
        self.assertEqual(client.get_phone_number_status()["quality_rating"], "GREEN")


class SyncTemplatesTest(TestCase):
    def test_sincroniza_crea_actualiza_y_deshabilita(self):
        vieja = PlantillaWhatsApp.objects.create(
            nombre="vieja", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.APPROVED
        )
        existente = PlantillaWhatsApp.objects.create(
            nombre="aviso_deuda", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.PENDING
        )
        client = MagicMock()
        client.list_templates.return_value = [
            {"id": "1", "name": "recibo_pago", "language": "es_AR", "status": "APPROVED", "category": "UTILITY",
             "components": [{"type": "BODY", "text": "Hola {{1}}"}]},
            {"id": "2", "name": "aviso_deuda", "language": "es_AR", "status": "APPROVED", "category": "MARKETING"},
        ]
        result = sync_templates(client)
        self.assertEqual(result, {"sincronizadas": 2, "deshabilitadas": 1})
        recibo = PlantillaWhatsApp.objects.get(nombre="recibo_pago")
        self.assertEqual(recibo.uso, UsoPlantilla.RECIBO_PAGO)
        self.assertEqual(recibo.estado, EstadoPlantilla.APPROVED)
        self.assertEqual(recibo.meta_id, "1")
        existente.refresh_from_db()
        self.assertEqual(existente.categoria, CategoriaPlantilla.MARKETING)
        self.assertEqual(existente.categoria_anterior, CategoriaPlantilla.UTILITY)
        vieja.refresh_from_db()
        self.assertEqual(vieja.estado, EstadoPlantilla.DISABLED)


class SendServiceTest(TestCase):
    def test_envio_de_texto_queda_registrado(self):
        client = MagicMock()
        client.send_text.return_value = "wamid.T"
        mensaje = send_text_message("+54 9 221 555-1234", "hola", client=client)
        self.assertEqual(mensaje.wamid, "wamid.T")
        self.assertEqual(mensaje.estado, EstadoMensaje.ACEPTADO)
        self.assertEqual(mensaje.telefono, "5492215551234")
        client.send_text.assert_called_once_with("5492215551234", "hola")

    def test_envio_fallido_queda_registrado_con_motivo(self):
        plantilla = PlantillaWhatsApp.objects.create(
            nombre="aviso_deuda", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.APPROVED
        )
        client = MagicMock()
        client.send_template.side_effect = WhatsAppError("x", code=131026)
        with self.assertRaises(WhatsAppError):
            send_template_message("5492215551234", plantilla, ["Ana"], client=client)
        mensaje = MensajeWhatsApp.objects.get()
        self.assertEqual(mensaje.estado, EstadoMensaje.FALLIDO)
        self.assertEqual(mensaje.error_codigo, "131026")
        self.assertEqual(mensaje.plantilla, plantilla)


class PhonesTest(TestCase):
    def test_clave_ignora_el_9_y_el_15(self):
        self.assertEqual(phone_key("5492215551234"), phone_key("542215551234"))
        self.assertEqual(phone_key("(221) 15-555-1234"), "2215551234")

    def test_busca_persona_por_ultimos_10_digitos(self):
        persona = Persona.objects.create(nombre="Ana", apellido="Paz", dni="30111222", telefono="221 555 1234")
        self.assertEqual(find_persona_by_phone("542215551234"), persona)
        self.assertIsNone(find_persona_by_phone("5491100000000"))


class EstadoViewTest(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_requiere_autenticacion(self):
        self.assertEqual(self.api.get(reverse("whatsapp-estado")).status_code, 401)

    @override_settings(WHATSAPP_ACCESS_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="", WHATSAPP_WABA_ID="")
    def test_sin_configurar_informa_estado(self):
        self.api.force_authenticate(get_user_model().objects.create_user(username="secretaria"))
        response = self.api.get(reverse("whatsapp-estado"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["configurado"])
        self.assertEqual(response.data["servicio_mes"], 0)


class HealthProblemsTest(TestCase):
    def test_extrae_los_bloqueos_de_cada_entidad(self):
        from .services import health_problems

        health = {
            "can_send_message": "BLOCKED",
            "entities": [
                {"entity_type": "WABA", "errors": [{"error_code": 141006, "error_description": "payment", "possible_solution": "add"}]},
                {"entity_type": "PHONE_NUMBER", "can_send_message": "AVAILABLE"},
            ],
        }
        self.assertEqual(
            health_problems(health),
            [{"entidad": "WABA", "codigo": 141006, "descripcion": "payment", "solucion": "add"}],
        )
        self.assertEqual(health_problems(None), [])

import hashlib
import hmac
import json
from datetime import date
from unittest.mock import MagicMock

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from comunicaciones.models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoNotificacion,
    Notificacion,
)
from padron.models import Persona, Socio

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
from .messages import document_detail
from .phones import find_persona_by_phone, outbound_wa_id, phone_key
from .services import send_template_message, send_text_message, sync_templates, visible_templates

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

    def test_verification_with_valid_token_returns_challenge(self):
        response = self.client.get(
            self.url, {"hub.mode": "subscribe", "hub.verify_token": VERIFY, "hub.challenge": "1234"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"1234")

    def test_verification_with_wrong_token_is_rejected(self):
        response = self.client.get(
            self.url, {"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "1234"}
        )
        self.assertEqual(response.status_code, 403)

    def test_invalid_signature_is_rejected(self):
        response = self.post(messages_payload([]), signature="sha256=000")
        self.assertEqual(response.status_code, 403)

    def test_missing_signature_is_rejected(self):
        response = self.post(messages_payload([]), signature="")
        self.assertEqual(response.status_code, 403)

    @override_settings(WHATSAPP_APP_SECRET="")
    def test_missing_app_secret_rejects_everything(self):
        body = json.dumps(messages_payload([])).encode()
        response = self.client.post(
            self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body, "")
        )
        self.assertEqual(response.status_code, 403)

    def test_inbound_message_is_stored_and_linked_to_person(self):
        person = Persona.objects.create(nombre="Ana", apellido="Paz", dni="30111222", telefono="(221) 15-555-1234")
        payload = messages_payload(
            [{"from": "5492215551234", "id": "wamid.A", "timestamp": "1765500000", "type": "text", "text": {"body": "hola"}}],
            contacts=[{"wa_id": "5492215551234", "profile": {"name": "Ana P"}}],
        )
        response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        record = MensajeWhatsApp.objects.get(wamid="wamid.A")
        self.assertEqual(record.direccion, DireccionMensaje.ENTRANTE)
        self.assertEqual(record.estado, EstadoMensaje.RECIBIDO)
        self.assertEqual(record.tipo, TipoMensaje.TEXT)
        self.assertEqual(record.telefono, "5492215551234")
        self.assertEqual(record.persona, person)
        self.assertEqual(record.contenido["profile_name"], "Ana P")

    def test_repeated_message_is_not_duplicated(self):
        payload = messages_payload([{"from": "5492215551234", "id": "wamid.A", "timestamp": "1765500000", "type": "image"}])
        self.post(payload)
        self.post(payload)
        self.assertEqual(MensajeWhatsApp.objects.filter(wamid="wamid.A").count(), 1)

    def test_message_without_phone_stores_bsuid(self):
        payload = messages_payload(
            [{"from_user_id": "AR.123456", "id": "wamid.B", "timestamp": "1765500000", "type": "document"}],
            contacts=[{"user_id": "AR.123456", "profile": {"name": "Usuario"}}],
        )
        response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        record = MensajeWhatsApp.objects.get(wamid="wamid.B")
        self.assertEqual(record.telefono, "")
        self.assertEqual(record.bsuid, "AR.123456")
        self.assertIsNone(record.persona)
        self.assertEqual(record.tipo, TipoMensaje.DOCUMENT)

    def test_invalid_json_returns_400(self):
        body = b"no-json"
        response = self.client.post(
            self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body)
        )
        self.assertEqual(response.status_code, 400)


@override_settings(WHATSAPP_APP_SECRET=SECRET)
class WebhookStatusTest(TestCase):
    def setUp(self):
        self.url = reverse("whatsapp-webhook")
        notification = Notificacion.objects.create(titulo="Recibo", contenido="x")
        self.delivery = EnvioNotificacion.objects.create(
            notificacion=notification, canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.PROGRAMADA
        )
        self.record = MensajeWhatsApp.objects.create(
            wamid="wamid.S",
            direccion=DireccionMensaje.SALIENTE,
            telefono="5492215551234",
            tipo=TipoMensaje.TEMPLATE,
            estado=EstadoMensaje.ACEPTADO,
            envio_notificacion=self.delivery,
        )

    def post(self, statuses):
        body = json.dumps(statuses_payload(statuses)).encode()
        return self.client.post(self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body))

    def test_delivered_updates_message_pricing_and_delivery(self):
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
        self.record.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.record.estado, EstadoMensaje.ENTREGADO)
        self.assertEqual(self.record.categoria_tarifa, "utility")
        self.assertEqual(self.record.tipo_tarifa, "regular")
        self.assertEqual(self.delivery.estado, EstadoNotificacion.ENVIADA)
        self.assertIsNotNone(self.delivery.fecha_envio)

    def test_late_status_does_not_go_back(self):
        self.post([{"id": "wamid.S", "status": "read", "timestamp": "1765500100"}])
        self.post([{"id": "wamid.S", "status": "sent", "timestamp": "1765500000"}])
        self.record.refresh_from_db()
        self.assertEqual(self.record.estado, EstadoMensaje.LEIDO)

    def test_failed_stores_error_and_marks_delivery(self):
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
        self.record.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.record.estado, EstadoMensaje.FALLIDO)
        self.assertEqual(self.record.error_codigo, "131047")
        self.assertIn("24 horas", self.record.error_detalle)
        self.assertEqual(self.delivery.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("24 horas", self.delivery.detalle_fallo)

    def test_status_of_unknown_message_is_ignored(self):
        response = self.post([{"id": "wamid.otro", "status": "sent", "timestamp": "1765500000"}])
        self.assertEqual(response.status_code, 200)

    def test_status_fills_bsuid(self):
        self.post([{"id": "wamid.S", "status": "sent", "timestamp": "1765500000", "recipient_user_id": "AR.9"}])
        self.record.refresh_from_db()
        self.assertEqual(self.record.bsuid, "AR.9")


@override_settings(WHATSAPP_APP_SECRET=SECRET)
class WebhookTemplateTest(TestCase):
    def setUp(self):
        self.url = reverse("whatsapp-webhook")
        self.template = PlantillaWhatsApp.objects.create(
            meta_id="111",
            nombre="recibo_de_pago",
            idioma="es_AR",
            categoria=CategoriaPlantilla.UTILITY,
            estado=EstadoPlantilla.PENDING,
        )

    def post(self, field, value):
        body = json.dumps({"entry": [{"changes": [{"field": field, "value": value}]}]}).encode()
        return self.client.post(self.url, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body))

    def test_template_approval(self):
        self.post(
            "message_template_status_update",
            {"event": "APPROVED", "message_template_id": 111, "message_template_name": "recibo_de_pago",
             "message_template_language": "es_AR", "reason": "NONE"},
        )
        self.template.refresh_from_db()
        self.assertEqual(self.template.estado, EstadoPlantilla.APPROVED)
        self.assertEqual(self.template.motivo_rechazo, "")

    def test_rejection_stores_reason(self):
        self.post(
            "message_template_status_update",
            {"event": "REJECTED", "message_template_id": 111, "reason": "INVALID_FORMAT"},
        )
        self.template.refresh_from_db()
        self.assertEqual(self.template.estado, EstadoPlantilla.REJECTED)
        self.assertEqual(self.template.motivo_rechazo, "INVALID_FORMAT")

    def test_recategorization_to_marketing_raises_alert(self):
        self.post(
            "template_category_update",
            {"message_template_id": 111, "message_template_name": "recibo_de_pago", "message_template_language": "es_AR",
             "previous_category": "UTILITY", "new_category": "MARKETING"},
        )
        self.template.refresh_from_db()
        self.assertEqual(self.template.categoria, CategoriaPlantilla.MARKETING)
        self.assertEqual(self.template.categoria_anterior, CategoriaPlantilla.UTILITY)
        self.assertIsNotNone(self.template.recategorizada_en)

        api = APIClient()
        api.force_authenticate(get_user_model().objects.create_user(username="secretaria"))
        response = api.get(reverse("whatsapp-estado"))
        self.assertEqual(len(response.data["alertas"]), 1)


class ClientTest(TestCase):
    def test_template_send_with_document_and_params(self):
        client, session = client_with(fake_response(payload={"messages": [{"id": "wamid.X"}]}))
        wamid = client.send_template(
            "5492215551234", "recibo_de_pago", "es_AR", ["Ana", "1000"], {"media_id": "M1", "filename": "recibo.pdf"}
        )
        self.assertEqual(wamid, "wamid.X")
        method, url = session.request.call_args.args
        body = session.request.call_args.kwargs["json"]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://graph.test/v23.0/PN/messages")
        self.assertEqual(body["to"], "542215551234")
        self.assertEqual(body["template"]["name"], "recibo_de_pago")
        self.assertEqual(body["template"]["components"][0]["parameters"][0]["document"]["id"], "M1")
        self.assertEqual(body["template"]["components"][1]["parameters"][1]["text"], "1000")
        self.assertEqual(session.request.call_args.kwargs["headers"]["Authorization"], "Bearer token")

    def test_retries_on_429_and_5xx(self):
        client, session = client_with(
            fake_response(status=429),
            fake_response(status=503),
            fake_response(payload={"messages": [{"id": "wamid.R"}]}),
        )
        self.assertEqual(client.send_text("549221", "hola"), "wamid.R")
        self.assertEqual(session.request.call_count, 3)

    def test_does_not_retry_business_errors(self):
        client, session = client_with(
            fake_response(status=400, payload={"error": {"code": 131030, "message": "Recipient not in allowed list"}})
        )
        with self.assertRaises(WhatsAppError) as ctx:
            client.send_text("549221", "hola")
        self.assertEqual(session.request.call_count, 1)
        self.assertEqual(ctx.exception.code, 131030)
        self.assertIn("número de prueba", ctx.exception.user_message)

    def test_media_download_in_two_steps(self):
        client, session = client_with(
            fake_response(payload={"url": "https://lookaside.test/m1", "mime_type": "image/jpeg"}),
            fake_response(content=b"jpeg-bytes"),
        )
        content, mime = client.download_media("M1")
        self.assertEqual(content, b"jpeg-bytes")
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual(session.request.call_args_list[1].args[1], "https://lookaside.test/m1")

    def test_template_list_follows_pages(self):
        client, session = client_with(
            fake_response(payload={"data": [{"name": "a"}], "paging": {"next": "https://graph.test/next"}}),
            fake_response(payload={"data": [{"name": "b"}], "paging": {}}),
        )
        self.assertEqual([item["name"] for item in client.list_templates()], ["a", "b"])

    def test_phone_status_retries_without_new_fields(self):
        client, session = client_with(
            fake_response(status=400, payload={"error": {"code": 100, "message": "Tried accessing nonexisting field"}}),
            fake_response(payload={"display_phone_number": "+54 221", "quality_rating": "GREEN"}),
        )
        self.assertEqual(client.get_phone_number_status()["quality_rating"], "GREEN")


class SyncTemplatesTest(TestCase):
    def test_sync_creates_updates_and_disables(self):
        old = PlantillaWhatsApp.objects.create(
            nombre="vieja", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.APPROVED
        )
        existing = PlantillaWhatsApp.objects.create(
            nombre="aviso_deuda", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.PENDING
        )
        client = MagicMock()
        client.list_templates.return_value = [
            {"id": "1", "name": "recibo_de_pago", "language": "es_AR", "status": "APPROVED", "category": "UTILITY",
             "components": [{"type": "BODY", "text": "Hola {{1}}"}]},
            {"id": "2", "name": "aviso_deuda", "language": "es_AR", "status": "APPROVED", "category": "MARKETING"},
        ]
        result = sync_templates(client)
        self.assertEqual(result, {"sincronizadas": 2, "deshabilitadas": 1})
        receipt = PlantillaWhatsApp.objects.get(nombre="recibo_de_pago")
        self.assertEqual(receipt.uso, UsoPlantilla.RECIBO_PAGO)
        self.assertEqual(receipt.estado, EstadoPlantilla.APPROVED)
        self.assertEqual(receipt.meta_id, "1")
        existing.refresh_from_db()
        self.assertEqual(existing.categoria, CategoriaPlantilla.MARKETING)
        self.assertEqual(existing.categoria_anterior, CategoriaPlantilla.UTILITY)
        old.refresh_from_db()
        self.assertEqual(old.estado, EstadoPlantilla.DISABLED)

    def test_meta_sample_templates_are_hidden(self):
        PlantillaWhatsApp.objects.create(nombre="hello_world", idioma="en_US", estado=EstadoPlantilla.APPROVED)
        client = MagicMock()
        client.list_templates.return_value = [
            {"id": "1", "name": "hello_world", "language": "en_US", "status": "APPROVED", "category": "UTILITY"},
            {"id": "2", "name": "jaspers_market_plain_text_v1", "language": "en_US", "status": "APPROVED", "category": "MARKETING"},
            {"id": "3", "name": "aviso_deuda", "language": "es_AR", "status": "APPROVED", "category": "UTILITY"},
        ]

        self.assertEqual(sync_templates(client), {"sincronizadas": 1, "deshabilitadas": 0})
        self.assertEqual(list(visible_templates().values_list("nombre", flat=True)), ["aviso_deuda"])


class SendServiceTest(TestCase):
    def test_text_send_is_recorded(self):
        client = MagicMock()
        client.send_text.return_value = "wamid.T"
        record = send_text_message("+54 9 221 555-1234", "hola", client=client)
        self.assertEqual(record.wamid, "wamid.T")
        self.assertEqual(record.estado, EstadoMensaje.ACEPTADO)
        self.assertEqual(record.telefono, "5492215551234")
        client.send_text.assert_called_once_with("5492215551234", "hola")

    def test_failed_send_is_recorded_with_reason(self):
        template = PlantillaWhatsApp.objects.create(
            nombre="aviso_deuda", idioma="es_AR", categoria=CategoriaPlantilla.UTILITY, estado=EstadoPlantilla.APPROVED
        )
        client = MagicMock()
        client.send_template.side_effect = WhatsAppError("x", code=131026)
        with self.assertRaises(WhatsAppError):
            send_template_message("5492215551234", template, ["Ana"], client=client)
        record = MensajeWhatsApp.objects.get()
        self.assertEqual(record.estado, EstadoMensaje.FALLIDO)
        self.assertEqual(record.error_codigo, "131026")
        self.assertEqual(record.plantilla, template)


class ApprovalTransactionTest(TransactionTestCase):
    def test_approval_runs_in_its_own_transaction(self):
        from .approval import ApprovalError, approve_receipt

        with self.assertRaisesMessage(ApprovalError, "El comprobante no existe."):
            approve_receipt(999, 1, [1], "1000.00")


class DocumentDetailTest(TestCase):
    def test_expired_document_shows_when_it_expired(self):
        self.assertEqual(document_detail("Apto físico", "14/12/2026", True), "Apto físico (venció el 14/12/2026)")

    def test_upcoming_document_shows_days_left(self):
        today = date(2026, 12, 10)
        self.assertEqual(
            document_detail("Apto físico", "15/12/2026", False, today), "Apto físico (vence el 15/12/2026, faltan 5 días)"
        )
        self.assertEqual(
            document_detail("DNI", "11/12/2026", False, today), "DNI (vence el 11/12/2026, falta 1 día)"
        )


class PhonesTest(TestCase):
    def test_key_ignores_9_and_15(self):
        self.assertEqual(phone_key("5492215551234"), phone_key("542215551234"))
        self.assertEqual(phone_key("(221) 15-555-1234"), "2215551234")

    def test_outbound_removes_argentine_9(self):
        self.assertEqual(outbound_wa_id("+54 9 11 4989-2445"), "541149892445")
        self.assertEqual(outbound_wa_id("541149892445"), "541149892445")
        self.assertEqual(outbound_wa_id("5215512345678"), "5215512345678")

    def test_finds_person_by_last_10_digits(self):
        person = Persona.objects.create(nombre="Ana", apellido="Paz", dni="30111222", telefono="221 555 1234")
        self.assertEqual(find_persona_by_phone("542215551234"), person)
        self.assertIsNone(find_persona_by_phone("5491100000000"))


class StatusViewTest(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_requires_authentication(self):
        self.assertEqual(self.api.get(reverse("whatsapp-estado")).status_code, 401)

    @override_settings(WHATSAPP_ACCESS_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="", WHATSAPP_WABA_ID="")
    def test_reports_status_when_not_configured(self):
        self.api.force_authenticate(get_user_model().objects.create_user(username="secretaria"))
        response = self.api.get(reverse("whatsapp-estado"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["configurado"])
        self.assertNotIn("servicio_mes", response.data)


class MonthlySpendingTest(TestCase):
    def test_spending_adds_meta_costs_by_category_and_type(self):
        from .services import monthly_spending

        client = MagicMock()
        client.get_pricing_analytics.return_value = {"currency": "USD", "points": [
            {"pricing_category": "UTILITY", "pricing_type": "REGULAR", "volume": 3, "cost": 0.078},
            {"pricing_category": "UTILITY", "pricing_type": "REGULAR", "volume": 2, "cost": 0.052},
            {"pricing_category": "SERVICE", "pricing_type": "FREE_CUSTOMER_SERVICE", "volume": 7, "cost": 0},
        ]}

        spending = monthly_spending(client)

        self.assertEqual((spending["moneda"], spending["total"], spending["mensajes"]), ("USD", "0.130", 12))
        self.assertEqual(
            [(row["categoria"], row["tipo"], row["mensajes"], row["costo"]) for row in spending["detalle"]],
            [("utility", "regular", 5, "0.130"), ("service", "free_customer_service", 7, "0")],
        )

    def test_a_meta_error_does_not_break_the_status(self):
        from .services import integration_status

        client = MagicMock()
        client.is_configured.return_value = True
        client.get_phone_number_status.return_value = {}
        client.get_account_status.return_value = {}
        error = WhatsAppError("sin permiso")
        client.get_pricing_analytics.side_effect = error

        status = integration_status(client)

        self.assertIsNone(status["gasto_mes"])
        self.assertEqual(status["gasto_mes_error"], error.user_message)


class HealthProblemsTest(TestCase):
    def test_extracts_problems_of_each_entity(self):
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


WHATSAPP_READY = {
    "WHATSAPP_ENABLED": True,
    "WHATSAPP_ACCESS_TOKEN": "token",
    "WHATSAPP_PHONE_NUMBER_ID": "PN",
    "WHATSAPP_WABA_ID": "WABA",
}


def adult_member(phone="2215551234", dni="30111222"):
    from datetime import date

    from padron.models import Socio

    person = Persona.objects.create(
        nombre="Ana", apellido="Paz", dni=dni, telefono=phone, fecha_nacimiento=date(1990, 1, 1)
    )
    return Socio.objects.create(persona=person)


def enable_whatsapp(**values):
    from configuracion.models import ConfiguracionGeneral

    configuration = ConfiguracionGeneral.load()
    configuration.whatsapp_habilitado = True
    for field, value in values.items():
        setattr(configuration, field, value)
    configuration.save()
    return configuration


@override_settings(**WHATSAPP_READY)
class NotificationChannelsTest(TestCase):
    def test_channels_depend_on_the_setting_and_the_integration(self):
        from .queue import notification_channels

        self.assertEqual(notification_channels("MAIL"), {"MAIL"})
        self.assertEqual(notification_channels("WHATSAPP"), {"MAIL"})
        enable_whatsapp()
        self.assertEqual(notification_channels("WHATSAPP"), {"WHATSAPP"})
        self.assertEqual(notification_channels("AMBOS"), {"MAIL", "WHATSAPP"})

    def test_manual_payment_receipt_uses_the_manual_channel(self):
        from unittest.mock import patch

        from finanzas.services import notify_payment_receipt

        enable_whatsapp(canal_recibo_pago_manual="WHATSAPP", canal_recibo_pago_validado="MAIL")
        with patch("django_q.tasks.async_task") as async_task:
            with self.captureOnCommitCallbacks(execute=True):
                notify_payment_receipt(MagicMock(pk=7))
        tasks = [call.args[0] for call in async_task.call_args_list]
        self.assertEqual(tasks, ["whatsapp.tasks.send_payment_receipt"])

    def test_validated_payment_receipt_uses_the_validated_channel(self):
        from unittest.mock import patch

        from finanzas.services import notify_payment_receipt

        enable_whatsapp(canal_recibo_pago_manual="WHATSAPP", canal_recibo_pago_validado="MAIL")
        with patch("django_q.tasks.async_task") as async_task:
            with self.captureOnCommitCallbacks(execute=True):
                notify_payment_receipt(MagicMock(pk=7), validated=True)
        tasks = [call.args[0] for call in async_task.call_args_list]
        self.assertEqual(tasks, ["finanzas.tasks.enviar_comprobante_pago_email"])

    def test_whatsapp_receipt_goes_by_email_when_whatsapp_is_unavailable(self):
        from unittest.mock import patch

        from configuracion.models import ConfiguracionGeneral
        from finanzas.services import notify_payment_receipt

        configuration = ConfiguracionGeneral.load()
        configuration.canal_recibo_pago_manual = "WHATSAPP"
        configuration.save()
        with patch("django_q.tasks.async_task") as async_task:
            with self.captureOnCommitCallbacks(execute=True):
                notify_payment_receipt(MagicMock(pk=7))
        tasks = [call.args[0] for call in async_task.call_args_list]
        self.assertEqual(tasks, ["finanzas.tasks.enviar_comprobante_pago_email"])

    def test_receipt_not_sent_when_the_channel_is_none(self):
        from unittest.mock import patch

        from finanzas.services import notify_payment_receipt

        enable_whatsapp(canal_recibo_pago_manual="NINGUNO", canal_recibo_pago_validado="NINGUNO")
        with patch("django_q.tasks.async_task") as async_task:
            with self.captureOnCommitCallbacks(execute=True):
                notify_payment_receipt(MagicMock(pk=7))
                notify_payment_receipt(MagicMock(pk=8), validated=True)
        async_task.assert_not_called()


class WhatsAppContactTest(TestCase):
    def test_adult_without_phone_fails_with_reason(self):
        from .contacts import NO_PHONE, resolve_whatsapp_contact

        self.assertEqual(resolve_whatsapp_contact(adult_member(phone="")).motivo, NO_PHONE)

    def test_adult_with_phone_receives_without_explicit_consent(self):
        from .contacts import resolve_whatsapp_contact

        contact = resolve_whatsapp_contact(adult_member())

        self.assertEqual(contact.phone, "5492215551234")
        self.assertIsNone(contact.motivo)

    def test_minor_goes_to_the_first_relative_with_phone(self):
        from datetime import date

        from padron.models import Categoria, Jugador, Socio, VinculoFamiliar

        from .contacts import resolve_whatsapp_contact

        minor = Persona.objects.create(nombre="Tomás", apellido="Paz", dni="50111222", fecha_nacimiento=date(2015, 1, 1))
        player = Jugador.objects.create(
            socio=Socio.objects.create(persona=minor),
            categoria=Categoria.objects.create(nombre="Infantiles", anio_vigente=2026, genero="M"),
        )
        father = Persona.objects.create(nombre="Luis", apellido="Paz", dni="28111222", telefono="2215550001")
        mother = Persona.objects.create(nombre="Laura", apellido="Paz", dni="28111333", telefono="2215550002")
        stranger = Persona.objects.create(nombre="Eva", apellido="Paz", dni="28111444", telefono="")
        VinculoFamiliar.objects.create(jugador=player, persona=father, relacion="Padre", responsable_legal=True)
        VinculoFamiliar.objects.create(jugador=player, persona=stranger, relacion="Tía", remitente_notificaciones=True)
        VinculoFamiliar.objects.create(jugador=player, persona=mother, relacion="Madre", responsable_legal=True)

        contact = resolve_whatsapp_contact(player.socio)

        self.assertEqual(contact.persona, father)
        self.assertEqual(contact.phone, "5492215550001")
        self.assertEqual(contact.nombre, "Luis")


@override_settings(**WHATSAPP_READY)
class WhatsAppQueueTest(TestCase):
    def setUp(self):
        from comunicaciones.models import TipoNotificacion

        self.configuration = enable_whatsapp(whatsapp_limite_diario=10, whatsapp_reserva_critica=2)
        self.member = adult_member()
        self.template = PlantillaWhatsApp.objects.create(
            nombre="recibo_de_pago",
            idioma="es_AR",
            categoria=CategoriaPlantilla.UTILITY,
            estado=EstadoPlantilla.APPROVED,
            uso=UsoPlantilla.RECIBO_PAGO,
            componentes=[{"type": "HEADER", "format": "DOCUMENT"}, {"type": "BODY", "text": "Hola {{1}}"}],
        )
        self.tipo = TipoNotificacion.MANUAL
        self.client_mock = MagicMock()
        self.client_mock.upload_media.return_value = "MEDIA"
        self.client_mock.send_template.return_value = "wamid.T"
        self.client_mock.send_document.return_value = "wamid.D"

    def enqueue(self, priority=None):
        from comunicaciones.models import PrioridadEnvio

        from .queue import enqueue_whatsapp_notification

        with self.captureOnCommitCallbacks(execute=False):
            notification = enqueue_whatsapp_notification(
                "Recibo", "x", self.tipo, socios=[self.member], prioridad=priority or PrioridadEnvio.CRITICA
            )
        return notification.envios.get()

    def dispatch(self):
        from unittest.mock import patch

        from .messages import OutgoingMessage
        from .queue import dispatch_batch

        message = OutgoingMessage(
            usage=UsoPlantilla.RECIBO_PAGO,
            params=["Ana", "1.000,00", "Ana Paz", "00000001"],
            text="Hola Ana",
            document=("recibo.pdf", b"%PDF", "application/pdf"),
        )
        with patch("whatsapp.queue.build_message", return_value=message):
            return dispatch_batch(self.client_mock)

    def test_member_without_phone_fails_when_queued(self):
        self.member.persona.telefono = ""
        self.member.persona.save()

        delivery = self.enqueue()

        self.assertEqual(delivery.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("teléfono", delivery.detalle_fallo)

    def test_closed_window_sends_the_template_with_the_receipt(self):
        delivery = self.enqueue()

        summary = self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(summary["enviados"], 1)
        self.assertEqual(delivery.estado, EstadoNotificacion.ENVIADA)
        to, name, language, params, header = self.client_mock.send_template.call_args.args
        self.assertEqual((to, name, language), ("5492215551234", "recibo_de_pago", "es_AR"))
        self.assertEqual(params[0], "Ana")
        self.assertEqual(header, {"media_id": "MEDIA", "filename": "recibo.pdf"})
        record = MensajeWhatsApp.objects.get(wamid="wamid.T")
        self.assertEqual((record.envio_notificacion, record.persona, record.plantilla), (delivery, self.member.persona, self.template))

    def test_open_window_sends_a_free_service_message(self):
        MensajeWhatsApp.objects.create(
            wamid="wamid.IN", direccion=DireccionMensaje.ENTRANTE, telefono="5492215551234", estado=EstadoMensaje.RECIBIDO
        )
        delivery = self.enqueue()

        self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(delivery.estado, EstadoNotificacion.ENVIADA)
        self.client_mock.send_template.assert_not_called()
        self.client_mock.send_document.assert_called_once_with("5492215551234", "MEDIA", "recibo.pdf", "Hola Ana")
        self.assertIsNone(MensajeWhatsApp.objects.get(wamid="wamid.D").plantilla)

    def chat_receipt(self):
        from .queue import CHAT_RECEIPT_KEY

        delivery = self.enqueue()
        delivery.datos_whatsapp = {**delivery.datos_whatsapp, CHAT_RECEIPT_KEY: True}
        delivery.save()
        return delivery

    def test_chat_receipt_goes_as_a_document_while_the_window_is_open(self):
        from unittest.mock import patch

        MensajeWhatsApp.objects.create(
            wamid="wamid.IN", direccion=DireccionMensaje.ENTRANTE, telefono="5492215551234", estado=EstadoMensaje.RECIBIDO
        )
        delivery = self.chat_receipt()

        with patch("whatsapp.queue.send_receipt_by_configured_channel") as fallback:
            self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(delivery.estado, EstadoNotificacion.ENVIADA)
        self.client_mock.send_document.assert_called_once()
        fallback.assert_not_called()

    def test_chat_receipt_uses_the_configured_channel_when_the_window_closed(self):
        from unittest.mock import patch

        from .queue import WINDOW_CLOSED

        delivery = self.chat_receipt()

        with patch("whatsapp.queue.send_receipt_by_configured_channel") as fallback:
            self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual((delivery.estado, delivery.detalle_fallo), (EstadoNotificacion.CANCELADA, WINDOW_CLOSED))
        self.client_mock.send_template.assert_not_called()
        fallback.assert_called_once()

    def test_chat_receipt_uses_the_configured_channel_when_sending_fails(self):
        from unittest.mock import patch

        from .client import WhatsAppError

        MensajeWhatsApp.objects.create(
            wamid="wamid.IN", direccion=DireccionMensaje.ENTRANTE, telefono="5492215551234", estado=EstadoMensaje.RECIBIDO
        )
        delivery = self.chat_receipt()
        self.client_mock.send_document.side_effect = WhatsAppError("Rechazado", code="131051", status=400)

        with patch("whatsapp.queue.send_receipt_by_configured_channel") as fallback:
            self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(delivery.estado, EstadoNotificacion.FALLIDA)
        fallback.assert_called_once()

    def test_without_an_approved_template_it_fails_with_reason(self):
        self.template.estado = EstadoPlantilla.PENDING
        self.template.save()
        delivery = self.enqueue()

        self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(delivery.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("plantilla aprobada", delivery.detalle_fallo)

    def test_daily_limit_keeps_regular_messages_waiting_but_not_receipts(self):
        from comunicaciones.models import PrioridadEnvio

        for index in range(8):
            MensajeWhatsApp.objects.create(
                direccion=DireccionMensaje.SALIENTE,
                telefono=f"54922100000{index:02d}",
                plantilla=self.template,
                estado=EstadoMensaje.ENTREGADO,
            )
        regular = self.enqueue(PrioridadEnvio.ALTA)
        critical = self.enqueue(PrioridadEnvio.CRITICA)

        summary = self.dispatch()

        regular.refresh_from_db()
        critical.refresh_from_db()
        self.assertEqual(regular.estado, EstadoNotificacion.PROGRAMADA)
        self.assertEqual(critical.estado, EstadoNotificacion.ENVIADA)
        self.assertEqual((summary["enviados"], summary["en_espera"]), (1, 1))

    def test_rate_limit_error_is_retried_later(self):
        self.client_mock.send_template.side_effect = WhatsAppError("limit", code=130429, status=400)
        delivery = self.enqueue()

        self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(delivery.estado, EstadoNotificacion.PROGRAMADA)
        self.assertEqual(delivery.intentos, 1)
        self.assertIsNotNone(delivery.proximo_intento)

    def test_disabled_integration_does_not_send(self):
        self.configuration.whatsapp_habilitado = False
        self.configuration.save()
        delivery = self.enqueue()

        summary = self.dispatch()

        delivery.refresh_from_db()
        self.assertEqual(summary["enviados"], 0)
        self.assertEqual(delivery.estado, EstadoNotificacion.PROGRAMADA)


class ReceiptParsingTest(TestCase):
    def test_amounts_in_argentine_and_plain_formats(self):
        from decimal import Decimal

        from .receipt_readers.base import parse_amount

        self.assertEqual(parse_amount("15000.50"), Decimal("15000.50"))
        self.assertEqual(parse_amount("$ 15.000,50"), Decimal("15000.50"))
        self.assertEqual(parse_amount("15,000.50"), Decimal("15000.50"))
        self.assertEqual(parse_amount("1500,5"), Decimal("1500.50"))
        self.assertIsNone(parse_amount("abc"))
        self.assertIsNone(parse_amount("0"))

    def test_json_is_normalized_and_invalid_answers_fail(self):
        from datetime import date
        from decimal import Decimal

        from .receipt_readers import ReceiptReadError
        from .receipt_readers.base import receipt_from_json

        data = receipt_from_json(
            '{"is_receipt": true, "amount": "1000", "operation_date": "2026-12-01", "operation_number": " 123 ",'
            ' "payer_cuit": "20-30111222-3", "payer_name": null, "payer_bank": "Ualá", "destination_account": "club.alias",'
            ' "confidence": 1.7}',
            "fake",
        )
        self.assertEqual(
            (data.amount, data.operation_date, data.operation_number, data.payer_cuit, data.payer_name, data.confidence),
            (Decimal("1000.00"), date(2026, 12, 1), "123", "20301112223", "", Decimal("1.000")),
        )
        with self.assertRaises(ReceiptReadError):
            receipt_from_json("not json", "fake")
        with self.assertRaises(ReceiptReadError):
            receipt_from_json({"amount": "1"}, "fake")


class ReceiptReadersTest(TestCase):
    ANSWER = (
        '{"is_receipt": true, "amount": "2500.00", "operation_date": "2026-12-10", "operation_number": "A1",'
        ' "payer_cuit": null, "payer_name": "Ana Paz", "payer_bank": "Brubank", "destination_account": null,'
        ' "confidence": 0.9}'
    )

    def claude_reader(self, response):
        from unittest.mock import patch

        from .receipt_readers.claude import ClaudeReceiptReader

        with patch("anthropic.Anthropic") as client_class:
            client_class.return_value.beta.messages.create.return_value = response
            reader = ClaudeReceiptReader(api_key="key")
        return reader, client_class.return_value.beta.messages.create

    def test_claude_reader_sends_pdf_as_document_with_structured_output(self):
        from decimal import Decimal

        response = MagicMock(stop_reason="end_turn", content=[MagicMock(type="text", text=self.ANSWER)])
        reader, create = self.claude_reader(response)

        data = reader.read(b"%PDF-1.4", "application/pdf")

        kwargs = create.call_args.kwargs
        self.assertEqual((data.amount, data.payer_name, data.provider), (Decimal("2500.00"), "Ana Paz", "anthropic"))
        self.assertEqual(kwargs["model"], "claude-opus-5-5")
        self.assertEqual(kwargs["messages"][0]["content"][0]["type"], "document")
        self.assertEqual(kwargs["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(kwargs["fallbacks"], "default")

    def test_claude_refusal_is_a_read_error(self):
        from .receipt_readers import ReceiptReadError

        reader, _ = self.claude_reader(MagicMock(stop_reason="refusal", content=[]))
        with self.assertRaises(ReceiptReadError):
            reader.read(b"img", "image/png")

    def test_gemini_reader_parses_the_candidate_text(self):
        from .receipt_readers.gemini import GeminiReceiptReader

        session = MagicMock()
        session.post.return_value = MagicMock(
            status_code=200, json=lambda: {"candidates": [{"content": {"parts": [{"text": self.ANSWER}]}}]}
        )
        data = GeminiReceiptReader(api_key="key", model="gemini-model", session=session).read(b"img", "image/jpeg")

        self.assertEqual((data.operation_number, data.provider), ("A1", "gemini"))
        self.assertIn("gemini-model:generateContent", session.post.call_args.args[0])

    def test_factory_follows_the_settings(self):
        from .receipt_readers import ReceiptReadError, get_receipt_reader
        from .receipt_readers.fake import FakeReceiptReader

        with override_settings(RECEIPT_READER_PROVIDER="fake"):
            self.assertIsInstance(get_receipt_reader(), FakeReceiptReader)
        with override_settings(RECEIPT_READER_PROVIDER="manual"):
            self.assertIsNone(get_receipt_reader())
        with override_settings(RECEIPT_READER_PROVIDER="otro"):
            with self.assertRaises(ReceiptReadError):
                get_receipt_reader()


@override_settings(**WHATSAPP_READY)
class InboundReceiptTest(TestCase):
    def setUp(self):
        import shutil
        import tempfile

        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        settings_override = override_settings(MEDIA_ROOT=media_root)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        enable_whatsapp(procesar_comprobantes_whatsapp=True, club_alias="club.berisso")
        self.client_api = MagicMock()
        self.client_api.download_media.return_value = (b"receipt-bytes", "image/jpeg")
        self.client_api.send_text.side_effect = lambda to, body: f"wamid.reply{self.client_api.send_text.call_count}"
        Persona.objects.create(nombre="Ana María", apellido="Paz", dni="30111222", telefono="2215551234")
        self.counter = 0

    def inbound(self, kind="image", mime_type="image/jpeg", text=None):
        self.counter += 1
        content = {"type": kind, kind: {"body": text} if text else {"id": f"M{self.counter}", "mime_type": mime_type}}
        return MensajeWhatsApp.objects.create(
            wamid=f"wamid.in{self.counter}",
            direccion=DireccionMensaje.ENTRANTE,
            telefono="5492215551234",
            tipo={"image": TipoMensaje.IMAGE, "document": TipoMensaje.DOCUMENT, "text": TipoMensaje.TEXT}[kind],
            contenido=content,
            estado=EstadoMensaje.RECIBIDO,
        )

    def reader(self, **values):
        from decimal import Decimal

        from .receipt_readers import ReceiptData
        from .receipt_readers.fake import FakeReceiptReader

        data = {"is_receipt": True, "amount": Decimal("1500.00"), "operation_number": "OP1", "confidence": Decimal("0.95")}
        data.update(values)
        return FakeReceiptReader(ReceiptData(provider="fake", **data))

    def process(self, message, reader=None):
        from .inbound import process_inbound_message

        return process_inbound_message(message.pk, client=self.client_api, reader=reader or self.reader())

    def replies(self):
        return [call.args[1] for call in self.client_api.send_text.call_args_list]

    def test_readable_receipt_waits_for_approval_and_is_acknowledged(self):
        from .models import EstadoComprobanteTransferencia

        enable_whatsapp(canal_recibo_pago_validado="MAIL")
        receipt = self.process(self.inbound())

        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)
        self.assertTrue(receipt.archivo.name)
        self.assertEqual(len(receipt.hash_archivo), 64)
        self.assertEqual(receipt.advertencias, [])
        self.assertEqual(self.replies(), ["¡Hola! Recibimos tu comprobante por $1.500,00. Una vez validado, te enviaremos el recibo por correo electrónico."])

    def test_without_reader_the_receipt_waits_for_manual_review(self):
        from .inbound import process_inbound_message, retry_unread_receipts
        from .models import EstadoComprobanteTransferencia

        with override_settings(RECEIPT_READER_PROVIDER="manual"):
            receipt = process_inbound_message(self.inbound().pk, client=self.client_api)
            self.assertEqual(retry_unread_receipts(client=self.client_api), 0)

        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)
        self.assertEqual((receipt.proveedor_lectura, receipt.monto), ("manual", None))
        self.assertTrue(receipt.archivo.name)
        self.assertEqual(receipt.advertencias, [])
        self.assertEqual(self.replies(), ["¡Hola! Recibimos tu comprobante."])

    def test_reply_without_amount_drops_the_amount_fragment(self):
        from .inbound import fill_reply

        self.assertEqual(fill_reply("Recibimos {monto} de {nombre}", monto=None, nombre="Ana"), "Recibimos de Ana")
        self.assertEqual(fill_reply("Recibimos tu pago por ${monto}.", monto=None), "Recibimos tu pago.")
        self.assertEqual(fill_reply("Recibimos tu pago por ${monto}.", monto="10,00"), "Recibimos tu pago por $10,00.")

    def test_reply_names_the_receipt_channel_or_drops_the_sentence(self):
        from .inbound import fill_reply

        text = "Recibimos tu pago. Te enviaremos el recibo {via_recibo}. ¡Gracias!"
        self.assertEqual(fill_reply(text, via_recibo="por WhatsApp"), "Recibimos tu pago. Te enviaremos el recibo por WhatsApp. ¡Gracias!")
        self.assertEqual(fill_reply(text, via_recibo=""), "Recibimos tu pago. ¡Gracias!")
        self.assertEqual(fill_reply("¡Hola {nombre}!", nombre=""), "¡Hola!")

    def test_acknowledgement_names_whatsapp_when_it_is_the_validated_channel(self):
        enable_whatsapp(canal_recibo_pago_validado="WHATSAPP")

        self.process(self.inbound())

        self.assertTrue(self.replies()[0].endswith("te enviaremos el recibo por WhatsApp."))

    def test_acknowledgement_mentions_the_chat_when_the_receipt_can_go_by_it(self):
        from .inbound import receipt_channel_text

        configuration = enable_whatsapp(enviar_recibo_en_ventana=True, canal_recibo_pago_validado="MAIL")
        self.assertEqual(receipt_channel_text(configuration), "por este medio o por correo electrónico")
        configuration = enable_whatsapp(canal_recibo_pago_validado="NINGUNO")
        self.assertEqual(receipt_channel_text(configuration), "por este medio")
        configuration = enable_whatsapp(canal_recibo_pago_validado="WHATSAPP")
        self.assertEqual(receipt_channel_text(configuration), "por WhatsApp")
        configuration = enable_whatsapp(enviar_recibo_en_ventana=False, canal_recibo_pago_validado="NINGUNO")
        self.assertEqual(receipt_channel_text(configuration), "")

    def test_files_the_reader_does_not_recognize_go_to_manual_review(self):
        from .models import EstadoComprobanteTransferencia

        receipt = self.process(self.inbound(), self.reader(is_receipt=False, amount=None))

        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)
        self.assertEqual(receipt.advertencias, [])
        self.assertEqual(self.replies(), ["¡Hola! Recibimos tu comprobante."])

    def test_receipt_without_amount_goes_to_manual_review(self):
        from .models import EstadoComprobanteTransferencia

        receipt = self.process(self.inbound(), self.reader(amount=None))

        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)
        self.assertEqual(receipt.advertencias, [])

    def test_same_file_or_same_operation_is_a_duplicate(self):
        from .inbound import DUPLICATE_REPLY
        from .models import EstadoComprobanteTransferencia

        first = self.process(self.inbound())
        by_hash = self.process(self.inbound())
        self.client_api.download_media.return_value = (b"other-bytes", "image/jpeg")
        by_operation = self.process(self.inbound())

        self.assertEqual((by_hash.estado, by_hash.duplicado_de), (EstadoComprobanteTransferencia.DUPLICADO, first))
        self.assertEqual((by_operation.estado, by_operation.duplicado_de), (EstadoComprobanteTransferencia.DUPLICADO, first))
        self.assertEqual(self.replies()[1:], [DUPLICATE_REPLY, DUPLICATE_REPLY])

    def test_destination_account_and_low_confidence_raise_warnings(self):
        from decimal import Decimal

        receipt = self.process(self.inbound(), self.reader(destination_account="otra.cuenta", confidence=Decimal("0.4")))

        self.assertIn("La cuenta de destino no coincide con el CBU ni el alias del club", receipt.advertencias)
        self.assertIn("La lectura tiene confianza baja: revisá los datos", receipt.advertencias)
        matching = self.process(self.inbound(), self.reader(operation_number="OP2", destination_account="CLUB.BERISSO"))
        self.assertNotIn("La cuenta de destino no coincide con el CBU ni el alias del club", matching.advertencias)

    def test_pdf_documents_are_read_and_other_documents_get_the_default_answer(self):
        from .models import EstadoComprobanteTransferencia

        receipt = self.process(self.inbound("document", "application/pdf"))
        self.assertEqual(receipt.tipo_mime, "application/pdf")
        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)

        reply = self.process(self.inbound("document", "application/zip"))
        self.assertEqual(reply.contenido["respuesta"], "no_comprobante")

    def test_text_messages_get_the_default_answer_at_most_every_twelve_hours(self):
        first = self.process(self.inbound("text", text="Hola"))
        second = self.process(self.inbound("text", text="¿Hola?"))

        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(len(self.replies()), 1)
        self.assertIn("exclusivo para recibir comprobantes", self.replies()[0])

    def test_texts_sent_around_the_receipt_become_observations(self):
        from datetime import timedelta

        from .inbound import nearby_texts

        receipt = self.process(self.inbound())
        sent_at = receipt.mensaje.creado_en
        before = self.inbound("text", text="Es la cuota de Tomás")
        after = self.inbound("text", text="y la de Juli")
        late = self.inbound("text", text="Otra consulta")
        MensajeWhatsApp.objects.filter(pk=before.pk).update(creado_en=sent_at - timedelta(minutes=1))
        MensajeWhatsApp.objects.filter(pk=after.pk).update(creado_en=sent_at + timedelta(minutes=2))
        MensajeWhatsApp.objects.filter(pk=late.pk).update(creado_en=sent_at + timedelta(minutes=3))
        receipt.mensaje.contenido["image"]["caption"] = "Pago de diciembre"
        receipt.mensaje.save(update_fields=["contenido"])

        self.assertEqual(nearby_texts(receipt.mensaje), ["Pago de diciembre", "Es la cuota de Tomás", "y la de Juli"])

    def test_a_text_right_after_a_receipt_gets_no_default_answer(self):
        self.process(self.inbound())
        replies = len(self.replies())

        self.assertIsNone(self.process(self.inbound("text", text="Es la cuota de Tomás")))
        self.assertEqual(len(self.replies()), replies)

    def test_reader_errors_keep_the_receipt_to_retry(self):
        from .models import EstadoComprobanteTransferencia
        from .receipt_readers import ReceiptReadError

        reader = MagicMock()
        reader.read.side_effect = ReceiptReadError("Sin conexión")
        receipt = self.process(self.inbound(), reader)

        self.assertEqual((receipt.estado, receipt.advertencias), (EstadoComprobanteTransferencia.RECIBIDO, ["Sin conexión"]))
        self.assertEqual(self.replies(), [])

    def test_operation_date_defaults_to_the_day_the_receipt_was_sent(self):
        from datetime import date, datetime

        from django.utils import timezone

        from .inbound import process_inbound_message
        from .receipt_readers import ReceiptReadError

        sent_at = timezone.make_aware(datetime(2026, 12, 6, 23, 30))

        def sent_message():
            message = self.inbound()
            MensajeWhatsApp.objects.filter(pk=message.pk).update(creado_en=sent_at)
            return message

        with override_settings(RECEIPT_READER_PROVIDER="manual"):
            manual = process_inbound_message(sent_message().pk, client=self.client_api)
        failing = MagicMock()
        failing.read.side_effect = ReceiptReadError("Sin conexión")
        self.client_api.download_media.return_value = (b"second", "image/jpeg")
        unread = self.process(sent_message(), failing)
        self.client_api.download_media.return_value = (b"third", "image/jpeg")
        without_date = self.process(sent_message(), self.reader(operation_number="OP3"))
        self.client_api.download_media.return_value = (b"fourth", "image/jpeg")
        with_date = self.process(sent_message(), self.reader(operation_number="OP4", operation_date=date(2026, 12, 5)))

        self.assertEqual(manual.fecha_operacion, date(2026, 12, 6))
        self.assertEqual(unread.fecha_operacion, date(2026, 12, 6))
        self.assertEqual(without_date.fecha_operacion, date(2026, 12, 6))
        self.assertEqual(with_date.fecha_operacion, date(2026, 12, 5))

    def test_nothing_happens_when_processing_is_disabled(self):
        enable_whatsapp(procesar_comprobantes_whatsapp=False)

        self.assertIsNone(self.process(self.inbound()))
        self.client_api.download_media.assert_not_called()

    @override_settings(WHATSAPP_APP_SECRET=SECRET)
    def post_webhook_text(self, wamid):
        from unittest.mock import patch

        body = json.dumps({"entry": [{"changes": [{"field": "messages", "value": {
            "messages": [{"id": wamid, "from": "5492215551234", "type": "text", "text": {"body": "Hola"}, "timestamp": "1765000000"}],
        }}]}]}).encode()
        with patch("django_q.tasks.async_task") as async_task:
            response = self.client.post(
                reverse("whatsapp-webhook"), body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signed(body)
            )
        self.assertEqual(response.status_code, 200)
        return async_task

    def test_webhook_leaves_messages_waiting_for_the_group(self):
        async_task = self.post_webhook_text("wamid.hook")

        async_task.assert_not_called()
        self.assertIsNone(MensajeWhatsApp.objects.get(wamid="wamid.hook").procesado_en)

    def test_webhook_processes_at_once_without_wait(self):
        from .inbound import INBOUND_GROUPS_TASK

        enable_whatsapp(minutos_espera_respuesta=0)
        async_task = self.post_webhook_text("wamid.hook")

        async_task.assert_called_once_with(INBOUND_GROUPS_TASK, save=False)

    def group_message(self, minutes_ago, kind="image", text=None):
        from datetime import timedelta

        from django.utils import timezone

        message = self.inbound(kind, text=text)
        MensajeWhatsApp.objects.filter(pk=message.pk).update(creado_en=timezone.now() - timedelta(minutes=minutes_ago))
        return message

    def test_messages_of_a_sender_are_answered_together_after_the_wait(self):
        from .inbound import process_inbound_groups
        from .models import ComprobanteTransferencia

        socio_persona = Persona.objects.create(nombre="Tomás", apellido="Gómez", dni="45111222")
        socio = Socio.objects.create(persona=socio_persona)
        self.group_message(3, "text", "Hola, paso el comprobante")
        self.group_message(2.5)
        self.group_message(2.2, "text", "Es la cuota de Tomás Gómez")

        processed = process_inbound_groups(client=self.client_api, reader=self.reader())

        self.assertEqual(processed, 1)
        receipt = ComprobanteTransferencia.objects.get()
        self.assertEqual(receipt.observaciones, ["Hola, paso el comprobante", "Es la cuota de Tomás Gómez"])
        self.assertIn(socio.pk, [item["socio_id"] for item in receipt.socios_sugeridos])
        self.assertEqual(len(self.replies()), 1)
        self.assertIn("Recibimos tu comprobante", self.replies()[0])
        self.assertFalse(MensajeWhatsApp.objects.filter(direccion=DireccionMensaje.ENTRANTE, procesado_en__isnull=True).exists())

    def test_a_group_waits_while_the_sender_keeps_writing(self):
        from .inbound import process_inbound_groups

        self.group_message(5, "text", "Hola")
        self.group_message(0.5)

        self.assertEqual(process_inbound_groups(client=self.client_api, reader=self.reader()), 0)
        self.assertEqual(self.replies(), [])

    def test_a_late_text_is_added_to_the_pending_receipt_without_answering(self):
        from .inbound import process_inbound_groups
        from .models import ComprobanteTransferencia

        self.group_message(8)
        process_inbound_groups(client=self.client_api, reader=self.reader())
        self.group_message(4, "text", "Es de Juli, DNI 45.111.333")
        relative = Persona.objects.create(nombre="Juli", apellido="Paz", dni="45111333")
        socio = Socio.objects.create(persona=relative)

        process_inbound_groups(client=self.client_api, reader=self.reader())

        receipt = ComprobanteTransferencia.objects.get()
        self.assertEqual(receipt.observaciones, ["Es de Juli, DNI 45.111.333"])
        self.assertIn(socio.pk, [item["socio_id"] for item in receipt.socios_sugeridos])
        self.assertEqual(len(self.replies()), 1)

    def test_a_name_sent_before_the_receipt_is_used_to_suggest_the_socio(self):
        from .inbound import process_inbound_groups
        from .models import ComprobanteTransferencia

        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Tomás", apellido="Gómez", dni="45111222"))
        self.group_message(8, "text", "Tomás Gómez")
        process_inbound_groups(client=self.client_api, reader=self.reader())
        self.assertEqual(self.replies(), [])

        self.group_message(3)
        process_inbound_groups(client=self.client_api, reader=self.reader())

        receipt = ComprobanteTransferencia.objects.get()
        self.assertEqual(receipt.observaciones, ["Tomás Gómez"])
        self.assertIn(socio.pk, [item["socio_id"] for item in receipt.socios_sugeridos])
        self.assertEqual(len(self.replies()), 1)

    def test_a_text_already_added_to_a_previous_receipt_is_not_reused(self):
        from .inbound import process_inbound_groups
        from .models import ComprobanteTransferencia

        self.group_message(12)
        process_inbound_groups(client=self.client_api, reader=self.reader())
        self.group_message(9, "text", "Es de Juli")
        process_inbound_groups(client=self.client_api, reader=self.reader())
        self.client_api.download_media.return_value = (b"other-bytes", "image/jpeg")
        self.group_message(3)
        process_inbound_groups(client=self.client_api, reader=self.reader(operation_number="OP2"))

        first, second = ComprobanteTransferencia.objects.order_by("pk")
        self.assertEqual(first.observaciones, ["Es de Juli"])
        self.assertEqual(second.observaciones, [])

    def test_a_lone_text_naming_a_socio_gets_no_default_answer(self):
        Socio.objects.create(persona=Persona.objects.create(nombre="Tomás", apellido="Gómez", dni="45111222"))

        self.assertIsNone(self.process(self.inbound("text", text="Es para Tomás Gómez")))
        self.assertEqual(self.replies(), [])

    def test_several_receipts_get_a_single_answer_without_amount(self):
        from .inbound import process_inbound_groups
        from .models import ComprobanteTransferencia

        self.group_message(3)
        self.client_api.download_media.side_effect = [(b"first", "image/jpeg"), (b"second", "image/jpeg")]
        self.group_message(3)

        process_inbound_groups(client=self.client_api, reader=self.reader(operation_number=""))

        self.assertEqual(ComprobanteTransferencia.objects.count(), 2)
        self.assertEqual(self.replies(), ["¡Hola! Recibimos tu comprobante."])

    def test_failed_downloads_are_retried_in_the_next_run(self):
        from .client import WhatsAppError
        from .inbound import process_inbound_groups

        message = self.group_message(3)
        self.client_api.download_media.side_effect = WhatsAppError("Sin conexión")

        process_inbound_groups(client=self.client_api, reader=self.reader())

        message.refresh_from_db()
        self.assertIsNone(message.procesado_en)
        self.assertEqual(self.replies(), [])

    def test_arrival_acknowledgement_is_marked(self):
        receipt = self.process(self.inbound())

        receipt.refresh_from_db()
        self.assertIsNotNone(receipt.acuse_enviado_en)

    def test_without_arrival_acknowledgement_it_is_sent_before_the_window_closes(self):
        from datetime import timedelta

        from django.utils import timezone

        from .inbound import acknowledge_before_window_closes

        configuration = enable_whatsapp(responder_al_recibir_comprobante=False)
        receipt = self.process(self.inbound())
        self.assertEqual(self.replies(), [])
        sent_at = receipt.mensaje.creado_en

        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, sent_at + timedelta(hours=20)), 0)
        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, sent_at + timedelta(hours=23, minutes=40)), 1)
        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, sent_at + timedelta(hours=23, minutes=45)), 0)

        self.assertEqual(len(self.replies()), 1)
        self.assertIn("Recibimos tu comprobante", self.replies()[0])
        self.assertLess(timezone.now() - sent_at, timedelta(hours=1))

    def test_resolved_receipts_get_no_late_acknowledgement(self):
        from datetime import timedelta

        from .inbound import acknowledge_before_window_closes
        from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia

        configuration = enable_whatsapp(responder_al_recibir_comprobante=False)
        receipt = self.process(self.inbound())
        ComprobanteTransferencia.objects.filter(pk=receipt.pk).update(estado=EstadoComprobanteTransferencia.APROBADO)

        later = receipt.mensaje.creado_en + timedelta(hours=23, minutes=40)
        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, later), 0)
        self.assertEqual(self.replies(), [])

    def test_a_new_message_moves_the_late_acknowledgement(self):
        from datetime import timedelta

        from .inbound import acknowledge_before_window_closes

        configuration = enable_whatsapp(responder_al_recibir_comprobante=False)
        receipt = self.process(self.inbound())
        later_message = self.inbound("text", text="¿Llegó?")
        MensajeWhatsApp.objects.filter(pk=later_message.pk).update(creado_en=receipt.mensaje.creado_en + timedelta(hours=5))

        at = receipt.mensaje.creado_en + timedelta(hours=23, minutes=40)
        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, at), 0)
        self.assertEqual(acknowledge_before_window_closes(configuration, self.client_api, at + timedelta(hours=5)), 1)

    def test_messages_are_discarded_while_processing_is_disabled(self):
        from .inbound import process_inbound_groups

        enable_whatsapp(procesar_comprobantes_whatsapp=False)
        message = self.group_message(3)

        self.assertEqual(process_inbound_groups(client=self.client_api), 0)
        message.refresh_from_db()
        self.assertIsNotNone(message.procesado_en)

    def test_unread_receipts_are_read_again_from_the_stored_file(self):
        from datetime import timedelta

        from django.utils import timezone

        from .inbound import retry_unread_receipts
        from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia
        from .receipt_readers import ReceiptReadError

        failing = MagicMock()
        failing.read.side_effect = ReceiptReadError("Sin conexión")
        receipt = self.process(self.inbound(), failing)
        ComprobanteTransferencia.objects.filter(pk=receipt.pk).update(actualizado_en=timezone.now() - timedelta(hours=1))

        self.assertEqual(retry_unread_receipts(client=self.client_api, reader=self.reader()), 1)
        receipt.refresh_from_db()
        self.assertEqual(receipt.estado, EstadoComprobanteTransferencia.PENDIENTE_APROBACION)

    def test_files_of_resolved_receipts_are_deleted_after_the_retention_days(self):
        from datetime import timedelta

        from django.utils import timezone

        from .inbound import purge_old_receipt_files
        from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia

        pending = self.process(self.inbound())
        self.client_api.download_media.return_value = (b"other", "image/jpeg")
        rejected = self.process(self.inbound(), self.reader(operation_number="OP2"))
        ComprobanteTransferencia.objects.filter(pk=rejected.pk).update(estado=EstadoComprobanteTransferencia.RECHAZADO)
        ComprobanteTransferencia.objects.update(actualizado_en=timezone.now() - timedelta(days=31))
        path = rejected.archivo.path

        self.assertEqual(purge_old_receipt_files(), 1)
        rejected.refresh_from_db()
        pending.refresh_from_db()
        self.assertEqual(rejected.archivo.name, "")
        self.assertIsNotNone(rejected.archivo_eliminado_en)
        self.assertTrue(pending.archivo.name)
        import os
        self.assertFalse(os.path.exists(path))


class ReceiptListTest(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(get_user_model().objects.create_user(username="revisor"))
        self.socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Paz", dni="30111222"))

    def receipt(self, index):
        from .models import ComprobanteTransferencia

        message = MensajeWhatsApp.objects.create(
            wamid=f"wamid.list{index}",
            direccion=DireccionMensaje.ENTRANTE,
            telefono="5492215551234",
            tipo=TipoMensaje.IMAGE,
            contenido={"type": "image", "image": {"id": f"M{index}"}},
            estado=EstadoMensaje.RECIBIDO,
        )
        receipt = ComprobanteTransferencia.objects.create(mensaje=message, telefono="5492215551234")
        receipt.socios.add(self.socio)
        return receipt

    def test_el_listado_trae_solo_las_columnas_de_la_tabla(self):
        receipt = self.receipt(1)
        row = self.api.get(reverse("whatsapp-comprobantes")).data[0]
        self.assertEqual({
            "id", "creado_en", "telefono", "nombre_perfil", "persona_nombre", "estado", "estado_display",
            "monto", "fecha_operacion", "numero_operacion", "advertencias", "socios",
        }, set(row))
        self.assertEqual([{"socio_id": self.socio.pk, "nombre": "Ana Paz"}], row["socios"])
        detail = self.api.get(reverse("whatsapp-comprobante-detalle", args=[receipt.pk])).data
        self.assertIn("recibos", detail)
        self.assertIn("observaciones", detail)

    def test_la_cantidad_de_consultas_no_crece_con_los_comprobantes(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.receipt(1)
        with CaptureQueriesContext(connection) as one:
            self.api.get(reverse("whatsapp-comprobantes"))
        for index in range(2, 6):
            self.receipt(index)
        with CaptureQueriesContext(connection) as several:
            response = self.api.get(reverse("whatsapp-comprobantes"))
        self.assertEqual(5, len(response.data))
        self.assertEqual(len(one.captured_queries), len(several.captured_queries))

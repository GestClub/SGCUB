from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from auditoria.models import AccionAuditoriaChoices, EventoAuditoria
from usuarios.testing import authorizer_id

from .cuota_pauses import APPLY_PAUSE_TASK, RESUME_PAUSE_TASK, PausaCuotasInvalidaError, create_pause, pause_preview, resume_pause
from .tasks import apply_pause_task, apply_resume_task
from .models import (
	Beca,
	ConfiguracionFinanciera,
	Cuota,
	EjecucionTareaCuota,
	EstadoCuotaChoices,
	EstadoPausaCuotasChoices,
	ModoPausaCuotasChoices,
	PausaCuotas,
)
from .services import (
	CuotasPausadasError,
	assign_benefit,
	create_cuota,
	create_first_cuota,
	generar_cuotas_mensuales,
	refresh_scholarship_items,
	settlement_imputations,
)
from .tasks import apply_scheduled_surcharges, generate_scheduled_cuotas, run_cuota_generation
from .tests import crear_socio


def crear_pausa(modo, desde, hasta=None, aplicar_beneficios=True):
	return PausaCuotas.objects.create(
		modo=modo, periodo_desde=desde, periodo_hasta=hasta, aplicar_beneficios=aplicar_beneficios, motivo="Verano",
	)


def cuota_de(socio, periodo):
	return Cuota.objects.filter(movimiento__cuenta_corriente__socio=socio, periodo=periodo).first()


def conceptos(cuota):
	return sorted(cuota.items.values_list("concepto", flat=True))


class PauseGenerationTests(TestCase):
	def setUp(self):
		self.jugador = crear_socio("81000001", con_jugador=True)
		self.socio = crear_socio("81000002")

	def test_no_cuota_pause_skips_its_periods(self):
		crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01", "2027-02")

		result = generar_cuotas_mensuales(date(2026, 12, 1), today=date(2026, 12, 1))

		self.assertEqual(result["periodos_pausados"], ["2027-01", "2027-02"])
		self.assertIsNone(cuota_de(self.jugador, "2027-01"))
		self.assertIsNone(cuota_de(self.socio, "2027-02"))
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-03")), ["CuotaDeportiva", "CuotaSocial"])

	def test_social_only_pause_charges_only_the_social_cuota(self):
		crear_pausa(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-01", "2027-02")

		generar_cuotas_mensuales(date(2026, 12, 1), today=date(2026, 12, 1))

		self.assertEqual(conceptos(cuota_de(self.jugador, "2026-12")), ["CuotaDeportiva", "CuotaSocial"])
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-01")), ["CuotaSocial"])
		self.assertEqual(cuota_de(self.jugador, "2027-02").movimiento.monto, Decimal("1000.00"))
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-03")), ["CuotaDeportiva", "CuotaSocial"])

	def test_indefinite_pause_covers_every_later_period(self):
		crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01")

		result = generar_cuotas_mensuales(date(2026, 12, 1), today=date(2026, 12, 1))

		self.assertEqual(len(result["periodos_pausados"]), 11)
		self.assertIsNotNone(cuota_de(self.socio, "2026-12"))

	def test_cancelled_pause_does_not_apply(self):
		pausa = crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01")
		pausa.estado = "Cancelada"
		pausa.save()

		result = generar_cuotas_mensuales(date(2026, 12, 1), today=date(2026, 12, 1))

		self.assertEqual(result["periodos_pausados"], [])
		self.assertIsNotNone(cuota_de(self.socio, "2027-01"))

	def test_scholarships_follow_the_benefits_choice(self):
		Beca.objects.create(socio=self.jugador, porcentaje=Decimal("50"), fecha_aplicacion=date(2026, 12, 1), motivo="Rendimiento")
		crear_pausa(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-01", "2027-01", aplicar_beneficios=True)
		crear_pausa(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-02", "2027-02", aplicar_beneficios=False)

		generar_cuotas_mensuales(date(2026, 12, 1), today=date(2026, 12, 1))

		self.assertEqual(cuota_de(self.jugador, "2027-01").movimiento.monto, Decimal("500.00"))
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-02")), ["CuotaSocial"])
		self.assertEqual(cuota_de(self.jugador, "2027-02").movimiento.monto, Decimal("1000.00"))
		self.assertEqual(cuota_de(self.jugador, "2027-03").movimiento.monto, Decimal("1250.00"))

	def test_manual_cuota_in_a_no_cuota_period_is_refused(self):
		crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01", "2027-01")

		with self.assertRaises(CuotasPausadasError):
			create_cuota(self.socio, "2027-01", today=date(2026, 12, 1))

	def test_first_cuotas_of_a_new_member_skip_paused_periods(self):
		crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2026-12", "2027-01")
		nuevo = crear_socio("81000003")

		primera = create_first_cuota(nuevo, today=date(2026, 12, 5))

		self.assertEqual(primera.periodo, "2027-02")
		self.assertIsNone(cuota_de(nuevo, "2027-01"))

	def test_generation_run_of_a_no_cuota_period_is_not_a_failure(self):
		crear_pausa(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01", "2027-01")

		run_cuota_generation(today=date(2027, 1, 1))

		run = EjecucionTareaCuota.objects.get(periodo="2027-01")
		self.assertTrue(run.exitosa)
		self.assertIn("pausadas", run.resumen)


HOY = date(2026, 12, 5)


class PauseApplicationTests(TestCase):
	def setUp(self):
		self.jugador = crear_socio("82000001", con_jugador=True)
		self.baja_parcial = crear_socio("82000002", con_jugador=True, jugador_inactivo=True)
		self.socio = crear_socio("82000003")
		generar_cuotas_mensuales(HOY, today=HOY)

	def pausar(self, modo, desde="2027-01", cantidad=2, aplicar_beneficios=True, today=HOY):
		return create_pause(modo, desde, cantidad, aplicar_beneficios, "Verano", "Comisión directiva", today=today)

	def reanudar(self, pausa, periodo, today=HOY):
		return resume_pause(pausa.pk, periodo, "Vuelven los entrenamientos", "Comisión directiva", today=today)

	def test_no_cuota_pause_deletes_unpaid_cuotas_and_keeps_paid_ones(self):
		pagada = cuota_de(self.socio, "2027-01")
		Cuota.objects.filter(pk=pagada.pk).update(estado_cuota=EstadoCuotaChoices.PAGA)

		pausa, result = self.pausar(ModoPausaCuotasChoices.SIN_CUOTA)

		self.assertEqual(result["cuotas_eliminadas"], 5)
		self.assertEqual(result["cuotas_sin_cambios"], 1)
		self.assertIsNotNone(cuota_de(self.socio, "2027-01"))
		self.assertIsNone(cuota_de(self.jugador, "2027-02"))
		self.assertIsNotNone(cuota_de(self.jugador, "2027-03"))
		evento = EventoAuditoria.objects.get(accion=AccionAuditoriaChoices.PAUSA_CUOTAS_CREADA)
		self.assertEqual(
			EventoAuditoria.objects.filter(accion=AccionAuditoriaChoices.CUOTA_ELIMINADA, causa=evento).count(), 5,
		)

	def test_social_only_pause_removes_the_sports_cuota(self):
		pausa, result = self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL)

		self.assertEqual(result["cuotas_modificadas"], 2)
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-01")), ["CuotaSocial"])
		self.assertEqual(cuota_de(self.jugador, "2027-02").movimiento.monto, Decimal("1000.00"))
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-03")), ["CuotaDeportiva", "CuotaSocial"])

	def test_resume_keeps_each_member_state(self):
		pausa, _ = self.pausar(ModoPausaCuotasChoices.SIN_CUOTA, cantidad=None)

		self.reanudar(pausa, "2027-02")

		pausa.refresh_from_db()
		self.assertEqual(pausa.periodo_hasta, "2027-01")
		self.assertIsNone(cuota_de(self.jugador, "2027-01"))
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-02")), ["CuotaDeportiva", "CuotaSocial"])
		self.assertEqual(conceptos(cuota_de(self.baja_parcial, "2027-02")), ["CuotaSocial"])
		self.assertEqual(conceptos(cuota_de(self.socio, "2027-05")), ["CuotaSocial"])

	def test_resume_before_the_start_cancels_the_pause(self):
		pausa, _ = self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL)

		self.reanudar(pausa, "2027-01")

		pausa.refresh_from_db()
		self.assertEqual(pausa.estado, EstadoPausaCuotasChoices.CANCELADA)
		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-01")), ["CuotaDeportiva", "CuotaSocial"])
		self.assertEqual(conceptos(cuota_de(self.baja_parcial, "2027-01")), ["CuotaSocial"])
		self.assertEqual(cuota_de(self.jugador, "2027-02").movimiento.monto, Decimal("2500.00"))

	def test_stopped_benefits_come_back_on_resume(self):
		Beca.objects.create(socio=self.jugador, porcentaje=Decimal("50"), fecha_aplicacion=date(2026, 12, 1), motivo="Rendimiento")
		enero = cuota_de(self.jugador, "2027-01")
		refresh_scholarship_items(enero.movimiento.cuenta_corriente, "Beca")
		assign_benefit(enero.pk, "Descuento", "MontoFijo", Decimal("100.00"), date(2027, 1, 1), "Hermanos", authorized_by="Presidente")

		pausa, _ = self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, aplicar_beneficios=False)

		self.assertEqual(conceptos(cuota_de(self.jugador, "2027-01")), ["CuotaSocial"])
		self.assertEqual(cuota_de(self.jugador, "2027-01").movimiento.monto, Decimal("1000.00"))

		self.reanudar(pausa, "2027-01")

		enero = cuota_de(self.jugador, "2027-01")
		self.assertEqual(conceptos(enero), ["Beca", "CuotaDeportiva", "CuotaSocial", "DescuentoUnico"])
		self.assertEqual(enero.movimiento.monto, Decimal("1150.00"))

	def test_kept_scholarship_is_recalculated_on_the_social_cuota(self):
		Beca.objects.create(socio=self.jugador, porcentaje=Decimal("50"), fecha_aplicacion=date(2026, 12, 1), motivo="Rendimiento")
		refresh_scholarship_items(cuota_de(self.jugador, "2027-01").movimiento.cuenta_corriente, "Beca")

		self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, aplicar_beneficios=True)

		self.assertEqual(cuota_de(self.jugador, "2027-01").movimiento.monto, Decimal("500.00"))

	def test_discount_larger_than_the_social_cuota_settles_it(self):
		enero = cuota_de(self.jugador, "2027-01")
		assign_benefit(enero.pk, "Descuento", "MontoFijo", Decimal("1500.00"), date(2027, 1, 1), "Hermanos", authorized_by="Presidente")

		pausa, result = self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, aplicar_beneficios=True)

		enero = cuota_de(self.jugador, "2027-01")
		self.assertEqual(result["cuotas_saldadas"], 1)
		self.assertEqual(enero.movimiento.monto, Decimal("0.00"))
		self.assertEqual(enero.estado_cuota, EstadoCuotaChoices.PAGA)
		self.assertEqual(list(enero.items.filter(concepto="DescuentoUnico").values_list("monto", flat=True)), [Decimal("1000.00")])
		self.assertTrue(settlement_imputations(enero).exists())

		self.reanudar(pausa, "2027-01")

		enero = cuota_de(self.jugador, "2027-01")
		self.assertEqual(enero.movimiento.monto, Decimal("1000.00"))
		self.assertEqual(enero.estado_cuota, EstadoCuotaChoices.EN_FECHA)
		self.assertEqual(list(enero.items.filter(concepto="DescuentoUnico").values_list("monto", flat=True)), [Decimal("1500.00")])
		self.assertFalse(settlement_imputations(enero).exists())

	def test_current_period_only_until_its_first_due_date(self):
		self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, desde="2026-12", cantidad=1, today=date(2026, 12, 10))

		with self.assertRaises(PausaCuotasInvalidaError):
			self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, desde="2027-01", cantidad=1, today=date(2027, 1, 11))

	def test_overlapping_pauses_are_refused(self):
		self.pausar(ModoPausaCuotasChoices.SOLO_SOCIAL, desde="2027-02", cantidad=None)

		with self.assertRaises(PausaCuotasInvalidaError):
			self.pausar(ModoPausaCuotasChoices.SIN_CUOTA, desde="2027-01", cantidad=3)

	def test_preview_counts_what_would_change(self):
		Cuota.objects.filter(pk=cuota_de(self.jugador, "2027-01").pk).update(estado_cuota=EstadoCuotaChoices.PAGA)

		preview = pause_preview(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-01", 2, True, today=HOY)

		self.assertEqual(preview["periodo_hasta"], "2027-02")
		self.assertEqual(preview["cuotas_modificadas"], 1)
		self.assertEqual(preview["cuotas_sin_cambios"], 1)
		self.assertFalse(PausaCuotas.objects.exists())


class PauseEndpointTests(APITestCase):
	def setUp(self):
		self.client.force_authenticate(user=get_user_model().objects.create_user(username="tesorero"))
		self.jugador = crear_socio("83000001", con_jugador=True)
		generar_cuotas_mensuales(HOY, today=HOY)

	def datos(self, **cambios):
		return {
			"modo": ModoPausaCuotasChoices.SOLO_SOCIAL,
			"periodo_desde": "2027-01",
			"cantidad_periodos": 2,
			"aplicar_beneficios": True,
			"motivo": "Verano",
			"autorizado_por": authorizer_id("Ana Tesorera"),
			**cambios,
		}

	def test_preview_create_list_and_resume(self):
		preview = self.client.post(reverse("cuota-pausa-vista-previa"), self.datos(), format="json")
		self.assertEqual(preview.status_code, 200, preview.data)
		self.assertEqual(preview.data["cuotas_modificadas"], 2)

		with mock.patch("finanzas.cuota_pauses.async_task") as async_mock:
			with self.captureOnCommitCallbacks(execute=True):
				created = self.client.post(reverse("cuota-pausa-list"), self.datos(), format="json")
		self.assertEqual(created.status_code, 202, created.data)
		self.assertTrue(created.data["en_proceso"])
		self.assertEqual(created.data["pausa"]["periodo_hasta"], "2027-02")
		self.assertEqual(created.data["pausa"]["autorizado_por"], "Ana Tesorera")
		async_mock.assert_called_once()
		self.assertEqual(async_mock.call_args.args[0], APPLY_PAUSE_TASK)

		apply_result = apply_pause_task(*async_mock.call_args.args[1:])
		self.assertEqual(apply_result["cuotas_modificadas"], 2)

		listed = self.client.get(reverse("cuota-pausa-list"))
		self.assertFalse(listed.data["en_proceso"])
		self.assertEqual([pause["pausa_cuotas_id"] for pause in listed.data["pausas"]], [created.data["pausa"]["pausa_cuotas_id"]])
		self.assertIn("primer_periodo", listed.data)

		with mock.patch("finanzas.cuota_pauses.async_task") as async_mock:
			with self.captureOnCommitCallbacks(execute=True):
				resumed = self.client.post(
					reverse("cuota-pausa-reanudar", args=[created.data["pausa"]["pausa_cuotas_id"]]),
					{"periodo": "2027-01", "motivo": "Se suspende", "autorizado_por": authorizer_id("Ana Tesorera")},
					format="json",
				)
		self.assertEqual(resumed.status_code, 202, resumed.data)
		self.assertTrue(resumed.data["en_proceso"])
		self.assertEqual(resumed.data["pausa"]["estado"], EstadoPausaCuotasChoices.CANCELADA)
		async_mock.assert_called_once()
		self.assertEqual(async_mock.call_args.args[0], RESUME_PAUSE_TASK)

		apply_resume_task(*async_mock.call_args.args[1:])
		self.assertEqual(self.client.get(reverse("cuota-pausa-list")).data["pausas"], [])

	def test_invalid_period_is_rejected(self):
		response = self.client.post(reverse("cuota-pausa-list"), self.datos(periodo_desde="2027-13"), format="json")

		self.assertEqual(response.status_code, 400)
		self.assertIn("periodo_desde", response.data)

	def test_past_period_is_rejected(self):
		response = self.client.post(reverse("cuota-pausa-list"), self.datos(periodo_desde="2020-01"), format="json")

		self.assertEqual(response.status_code, 400)
		self.assertIn("detail", response.data)


class PauseScheduledTasksTests(TestCase):
	def setUp(self):
		configuracion = ConfiguracionFinanciera.load()
		configuracion.valor_recargo_1 = Decimal("200.00")
		configuracion.save()
		self.jugador = crear_socio("84000001", con_jugador=True)
		self.socio = crear_socio("84000002")
		generate_scheduled_cuotas(today=date(2026, 12, 1))

	def run_month(self, year, month):
		generate_scheduled_cuotas(today=date(year, month, 1))
		apply_scheduled_surcharges(today=date(year, month, 11))

	def test_social_only_months_are_generated_and_surcharged_on_the_social_cuota(self):
		create_pause(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-01", 2, True, "Verano", "Comisión directiva", today=date(2026, 12, 20))

		for month in (1, 2, 3):
			self.run_month(2027, month)

		for periodo in ("2027-01", "2027-02"):
			cuota = cuota_de(self.jugador, periodo)
			self.assertEqual(conceptos(cuota), ["CuotaSocial", "Mora"])
			self.assertEqual(cuota.movimiento.monto, Decimal("1200.00"))
			self.assertIn(cuota.estado_cuota, (EstadoCuotaChoices.VENCIDA_1, EstadoCuotaChoices.VENCIDA_2))
		marzo = cuota_de(self.jugador, "2027-03")
		self.assertEqual(conceptos(marzo), ["CuotaDeportiva", "CuotaSocial", "Mora"])
		self.assertEqual(marzo.movimiento.monto, Decimal("2700.00"))
		periodos = list(Cuota.objects.filter(movimiento__cuenta_corriente__socio=self.jugador).values_list("periodo", flat=True))
		self.assertEqual(len(periodos), len(set(periodos)))

	def test_no_cuota_months_have_no_cuotas_nor_surcharges(self):
		create_pause(ModoPausaCuotasChoices.SIN_CUOTA, "2027-01", 2, False, "Verano", "Comisión directiva", today=date(2026, 12, 20))

		for month in (1, 2, 3):
			self.run_month(2027, month)

		self.assertIsNone(cuota_de(self.jugador, "2027-01"))
		self.assertIsNone(cuota_de(self.socio, "2027-02"))
		self.assertTrue(EjecucionTareaCuota.objects.get(periodo="2027-02", tipo="Generacion").exitosa)
		self.assertEqual(conceptos(cuota_de(self.socio, "2027-03")), ["CuotaSocial", "Mora"])

	def test_settled_cuota_gets_no_surcharge(self):
		enero = cuota_de(self.jugador, "2027-01")
		assign_benefit(enero.pk, "Descuento", "MontoFijo", Decimal("1500.00"), date(2027, 1, 1), "Hermanos", authorized_by="Presidente")
		create_pause(ModoPausaCuotasChoices.SOLO_SOCIAL, "2027-01", 2, True, "Verano", "Comisión directiva", today=date(2026, 12, 20))

		self.run_month(2027, 1)

		enero = cuota_de(self.jugador, "2027-01")
		self.assertEqual(enero.estado_cuota, EstadoCuotaChoices.PAGA)
		self.assertNotIn("Mora", conceptos(enero))

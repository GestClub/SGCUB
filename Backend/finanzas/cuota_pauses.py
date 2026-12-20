from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django_q.tasks import async_task

from auditoria.models import AccionAuditoriaChoices as Accion
from auditoria.services import audit_context

from .audit import pause_entity, record_transaction
from .generators import PERIOD_FORMAT, GeneradorItemsCuota
from .models import (
    ConceptoItemChoices,
    ConfiguracionFinanciera,
    Cuota,
    EstadoCuotaChoices,
    EstadoItemCuotaChoices,
    EstadoPausaCuotasChoices,
    ItemCuota,
    ModoPausaCuotasChoices,
    PausaCuotas,
)
from .services import (
    _refresh_cuota_after_items_change,
    active_imputations,
    annul_item,
    authorizer_name,
    delete_cuota,
    due_date,
    generar_cuotas_mensuales,
    generation_periods,
    is_linked_scholarship,
    lock_cuota,
    net_amount,
    notificar_modificacion_cuota_evento,
    parse_period,
)


class PausaCuotasInvalidaError(Exception):
    pass


SOCIAL_ONLY_REASON = "Pausa de cuotas: se cobra solo la cuota social"
RESUME_REASON = "Reanudación del cobro normal de cuotas"
ADJUSTED_DISCOUNT_SUFFIX = " (ajustado por pausa de cuotas)"
BENEFIT_CONCEPTS = (ConceptoItemChoices.BECA, ConceptoItemChoices.DESCUENTO_UNICO)
APPLY_PAUSE_TASK = "finanzas.tasks.apply_pause_task"
RESUME_PAUSE_TASK = "finanzas.tasks.apply_resume_task"


def period_of(value):
    return parse_period(value).strftime(PERIOD_FORMAT)


def previous_period(period):
    return (parse_period(period) - timedelta(days=1)).replace(day=1).strftime(PERIOD_FORMAT)


def last_period(first_period, count):
    return generation_periods(parse_period(first_period), months=count)[-1]


def first_pausable_period(today=None):
    """The current period can still be paused up to its first due date; after it, the next one."""
    today = today or timezone.localdate()
    current, following = generation_periods(today, months=2)
    first_due_day = ConfiguracionFinanciera.load(current).dia_vencimiento_1
    return current if today <= due_date(today.replace(day=1), first_due_day) else following


def validate_start(period, today=None):
    first = first_pausable_period(today)
    if period < first:
        raise PausaCuotasInvalidaError(
            f"El primer período que se puede modificar es {first}: el período actual solo se puede incluir "
            "hasta su primer vencimiento."
        )


def pause_terms(pause):
    mode = "Solo cuota social" if pause.modo == ModoPausaCuotasChoices.SOLO_SOCIAL else "Sin cuota"
    span = f"desde {pause.periodo_desde} hasta {pause.periodo_hasta}" if pause.periodo_hasta else f"desde {pause.periodo_desde}, sin fecha de fin"
    benefits = ""
    if pause.modo == ModoPausaCuotasChoices.SOLO_SOCIAL:
        benefits = ", con becas y descuentos" if pause.aplicar_beneficios else ", sin becas ni descuentos"
    return f"{mode} {span}{benefits}"


def cuotas_between(first_period, last=None):
    cuotas = Cuota.objects.filter(movimiento__isnull=False, periodo__gte=first_period)
    if last is not None:
        cuotas = cuotas.filter(periodo__lte=last)
    return cuotas.order_by("periodo", "pk")


def paid_or_imputed_ids(cuota_ids):
    """Cuotas the pause never touches: paid, or with payments applied."""
    cuota_ids = set(cuota_ids)
    paid = set(Cuota.objects.filter(pk__in=cuota_ids, estado_cuota=EstadoCuotaChoices.PAGA).values_list("pk", flat=True))
    imputed = active_imputations().filter(
        Q(movimiento_destino__cuota__in=cuota_ids) | Q(movimiento_origen__cuota__in=cuota_ids)
    ).values_list("movimiento_destino__cuota", "movimiento_origen__cuota")
    return paid | {cuota_id for pair in imputed for cuota_id in pair if cuota_id in cuota_ids}


def paid_with_money_ids(cuota_ids):
    """On resume, a cuota the pause settled with a benefit is restored; one paid with money is not."""
    paid = set(
        Cuota.objects.filter(pk__in=cuota_ids, estado_cuota=EstadoCuotaChoices.PAGA, movimiento__monto__gt=0)
        .values_list("pk", flat=True)
    )
    with_payments = set(
        active_imputations().filter(movimiento_destino__cuota__in=cuota_ids, monto_aplicado__gt=0)
        .values_list("movimiento_destino__cuota", flat=True)
    )
    return paid | with_payments


def split_cuotas(cuotas, protected_ids):
    cuota_ids = [cuota.pk for cuota in cuotas]
    protected = protected_ids(cuota_ids)
    return [cuota for cuota in cuotas if cuota.pk not in protected], len(protected)


def changes_with_social_only(items, apply_benefits):
    concepts = {item.concepto for item in items}
    return ConceptoItemChoices.CUOTA_DEPORTIVA in concepts or (not apply_benefits and bool(concepts & set(BENEFIT_CONCEPTS)))


def validate_mode(mode):
    if mode not in ModoPausaCuotasChoices.values:
        raise PausaCuotasInvalidaError("Elegí si se cobra solo la cuota social o no se cobra la cuota.")


def pause_range(first_period, count, today=None):
    validate_start(first_period, today)
    if count is not None and count < 1:
        raise PausaCuotasInvalidaError("La cantidad de períodos debe ser al menos 1.")
    last = None if count is None else last_period(first_period, count)
    if PausaCuotas.overlapping(first_period, last).exists():
        raise PausaCuotasInvalidaError("Ya hay una pausa de cuotas en alguno de esos períodos.")
    return last


def pause_preview(mode, first_period, count=None, apply_benefits=True, today=None):
    validate_mode(mode)
    first_period = period_of(first_period)
    last = pause_range(first_period, count, today)
    cuotas = list(cuotas_between(first_period, last).prefetch_related("items"))
    unprotected, untouched = split_cuotas(cuotas, paid_or_imputed_ids)
    preview = {"periodo_desde": first_period, "periodo_hasta": last, "cuotas_sin_cambios": untouched}
    if mode == ModoPausaCuotasChoices.SIN_CUOTA:
        return {**preview, "cuotas_eliminadas": len(unprotected), "cuotas_modificadas": 0}
    changed = [cuota for cuota in unprotected if changes_with_social_only(cuota.items.all(), apply_benefits)]
    return {**preview, "cuotas_eliminadas": 0, "cuotas_modificadas": len(changed)}


def suspend_item(pause, item, user):
    annul_item(item, SOCIAL_ONLY_REASON, user=user)
    pause.items_suspendidos.add(item)


def cap_discounts(pause, cuota, user):
    """A fixed discount larger than the social cuota is cut to what settles it: the cuota is never negative."""
    items = list(cuota.items.all())
    excess = -net_amount([item for item in items if not is_linked_scholarship(item)])
    discounts = sorted(
        (item for item in items if item.concepto == ConceptoItemChoices.DESCUENTO_UNICO), key=lambda item: -item.pk,
    )
    for item in discounts:
        if excess <= 0:
            break
        kept = item.monto - min(item.monto, excess)
        suspend_item(pause, item, user)
        if kept > 0:
            ItemCuota.objects.create(
                cuota=cuota,
                concepto=ConceptoItemChoices.DESCUENTO_UNICO,
                es_descuento=True,
                fecha_aplicacion=item.fecha_aplicacion,
                monto=kept,
                motivo=f"{item.motivo}{ADJUSTED_DISCOUNT_SUFFIX}"[:200],
                autorizado_por=item.autorizado_por,
                pausa_cuotas=pause,
            )
        excess -= item.monto - kept


def charge_social_only(pause, cuota, user):
    changed = False
    for item in list(cuota.items.all()):
        if item.concepto == ConceptoItemChoices.CUOTA_DEPORTIVA:
            annul_item(item, SOCIAL_ONLY_REASON, user=user)
            changed = True
        elif item.concepto == ConceptoItemChoices.DESCUENTO_UNICO and not pause.aplicar_beneficios:
            suspend_item(pause, item, user)
            changed = True
        elif item.concepto == ConceptoItemChoices.BECA and not pause.aplicar_beneficios:
            changed = True
    if not changed:
        return False
    if pause.aplicar_beneficios:
        cap_discounts(pause, cuota, user)
    _refresh_cuota_after_items_change(cuota, cuota.movimiento.cuenta_corriente.socio_id, SOCIAL_ONLY_REASON, user)
    return True


def apply_pause(pause, user=None, today=None):
    today = today or timezone.localdate()
    current = today.strftime(PERIOD_FORMAT)
    cuotas, untouched = split_cuotas(list(cuotas_between(pause.periodo_desde, pause.periodo_hasta)), paid_or_imputed_ids)
    result = {"cuotas_eliminadas": 0, "cuotas_modificadas": 0, "cuotas_saldadas": 0, "cuotas_sin_cambios": untouched}
    for cuota in cuotas:
        cuota = lock_cuota(cuota.pk)
        if pause.modo == ModoPausaCuotasChoices.SIN_CUOTA:
            delete_cuota(cuota, user)
            result["cuotas_eliminadas"] += 1
            continue
        if not charge_social_only(pause, cuota, user):
            continue
        result["cuotas_modificadas"] += 1
        if cuota.estado_cuota == EstadoCuotaChoices.PAGA:
            result["cuotas_saldadas"] += 1
        if cuota.periodo == current:
            transaction.on_commit(lambda cuota=cuota: notificar_modificacion_cuota_evento(cuota, SOCIAL_ONLY_REASON))
    return result


def _ensure_idle_pause():
    if PausaCuotas.objects.filter(en_proceso=True).exists():
        raise PausaCuotasInvalidaError("Ya hay una pausa o reanudación de cuotas en curso.")


def _create_pause_record(mode, first_period, count, apply_benefits, reason, authorized_by, user, today, in_progress):
    _ensure_idle_pause()
    validate_mode(mode)
    first_period = period_of(first_period)
    last = pause_range(first_period, count, today)
    pause = PausaCuotas.objects.create(
        modo=mode,
        periodo_desde=first_period,
        periodo_hasta=last,
        aplicar_beneficios=bool(apply_benefits) and mode == ModoPausaCuotasChoices.SOLO_SOCIAL,
        motivo=reason[:200],
        autorizado_por=authorizer_name(authorized_by),
        usuario=user,
        en_proceso=in_progress,
    )
    event = record_transaction(
        Accion.PAUSA_CUOTAS_CREADA,
        pause_terms(pause),
        user,
        authorized_by,
        reason=reason,
        entity=pause_entity(pause),
        detail={"pausa_cuotas_id": pause.pk, "modo": pause.modo, "desde": pause.periodo_desde, "hasta": pause.periodo_hasta},
    )
    return pause, event


@transaction.atomic
def create_pause(mode, first_period, count, apply_benefits, reason, authorized_by, user=None, today=None):
    pause, event = _create_pause_record(
        mode, first_period, count, apply_benefits, reason, authorized_by, user, today, in_progress=False,
    )
    with audit_context(cause=event):
        result = apply_pause(pause, user, today)
    return pause, result


@transaction.atomic
def start_pause_async(mode, first_period, count, apply_benefits, reason, authorized_by, user=None, today=None):
    pause, event = _create_pause_record(
        mode, first_period, count, apply_benefits, reason, authorized_by, user, today, in_progress=True,
    )
    user_id = user.pk if user else None
    transaction.on_commit(lambda: async_task(APPLY_PAUSE_TASK, pause.pk, event.pk, user_id))
    return pause


def restore_item(item):
    item.estado = EstadoItemCuotaChoices.VIGENTE
    item.fecha_anulacion = None
    item.motivo_anulacion = ""
    item.anulado_por = ""
    item.usuario_anulacion = None
    item.save(update_fields=["estado", "fecha_anulacion", "motivo_anulacion", "anulado_por", "usuario_anulacion"])


def add_sports_item(cuota, socio):
    if cuota.items.filter(concepto=ConceptoItemChoices.CUOTA_DEPORTIVA).exists():
        return
    period_start = parse_period(cuota.periodo)
    generated = GeneradorItemsCuota(socio, period_start, ConfiguracionFinanciera.load(cuota.periodo)).build_items()
    sports = next((item for item in generated if item.concepto == ConceptoItemChoices.CUOTA_DEPORTIVA), None)
    if sports is not None:
        sports.cuota = cuota
        sports.save()


def restore_cuota(pause, cuota, user):
    socio = cuota.movimiento.cuenta_corriente.socio
    for item in ItemCuota.objects.filter(cuota=cuota, pausa_cuotas=pause):
        annul_item(item, RESUME_REASON, user=user)
    add_sports_item(cuota, socio)
    for item in ItemCuota.all_objects.filter(pausas_que_lo_suspendieron=pause, cuota=cuota, estado=EstadoItemCuotaChoices.ANULADO):
        restore_item(item)
    _refresh_cuota_after_items_change(cuota, socio.pk, RESUME_REASON, user)


def restore_periods(pause, first_period, last, user=None, today=None):
    cuotas, untouched = split_cuotas(list(cuotas_between(first_period, last)), paid_with_money_ids)
    restored = 0
    if pause.modo == ModoPausaCuotasChoices.SOLO_SOCIAL:
        for cuota in cuotas:
            restore_cuota(pause, lock_cuota(cuota.pk), user)
            restored += 1
    generated = generar_cuotas_mensuales(today, today=today, user=user)
    return {"cuotas_restablecidas": restored, "cuotas_creadas": generated["cuotas_creadas"], "cuotas_sin_cambios": untouched}


def lock_pause(pause_id):
    return PausaCuotas.objects.select_for_update().get(pk=pause_id)


def _resume_pause_record(pause_id, resume_period, reason, authorized_by, user, today, in_progress):
    today = today or timezone.localdate()
    _ensure_idle_pause()
    pause = lock_pause(pause_id)
    if pause.estado != EstadoPausaCuotasChoices.VIGENTE:
        raise PausaCuotasInvalidaError("La pausa ya fue cancelada.")
    resume_period = period_of(resume_period)
    validate_start(resume_period, today)
    previous_last = pause.periodo_hasta
    if previous_last is not None and resume_period > previous_last:
        raise PausaCuotasInvalidaError(f"La pausa ya termina en {previous_last}: el cobro normal vuelve solo después.")
    if resume_period <= pause.periodo_desde:
        pause.estado = EstadoPausaCuotasChoices.CANCELADA
    else:
        pause.periodo_hasta = previous_period(resume_period)
    pause.en_proceso = in_progress
    pause.fecha_reanudacion = timezone.now()
    pause.motivo_reanudacion = reason[:200]
    pause.reanudado_por = authorizer_name(authorized_by)
    pause.usuario_reanudacion = user
    pause.save()
    event = record_transaction(
        Accion.PAUSA_CUOTAS_REANUDADA,
        f"Cobro normal de cuotas desde {resume_period}",
        user,
        authorized_by,
        reason=reason,
        entity=pause_entity(pause),
        detail={"pausa_cuotas_id": pause.pk, "desde": resume_period, "hasta_anterior": previous_last},
    )
    return pause, resume_period, previous_last, event, today


@transaction.atomic
def resume_pause(pause_id, resume_period, reason, authorized_by, user=None, today=None):
    """Charging goes back to normal from `resume_period` on; earlier periods of the pause stay as they were."""
    pause, resume_period, previous_last, event, today = _resume_pause_record(
        pause_id, resume_period, reason, authorized_by, user, today, in_progress=False,
    )
    with audit_context(cause=event):
        result = restore_periods(pause, resume_period, previous_last, user, today)
    return pause, result


@transaction.atomic
def start_resume_async(pause_id, resume_period, reason, authorized_by, user=None, today=None):
    pause, resume_period, previous_last, event, _ = _resume_pause_record(
        pause_id, resume_period, reason, authorized_by, user, today, in_progress=True,
    )
    user_id = user.pk if user else None
    transaction.on_commit(
        lambda: async_task(RESUME_PAUSE_TASK, pause.pk, resume_period, previous_last, event.pk, user_id),
    )
    return pause


def pause_status(pause, today=None):
    current = (today or timezone.localdate()).strftime(PERIOD_FORMAT)
    if pause.estado == EstadoPausaCuotasChoices.CANCELADA:
        return "Cancelada"
    if pause.periodo_hasta is not None and pause.periodo_hasta < current:
        return "Finalizada"
    return "Programada" if pause.periodo_desde > current else "Activa"

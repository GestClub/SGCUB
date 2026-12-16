from decimal import Decimal

from django.utils import timezone

from documental.services import (
    FALTANTE,
    PERFIL_JUGADOR,
    POR_VENCER,
    VENCIDO,
    VIGENTE,
    build_padron_documental,
    person_situation,
)
from finanzas.models import OVERDUE_CUOTA_STATES, Cuota, EstadoCuotaChoices
from finanzas.services import pending_amounts
from padron.models import Socio
from padron.reports import (
    MEMBERS,
    PARTIAL_LEAVE,
    PLAYERS,
    TEACHER_MEMBERS,
    ReportFilterError,
    _age,
    _categories,
    _ids,
    _in_leagues,
    _within_ages,
    category_matches,
    report_rows,
)

from .models import TipoAviso

MEMBERS_ENTITY = "socios"
PLAYERS_ENTITY = "jugadores"
ALL_ENTITIES = "todos"
ENTITY_ROLES = {
    MEMBERS_ENTITY: {MEMBERS, PARTIAL_LEAVE, TEACHER_MEMBERS},
    PLAYERS_ENTITY: {PLAYERS},
}
ENTITY_LABELS = {PLAYERS: "Jugador"}
MEMBER_LABEL = "Socio"

UP_TO_DATE = "al_dia"
UPCOMING = "por_vencer"
OVERDUE = "vencido"
FINANCIAL_LABELS = {UP_TO_DATE: "Al día", UPCOMING: "Con cuotas por vencer", OVERDUE: "Con cuotas vencidas"}

DOCUMENT_LABELS = {"al_dia": "Al día", "por_vencer": "Por vencer", "inhabilitada": "Inhabilitada"}
DOCUMENT_STATES_BY_NOTICE = {
    TipoAviso.DOCUMENTACION_PENDIENTE: {VENCIDO, FALTANTE, POR_VENCER},
    TipoAviso.DOCUMENTACION_POR_VENCER: {POR_VENCER},
    TipoAviso.DOCUMENTACION_VENCIDA: {VENCIDO},
}
DOCUMENT_STATE_LABELS = {VENCIDO: "Vencido", FALTANTE: "Sin presentar", POR_VENCER: "Por vencer", VIGENTE: "Vigente"}


def _choice(params, name, allowed):
    values = {value for value in params.get(name, "").split(",") if value}
    invalid = values - set(allowed)
    if invalid:
        raise ReportFilterError(f"Valor inválido para {name}: {', '.join(sorted(invalid))}.")
    return values


def parse_recipient_filters(params):
    usage = params.get("uso", "")
    if usage not in TipoAviso.values:
        raise ReportFilterError("Elegí un aviso válido.")
    entity = params.get("entidad") or ALL_ENTITIES
    if entity not in (MEMBERS_ENTITY, PLAYERS_ENTITY, ALL_ENTITIES):
        raise ReportFilterError("La entidad debe ser socios, jugadores o todos.")
    filters = {
        "usage": usage,
        "entity": entity,
        "category": _categories({"category": params.get("categoria", "")}),
        "league": _ids(params, "liga"),
        "age_min": _age(params, "edad_min"),
        "age_max": _age(params, "edad_max"),
        "financial": _choice(params, "financiero", FINANCIAL_LABELS),
        "documentation": _choice(params, "documental", DOCUMENT_LABELS),
        "period": params.get("periodo", "").strip(),
    }
    if filters["age_min"] is not None and filters["age_max"] is not None and filters["age_min"] > filters["age_max"]:
        raise ReportFilterError("La edad mínima no puede ser mayor que la máxima.")
    return filters


def unpaid_cuotas_by_socio():
    cuotas = list(
        Cuota.objects.exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .select_related("movimiento__cuenta_corriente")
        .prefetch_related("items")
        .order_by("periodo", "cuota_id")
    )
    pending = pending_amounts(cuotas)
    by_socio = {}
    for cuota in cuotas:
        if pending[cuota.pk] > 0:
            by_socio.setdefault(cuota.movimiento.cuenta_corriente.socio_id, []).append((cuota, pending[cuota.pk]))
    return by_socio


def financial_summary(unpaid):
    overdue = [(cuota, amount) for cuota, amount in unpaid if cuota.estado_cuota in OVERDUE_CUOTA_STATES]
    state = OVERDUE if overdue else (UPCOMING if unpaid else UP_TO_DATE)
    return {
        "state": state,
        "overdue_count": len(overdue),
        "overdue_amount": sum((amount for _, amount in overdue), Decimal("0.00")),
    }


def player_documentation():
    return {
        persona["persona_id"]: persona
        for persona in build_padron_documental()["personas"]
        if persona["perfil"] == PERFIL_JUGADOR
    }


def base_row(row, socio_id, financial, situation):
    return {
        "socio_id": socio_id,
        "persona_id": row["persona_id"],
        "nombre": f"{row['first_name']} {row['last_name']}".strip(),
        "dni": row["dni"],
        "entidad": ENTITY_LABELS.get(row["role"], MEMBER_LABEL),
        "categorias": [category["name"] for category in row["categories"]],
        "ligas": [league["name"] for league in row["leagues"] or []],
        "edad": row["age"],
        "estado_financiero": financial["state"],
        "estado_financiero_display": FINANCIAL_LABELS[financial["state"]],
        "estado_documental": situation,
        "estado_documental_display": DOCUMENT_LABELS.get(situation, "No corresponde"),
        "ficha_url": row["profile_url"],
    }


def matches_filters(row, filters, financial, situation):
    return (
        (filters["entity"] == ALL_ENTITIES or row["role"] in ENTITY_ROLES[filters["entity"]])
        and category_matches(row["categories"], filters["category"])
        and _in_leagues(row["leagues"], filters["league"])
        and _within_ages(row["age"], filters["age_min"], filters["age_max"])
        and (not filters["financial"] or financial["state"] in filters["financial"])
        and (not filters["documentation"] or situation in filters["documentation"])
    )


def document_rows(documentation, states):
    return [
        {
            "tipo": document["tipo_documento_nombre"],
            "estado": document["estado"],
            "estado_display": DOCUMENT_STATE_LABELS[document["estado"]],
            "vencimiento": document["fecha_vencimiento"],
        }
        for document in (documentation or {}).get("documentos", [])
        if document["estado"] in states
    ]


def due_reminder_rows(row, unpaid, filters, today):
    return [
        {
            **row,
            "cuota_id": cuota.pk,
            "periodo": cuota.periodo,
            "vencimiento": cuota.fecha_venc1,
            "pendiente": str(amount),
        }
        for cuota, amount in unpaid
        if cuota.fecha_venc1 and cuota.fecha_venc1 >= today
    ]


def notice_rows(usage, row, unpaid, financial, documentation, filters, today):
    if usage == TipoAviso.RECORDATORIO_CUOTA:
        return due_reminder_rows(row, unpaid, filters, today)
    if usage in (TipoAviso.CUOTAS_VENCIDAS, TipoAviso.DEUDA):
        if financial["state"] != OVERDUE:
            return []
        return [{**row, "cuotas_vencidas": financial["overdue_count"], "monto_vencido": str(financial["overdue_amount"])}]
    if usage in DOCUMENT_STATES_BY_NOTICE:
        documents = document_rows(documentation, DOCUMENT_STATES_BY_NOTICE[usage])
        return [{**row, "documentos": documents}] if documents else []
    return [row]


def notice_recipients(filters, today=None):
    today = today or timezone.localdate()
    socio_ids = dict(Socio.objects.values_list("persona_id", "socio_id"))
    unpaid_by_socio = unpaid_cuotas_by_socio()
    documentation_by_persona = player_documentation()
    rows = []
    for report_row in report_rows(today):
        socio_id = socio_ids.get(report_row["persona_id"])
        if not report_row["active"] or socio_id is None or report_row["role"] not in ENTITY_ROLES[MEMBERS_ENTITY] | ENTITY_ROLES[PLAYERS_ENTITY]:
            continue
        unpaid = unpaid_by_socio.get(socio_id, [])
        financial = financial_summary(unpaid)
        documentation = documentation_by_persona.get(report_row["persona_id"])
        situation = person_situation(documentation) if documentation else None
        if not matches_filters(report_row, filters, financial, situation):
            continue
        row = base_row(report_row, socio_id, financial, situation)
        rows += notice_rows(filters["usage"], row, unpaid, financial, documentation, filters, today)
    return rows

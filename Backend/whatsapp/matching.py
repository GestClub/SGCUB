import re
from decimal import Decimal

from documental.services import normalize_text
from finanzas.models import Cuota, EstadoCuotaChoices
from finanzas.services import on_time_pending, pending_amounts
from padron.models import Persona, Socio, VinculoFamiliar

from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia
from .phones import phone_key

OWN_PHONE_SCORE = 60
FAMILY_PHONE_SCORE = 50
PREVIOUS_PAYMENT_SCORE = 50
OWN_DOCUMENT_SCORE = 40
FAMILY_DOCUMENT_SCORE = 30
PAYER_NAME_SCORE = 20
OBSERVATION_DOCUMENT_SCORE = 45
OBSERVATION_NAME_SCORE = 40
WORD = re.compile(r"\w+")
DOCUMENT_IN_TEXT = re.compile(r"(?<!\d)(\d{1,2}\.?\d{3}\.?\d{3})(?!\d)")
MAX_SUGGESTIONS = 5


class Suggestions:
    def __init__(self):
        self.items = {}

    def add(self, socio_id, score, reason, by_phone=False, by_name=False):
        if not socio_id:
            return
        item = self.items.setdefault(socio_id, {"score": 0, "reasons": [], "by_phone": False, "by_name": False})
        item["by_phone"] = item["by_phone"] or by_phone
        item["by_name"] = item["by_name"] or by_name
        if reason not in item["reasons"]:
            item["score"] += score
            item["reasons"].append(reason)


def personas_with_phone(phone):
    key = phone_key(phone)
    if not key:
        return []
    candidates = Persona.objects.exclude(telefono="").values_list("persona_id", "telefono")
    ids = [persona_id for persona_id, telefono in candidates.iterator() if phone_key(telefono) == key]
    return list(Persona.objects.filter(pk__in=ids))


def family_socio_ids(persona):
    return VinculoFamiliar.objects.filter(persona=persona, jugador__isnull=False).values_list("jugador__socio_id", flat=True)


def own_socio_id(persona):
    return Socio.objects.filter(persona=persona).values_list("socio_id", flat=True).first()


def add_persona_matches(suggestions, personas, own_score, family_score, own_reason, family_reason, by_phone=False):
    for persona in personas:
        suggestions.add(own_socio_id(persona), own_score, own_reason, by_phone)
        for socio_id in family_socio_ids(persona):
            name = f"{persona.nombre} {persona.apellido}".strip()
            suggestions.add(socio_id, family_score, family_reason.format(nombre=name), by_phone)


def document_from_cuit(cuit):
    digits = "".join(char for char in str(cuit or "") if char.isdigit())
    return digits[2:10].lstrip("0") if len(digits) == 11 else ""


def previous_payer_socio_ids(bsuid):
    if not bsuid:
        return []
    return (
        ComprobanteTransferencia.objects.filter(bsuid=bsuid, estado=EstadoComprobanteTransferencia.APROBADO, pagos__isnull=False)
        .values_list("pagos__movimiento__cuenta_corriente__socio_id", flat=True)
        .distinct()
    )


def name_matches(payer_name, persona):
    payer_terms = set(normalize_text(payer_name).split())
    person_terms = set(normalize_text(f"{persona.nombre} {persona.apellido}").split())
    return bool(person_terms) and person_terms <= payer_terms


def documents_in_texts(texts):
    return {match.replace(".", "") for text in texts for match in DOCUMENT_IN_TEXT.findall(text)}


def first_word(value):
    words = normalize_text(value).split()
    return words[0] if words else ""


def is_named_in(persona, terms):
    first_name = first_word(persona.nombre)
    first_surname = first_word(persona.apellido)
    return bool(first_name and first_surname) and {first_name, first_surname} <= terms


def socios_named_in_texts(texts):
    terms = set(WORD.findall(normalize_text(" ".join(texts))))
    if not terms:
        return []
    socios = Socio.objects.select_related("persona").only("socio_id", "persona__nombre", "persona__apellido")
    return [socio.pk for socio in socios.iterator() if is_named_in(socio.persona, terms)]


def add_text_matches(suggestions, texts):
    documents = documents_in_texts(texts)
    if documents:
        add_persona_matches(
            suggestions, Persona.objects.filter(dni__in=documents), OBSERVATION_DOCUMENT_SCORE, OBSERVATION_DOCUMENT_SCORE,
            "El DNI del mensaje es del socio", "El DNI del mensaje es de un familiar ({nombre})",
        )
    for socio_id in socios_named_in_texts(texts):
        suggestions.add(socio_id, OBSERVATION_NAME_SCORE, "Nombre indicado en el mensaje", by_name=True)


def unpaid_cuotas(socio_id, paid_on=None):
    cuotas = list(
        Cuota.objects.filter(movimiento__cuenta_corriente__socio_id=socio_id)
        .exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .select_related("movimiento")
        .order_by("periodo", "cuota_id")
    )
    pending = pending_amounts(cuotas)
    return [
        {
            "cuota_id": cuota.pk,
            "periodo": cuota.periodo,
            "pendiente": str(pending[cuota.pk]),
            "pendiente_en_termino": str(on_time_pending(cuota, pending[cuota.pk], paid_on)),
        }
        for cuota in cuotas
        if pending[cuota.pk] > 0
    ]


def is_priority(item):
    return item["by_phone"] or item["by_name"]


def suggest_socios(phone="", bsuid="", receipt=None, texts=()):
    suggestions = Suggestions()
    phone_personas = personas_with_phone(phone)
    add_persona_matches(
        suggestions, phone_personas, OWN_PHONE_SCORE, FAMILY_PHONE_SCORE,
        "El teléfono es del socio", "El teléfono es de un familiar ({nombre})", by_phone=True,
    )
    if not phone_personas:
        for socio_id in previous_payer_socio_ids(bsuid):
            suggestions.add(socio_id, PREVIOUS_PAYMENT_SCORE, "Ya pagó antes desde este WhatsApp")
    document = document_from_cuit(getattr(receipt, "payer_cuit", ""))
    if document:
        add_persona_matches(
            suggestions, Persona.objects.filter(dni=document), OWN_DOCUMENT_SCORE, FAMILY_DOCUMENT_SCORE,
            "El CUIT del ordenante coincide con el DNI del socio", "El CUIT del ordenante es de un familiar ({nombre})",
        )
    if texts:
        add_text_matches(suggestions, texts)
    socios = {socio.pk: socio for socio in Socio.objects.filter(pk__in=suggestions.items).select_related("persona")}
    payer_name = getattr(receipt, "payer_name", "")
    if payer_name:
        for socio in socios.values():
            relatives = [vinculo.persona for vinculo in VinculoFamiliar.objects.filter(jugador__socio=socio).select_related("persona")]
            if any(name_matches(payer_name, persona) for persona in [socio.persona, *relatives]):
                suggestions.add(socio.pk, PAYER_NAME_SCORE, "El nombre del ordenante coincide")
    ranked = sorted(
        (socio_id for socio_id in suggestions.items if socio_id in socios),
        key=lambda socio_id: (
            not suggestions.items[socio_id]["by_name"],
            not suggestions.items[socio_id]["by_phone"],
            -suggestions.items[socio_id]["score"],
            socios[socio_id].persona.apellido,
        ),
    )
    priority = [socio_id for socio_id in ranked if is_priority(suggestions.items[socio_id])]
    others = [socio_id for socio_id in ranked if not is_priority(suggestions.items[socio_id])]
    selected = priority + others[: max(MAX_SUGGESTIONS - len(priority), 0)]
    return [
        {
            "socio_id": socio_id,
            "nombre": socio_name(socios[socio_id]),
            "numero_socio": socios[socio_id].numero_socio,
            "puntaje": suggestions.items[socio_id]["score"],
            "motivos": suggestions.items[socio_id]["reasons"],
            "por_telefono": suggestions.items[socio_id]["by_phone"],
            "por_nombre": suggestions.items[socio_id]["by_name"],
        }
        for socio_id in selected
    ]


def socio_name(socio):
    return f"{socio.persona.nombre} {socio.persona.apellido}".strip()


class AllocationError(ValueError):
    pass


def suggested_amount(socio_ids, paid_on):
    cuotas = []
    for socio_id in socio_ids:
        unpaid = unpaid_cuotas(socio_id, paid_on)
        if unpaid:
            cuotas.append({"socio_id": socio_id, "periodo": unpaid[0]["periodo"], "monto": unpaid[0]["pendiente_en_termino"]})
    total = sum((Decimal(cuota["monto"]) for cuota in cuotas), Decimal("0.00"))
    return {"monto": str(total), "cuotas": cuotas}


def applied_to(cuota, remaining):
    pending = Decimal(cuota.pop("pendiente"))
    on_time = Decimal(cuota.pop("pendiente_en_termino"))
    if 0 < on_time < pending and remaining >= on_time:
        return {**cuota, "pendiente": str(on_time), "aplicado": str(on_time), "completa": True, "recargos_quitados": str(pending - on_time)}
    applied = min(pending, remaining)
    return {**cuota, "pendiente": str(pending), "aplicado": str(applied), "completa": applied == pending, "recargos_quitados": "0.00"}


def allocate_payment(socio_ids, amount, paid_on=None):
    socios = {socio.pk: socio for socio in Socio.objects.filter(pk__in=socio_ids).select_related("persona")}
    missing = [socio_id for socio_id in socio_ids if socio_id not in socios]
    if missing:
        raise AllocationError("Uno de los socios elegidos no existe.")
    parts = [{"socio_id": socio_id, "nombre": socio_name(socios[socio_id]), "monto": Decimal("0.00"), "cuotas": []} for socio_id in socio_ids]
    queues = [unpaid_cuotas(socio_id, paid_on) for socio_id in socio_ids]
    remaining = amount
    while remaining > 0 and any(queues):
        for part, queue in zip(parts, queues):
            if remaining <= 0 or not queue:
                continue
            cuota = applied_to(queue.pop(0), remaining)
            applied = Decimal(cuota["aplicado"])
            part["cuotas"].append(cuota)
            part["monto"] += applied
            remaining -= applied
    for part in parts:
        part["monto"] = str(part["monto"])
    return {"socios": parts, "sobrante": str(remaining)}

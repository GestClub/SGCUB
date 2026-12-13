from decimal import Decimal

from documental.services import normalize_text
from finanzas.models import Cuota, EstadoCuotaChoices
from finanzas.services import pending_amounts
from padron.models import Persona, Socio, VinculoFamiliar

from .models import ComprobanteTransferencia, EstadoComprobanteTransferencia
from .phones import phone_key

OWN_PHONE_SCORE = 60
FAMILY_PHONE_SCORE = 50
PREVIOUS_PAYMENT_SCORE = 50
OWN_DOCUMENT_SCORE = 40
FAMILY_DOCUMENT_SCORE = 30
PAYER_NAME_SCORE = 20
MAX_SUGGESTIONS = 5


class Suggestions:
    def __init__(self):
        self.items = {}

    def add(self, socio_id, score, reason):
        if not socio_id:
            return
        item = self.items.setdefault(socio_id, {"score": 0, "reasons": []})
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


def add_persona_matches(suggestions, personas, own_score, family_score, own_reason, family_reason):
    for persona in personas:
        suggestions.add(own_socio_id(persona), own_score, own_reason)
        for socio_id in family_socio_ids(persona):
            suggestions.add(socio_id, family_score, family_reason.format(nombre=f"{persona.nombre} {persona.apellido}".strip()))


def document_from_cuit(cuit):
    digits = "".join(char for char in str(cuit or "") if char.isdigit())
    return digits[2:10].lstrip("0") if len(digits) == 11 else ""


def previous_payer_socio_ids(bsuid):
    if not bsuid:
        return []
    return (
        ComprobanteTransferencia.objects.filter(bsuid=bsuid, estado=EstadoComprobanteTransferencia.APROBADO, pago__isnull=False)
        .values_list("pago__movimiento__cuenta_corriente__socio_id", flat=True)
        .distinct()
    )


def name_matches(payer_name, persona):
    payer_terms = set(normalize_text(payer_name).split())
    person_terms = set(normalize_text(f"{persona.nombre} {persona.apellido}").split())
    return bool(person_terms) and person_terms <= payer_terms


def unpaid_cuotas(socio_id):
    cuotas = list(
        Cuota.objects.filter(movimiento__cuenta_corriente__socio_id=socio_id)
        .exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .select_related("movimiento")
        .order_by("periodo", "cuota_id")
    )
    pending = pending_amounts(cuotas)
    return [
        {"cuota_id": cuota.pk, "periodo": cuota.periodo, "pendiente": str(pending[cuota.pk])}
        for cuota in cuotas
        if pending[cuota.pk] > 0
    ]


def cuotas_to_cover(socio_id, amount):
    if amount is None:
        return []
    selected, covered = [], Decimal("0.00")
    for cuota in unpaid_cuotas(socio_id):
        if covered >= amount:
            break
        selected.append(cuota)
        covered += Decimal(cuota["pendiente"])
    return selected


def suggest_socios(phone="", bsuid="", receipt=None):
    suggestions = Suggestions()
    phone_personas = personas_with_phone(phone)
    add_persona_matches(
        suggestions, phone_personas, OWN_PHONE_SCORE, FAMILY_PHONE_SCORE,
        "El teléfono es del socio", "El teléfono es de un familiar ({nombre})",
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
    socios = {socio.pk: socio for socio in Socio.objects.filter(pk__in=suggestions.items).select_related("persona")}
    payer_name = getattr(receipt, "payer_name", "")
    if payer_name:
        for socio in socios.values():
            relatives = [vinculo.persona for vinculo in VinculoFamiliar.objects.filter(jugador__socio=socio).select_related("persona")]
            if any(name_matches(payer_name, persona) for persona in [socio.persona, *relatives]):
                suggestions.add(socio.pk, PAYER_NAME_SCORE, "El nombre del ordenante coincide")
    ranked = sorted(
        (socio_id for socio_id in suggestions.items if socio_id in socios),
        key=lambda socio_id: (-suggestions.items[socio_id]["score"], socios[socio_id].persona.apellido),
    )[:MAX_SUGGESTIONS]
    amount = getattr(receipt, "amount", None)
    return [
        {
            "socio_id": socio_id,
            "nombre": f"{socios[socio_id].persona.nombre} {socios[socio_id].persona.apellido}".strip(),
            "numero_socio": socios[socio_id].numero_socio,
            "puntaje": suggestions.items[socio_id]["score"],
            "motivos": suggestions.items[socio_id]["reasons"],
            "cuotas": cuotas_to_cover(socio_id, amount),
        }
        for socio_id in ranked
    ]

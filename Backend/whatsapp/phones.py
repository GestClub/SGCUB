import re

from comunicaciones.services import whatsapp_phone_digits


def phone_key(phone):
    digits = whatsapp_phone_digits(phone)
    if not digits:
        return ""
    return digits[-10:]


def clean_wa_id(value):
    return re.sub(r"\D", "", str(value or ""))


def outbound_wa_id(value):
    digits = clean_wa_id(value)
    if len(digits) == 13 and digits.startswith("549"):
        return "54" + digits[3:]
    return digits


def find_persona_by_phone(phone):
    from padron.models import Persona

    key = phone_key(phone)
    if not key:
        return None
    candidates = Persona.objects.exclude(telefono="").order_by("persona_id").values_list("persona_id", "telefono")
    for persona_id, telefono in candidates.iterator():
        if phone_key(telefono) == key:
            return Persona.objects.get(pk=persona_id)
    return None

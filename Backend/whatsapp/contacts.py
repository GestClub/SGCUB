from dataclasses import dataclass

from comunicaciones.services import full_name, whatsapp_phone_digits

NO_PHONE = "No tiene un teléfono registrado"
NO_CONSENT = "No aceptó recibir mensajes de WhatsApp del club"
NO_FAMILY_CONSENT = "Socio menor de edad sin un familiar que haya aceptado recibir mensajes de WhatsApp"


@dataclass(frozen=True)
class WhatsAppContact:
    phone: str | None
    persona: object | None
    nombre: str
    destinatario: str
    motivo: str | None = None


def person_phone(persona):
    return whatsapp_phone_digits(getattr(persona, "telefono", "")) or None


def family_whatsapp_contact(jugador):
    vinculos = sorted(
        jugador.vinculos_familiares.select_related("persona"),
        key=lambda vinculo: (not vinculo.remitente_notificaciones, not vinculo.responsable_legal, vinculo.pk),
    )
    return next(
        (vinculo for vinculo in vinculos if vinculo.persona.acepta_whatsapp and person_phone(vinculo.persona)),
        None,
    )


def own_contact(persona):
    phone = person_phone(persona)
    name = full_name(persona)
    if not phone:
        return WhatsAppContact(None, persona, persona.nombre.strip(), name, NO_PHONE)
    if not persona.acepta_whatsapp:
        return WhatsAppContact(None, persona, persona.nombre.strip(), name, NO_CONSENT)
    return WhatsAppContact(phone, persona, persona.nombre.strip(), name)


def resolve_whatsapp_contact(socio):
    persona = getattr(socio, "persona", None)
    if not persona:
        return WhatsAppContact(None, None, "", "", "El socio no posee persona asociada")
    if persona.edad is not None and persona.edad < 18:
        jugador = getattr(socio, "jugador", None)
        vinculo = family_whatsapp_contact(jugador) if jugador else None
        if vinculo:
            role = "Responsable" if vinculo.responsable_legal else "Contacto"
            return WhatsAppContact(
                person_phone(vinculo.persona),
                vinculo.persona,
                vinculo.persona.nombre.strip(),
                f"{full_name(vinculo.persona)} ({role} de {full_name(persona)})",
            )
        contact = own_contact(persona)
        if contact.phone:
            return contact
        return WhatsAppContact(None, persona, persona.nombre.strip(), full_name(persona), NO_FAMILY_CONSENT)
    return own_contact(persona)

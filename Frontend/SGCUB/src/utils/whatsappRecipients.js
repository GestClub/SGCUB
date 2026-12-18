export const hasWhatsAppPhone = (phone) => String(phone ?? '').replace(/\D/g, '').length >= 6

const contactDetail = (contact) => [contact.relacion, contact.responsable_legal && 'Responsable legal'].filter(Boolean).join(' · ')

const MINOR_WITHOUT_PHONES = 'Ni el menor ni sus familiares tienen un teléfono cargado'

export function whatsAppRecipients({ name, phone, minor = false, contacts = [] }) {
  if (minor && contacts.some((contact) => hasWhatsAppPhone(contact.telefono))) {
    return contacts.map((contact) => ({
      key: `${contact.nombre}-${contact.apellido}-${contact.relacion}`,
      name: `${contact.nombre} ${contact.apellido}`.trim(),
      detail: contactDetail(contact),
      phone: contact.telefono,
      notifies: Boolean(contact.remitente_notificaciones),
      contact,
    }))
  }
  return [{ key: 'self', name, detail: '', phone, contact: null, noPhone: minor ? MINOR_WITHOUT_PHONES : '' }]
}

export function socioRecipients(socio) {
  return whatsAppRecipients({
    name: [socio?.nombre, socio?.apellido].filter(Boolean).join(' ') || 'el socio',
    phone: socio?.telefono_socio ?? socio?.telefono ?? socio?.persona?.telefono ?? '',
    minor: Boolean(socio?.es_menor),
    contacts: socio?.contactos ?? [],
  })
}

export const noPhoneReason = (recipient) => {
  if (recipient?.noPhone) return recipient.noPhone
  return recipient?.contact ? `${recipient.name} no tiene un teléfono cargado` : 'No tiene un teléfono cargado'
}

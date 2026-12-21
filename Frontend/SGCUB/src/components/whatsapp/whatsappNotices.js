export const NOTICE_USAGES = {
  RECORDATORIO_CUOTA: 'Recordatorio de vencimiento',
  CUOTAS_VENCIDAS: 'Cuotas vencidas',
  DEUDA: 'Deuda',
  DOCUMENTACION_PENDIENTE: 'Documentación pendiente',
}

export const usageOptions = (usages) => usages.map((usage) => ({ value: usage, label: NOTICE_USAGES[usage] ?? usage }))

const formatCount = (count) => count.toLocaleString('es-AR')

export const plural = (count, singular, pluralForm) => `${formatCount(count)} ${count === 1 ? singular : pluralForm}`

export const recipientContact = (recipient) => {
  const phone = `+${recipient.telefono}`
  return recipient.destinatario && recipient.destinatario !== recipient.nombre ? `${recipient.destinatario} · ${phone}` : phone
}

export const recipientKey = (recipient) => `${recipient.socio}-${recipient.cuota ?? ''}`

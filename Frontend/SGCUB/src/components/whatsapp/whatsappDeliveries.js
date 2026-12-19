import { matchesSearch } from '../shared/search'

const MESSAGE_BADGES = {
  PENDIENTE: { label: 'Aceptado por Meta', tono: 'info', icon: 'cloud_done' },
  ACEPTADO: { label: 'Aceptado por Meta', tono: 'info', icon: 'cloud_done' },
  ENVIADO: { label: 'Enviado', tono: 'ok', icon: 'check' },
  ENTREGADO: { label: 'Entregado', tono: 'ok', icon: 'done_all' },
  LEIDO: { label: 'Leído', tono: 'ok', icon: 'visibility' },
  FALLIDO: { label: 'Fallido', tono: 'error', icon: 'error' },
}

const DELIVERY_BADGES = {
  PROGRAMADA: { label: 'En cola', tono: 'info', icon: 'schedule' },
  FALLIDA: { label: 'Fallido', tono: 'error', icon: 'error' },
  CANCELADA: { label: 'Cancelado', tono: 'neutro', icon: 'block' },
}

export const deliveryBadge = (envio) => {
  if (envio.estado === 'ENVIADA') return MESSAGE_BADGES[envio.estado_mensaje] ?? { label: 'Enviado', tono: 'ok', icon: 'check' }
  return DELIVERY_BADGES[envio.estado] ?? { label: envio.estado_display || '—', tono: 'neutro', icon: 'info' }
}

export const deliveryNote = (envio) => {
  if (envio.estado === 'FALLIDA' || envio.estado_mensaje === 'FALLIDO') return envio.detalle_fallo || envio.error_mensaje || 'No se pudo enviar.'
  if (envio.estado === 'CANCELADA') return `No se envió: ${(envio.detalle_fallo || 'dejó de corresponder').replace(/^./, (char) => char.toLowerCase())}.`
  if (envio.estado === 'PROGRAMADA') return envio.intentos > 0 ? (envio.detalle_fallo || 'Hubo un problema temporal. Se vuelve a intentar solo.') : 'Sale en el próximo despacho.'
  return ''
}

const TARIFF_TYPES = {
  regular: 'Con costo',
  free_customer_service: 'Gratis (servicio)',
  free_entry_point: 'Gratis',
}

const TARIFF_CATEGORIES = {
  utility: 'Utilidad',
  marketing: 'Marketing',
  service: 'Servicio',
  authentication: 'Autenticación',
}

export const tariffLabel = (envio) => {
  const type = TARIFF_TYPES[envio.tipo_tarifa]
  const category = TARIFF_CATEGORIES[envio.categoria_tarifa]
  if (!type && !category) return '—'
  return [category, type].filter(Boolean).join(' · ')
}

export const formatDateTime = (iso) => {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export const matchesDelivery = (envio, query) => matchesSearch(
  query,
  [envio.socio_nombre, envio.destinatario, envio.telefono, envio.notificacion_titulo, envio.plantilla],
)

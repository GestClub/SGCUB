export const RECEIPTS_CHANGED_EVENT = 'comprobantesWhatsAppCambiados'

export const PENDING_STATES = ['PENDIENTE_APROBACION', 'ILEGIBLE', 'RECIBIDO', 'DUPLICADO']

export const RECEIPT_TABS = [
  { value: 'PENDIENTES', label: 'Pendientes', matches: (receipt) => PENDING_STATES.includes(receipt.estado) },
  { value: 'APROBADO', label: 'Aprobados', matches: (receipt) => receipt.estado === 'APROBADO' },
  { value: 'RECHAZADO', label: 'Rechazados', matches: (receipt) => receipt.estado === 'RECHAZADO' },
  { value: 'TODOS', label: 'Todos', matches: () => true },
]

const RECEIPT_BADGES = {
  RECIBIDO: { label: 'Sin leer', tono: 'alerta', icon: 'sync_problem' },
  PROCESANDO: { label: 'Leyendo', tono: 'info', icon: 'hourglass_top' },
  PENDIENTE_APROBACION: { label: 'Pendiente', tono: 'info', icon: 'pending_actions' },
  ILEGIBLE: { label: 'Ilegible', tono: 'alerta', icon: 'help' },
  DUPLICADO: { label: 'Duplicado', tono: 'alerta', icon: 'content_copy' },
  APROBADO: { label: 'Aprobado', tono: 'ok', icon: 'check_circle' },
  RECHAZADO: { label: 'Rechazado', tono: 'neutro', icon: 'block' },
}

export const receiptBadge = (receipt) => RECEIPT_BADGES[receipt.estado] ?? { label: receipt.estado_display, tono: 'neutro' }

export const isPending = (receipt) => PENDING_STATES.includes(receipt.estado)

export const senderName = (receipt) => receipt.persona_nombre || receipt.nombre_perfil || 'Remitente sin identificar'

export const formatReceivedAt = (iso) => {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export const amountInput = (value) => (value === null || value === undefined ? '' : String(value).replace('.', ','))

export const amountValue = (text) => {
  const clean = String(text || '').replace(/[^\d,.]/g, '')
  const normalized = clean.includes(',') ? clean.replace(/\./g, '').replace(',', '.') : clean
  const amount = Number(normalized)
  return Number.isFinite(amount) && amount > 0 ? amount.toFixed(2) : ''
}

export const notifyReceiptsChanged = () => window.dispatchEvent(new CustomEvent(RECEIPTS_CHANGED_EVENT))

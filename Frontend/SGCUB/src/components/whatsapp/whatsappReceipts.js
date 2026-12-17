export const RECEIPTS_CHANGED_EVENT = 'comprobantesWhatsAppCambiados'

export const PENDING_STATES = ['PENDIENTE_APROBACION', 'RECIBIDO', 'DUPLICADO']

export const RECEIPT_TABS = [
  { value: 'PENDIENTES', label: 'Pendientes', matches: (receipt) => PENDING_STATES.includes(receipt.estado) },
  { value: 'APROBADO', label: 'Aprobados', matches: (receipt) => receipt.estado === 'APROBADO' },
  { value: 'RECHAZADO', label: 'Rechazados', matches: (receipt) => ['RECHAZADO', 'NO_ES_COMPROBANTE'].includes(receipt.estado) },
  { value: 'TODOS', label: 'Todos', matches: () => true },
]

const RECEIPT_BADGES = {
  RECIBIDO: { label: 'Sin leer', tono: 'alerta', icon: 'sync_problem' },
  PROCESANDO: { label: 'Leyendo', tono: 'info', icon: 'hourglass_top' },
  PENDIENTE_APROBACION: { label: 'Pendiente', tono: 'info', icon: 'pending_actions' },
  DUPLICADO: { label: 'Duplicado', tono: 'alerta', icon: 'content_copy' },
  APROBADO: { label: 'Aprobado', tono: 'ok', icon: 'check_circle' },
  RECHAZADO: { label: 'Rechazado', tono: 'neutro', icon: 'block' },
  NO_ES_COMPROBANTE: { label: 'No es comprobante', tono: 'neutro', icon: 'do_not_disturb_on' },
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

export const amountValue = (value) => {
  const amount = Number(value)
  return Number.isFinite(amount) && amount > 0 ? amount.toFixed(2) : ''
}

export const todayInput = () => {
  const now = new Date()
  const pad = (number) => String(number).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

const NAME_LIKE = /^[\p{L}'’ -]+$/u
const NON_NAME_WORDS = new Set(['hola', 'buen', 'buenas', 'buenos', 'dia', 'día', 'tardes', 'noches', 'gracias', 'saludos', 'comprobante', 'transferencia', 'pago', 'cuota'])

export const nameSearchText = (receipt) => {
  if ((receipt.socios_sugeridos || []).some((suggestion) => suggestion.por_nombre)) return ''
  const candidate = (receipt.observaciones || []).map((text) => text.trim()).find((text) => {
    const words = text.split(/\s+/)
    return NAME_LIKE.test(text) && words.length >= 2 && words.length <= 4 && !words.some((word) => NON_NAME_WORDS.has(word.toLowerCase()))
  })
  return candidate || ''
}

export const notifyReceiptsChanged = () => window.dispatchEvent(new CustomEvent(RECEIPTS_CHANGED_EVENT))

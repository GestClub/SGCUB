export const NEW_NOTICE_PATH = '/comunicaciones/nuevo-envio'

export const CHANNELS = [
  { value: 'MAIL', icon: 'mail', label: 'Email', description: 'Llega al email del socio o, si es menor, al del familiar que recibe las notificaciones.' },
  { value: 'WHATSAPP', icon: 'chat', label: 'WhatsApp', description: 'Plantilla aprobada por Meta. Llega a quienes aceptaron recibir mensajes de WhatsApp del club.' },
]

export const ANNOUNCEMENT = 'COMUNICADO'
export const DUE_REMINDER = 'RECORDATORIO_CUOTA'
export const ANNOUNCEMENT_MAX_LENGTH = 1000
export const SUBJECT_MAX_LENGTH = 150

export const NOTICE_ICONS = {
  RECORDATORIO_CUOTA: 'event',
  CUOTAS_VENCIDAS: 'event_busy',
  DEUDA: 'account_balance_wallet',
  DOCUMENTACION_PENDIENTE: 'assignment_late',
  DOCUMENTACION_POR_VENCER: 'hourglass_bottom',
  DOCUMENTACION_VENCIDA: 'gpp_bad',
  COMUNICADO: 'campaign',
}

export const ENTITY_OPTIONS = [
  { value: 'todos', label: 'Socios y jugadores' },
  { value: 'socios', label: 'Socios' },
  { value: 'jugadores', label: 'Jugadores' },
]

export const FINANCIAL_OPTIONS = [
  { value: '', label: 'Todos' },
  { value: 'al_dia', label: 'Al día' },
  { value: 'por_vencer', label: 'Con cuotas por vencer' },
  { value: 'vencido', label: 'Con cuotas vencidas' },
]

export const DOCUMENT_OPTIONS = [
  { value: '', label: 'Todos' },
  { value: 'al_dia', label: 'Al día' },
  { value: 'por_vencer', label: 'Por vencer' },
  { value: 'inhabilitada', label: 'Inhabilitada' },
]

export const EMPTY_FILTERS = { entidad: 'todos', categoria: 'all', liga: '', edadMin: '', edadMax: '', financiero: '', documental: '', periodo: '' }

export const recipientParams = (usage, filters) => {
  const params = { uso: usage, entidad: filters.entidad }
  if (filters.categoria && filters.categoria !== 'all') params.categoria = filters.categoria
  if (filters.liga) params.liga = filters.liga
  if (filters.edadMin !== '') params.edad_min = filters.edadMin
  if (filters.edadMax !== '') params.edad_max = filters.edadMax
  if (filters.financiero) params.financiero = filters.financiero
  if (filters.documental) params.documental = filters.documental
  if (usage === DUE_REMINDER && filters.periodo) params.periodo = filters.periodo
  return params
}

export const rowKey = (usage, row) => (usage === DUE_REMINDER ? `c${row.cuota_id}` : `s${row.socio_id}`)

export const selectionPayload = (usage, rows) => (usage === DUE_REMINDER
  ? { socios: [], cuotas: rows.map((row) => row.cuota_id) }
  : { socios: rows.map((row) => row.socio_id), cuotas: [] })

export const plural = (count, singular, pluralLabel) => `${count.toLocaleString('es-AR')} ${count === 1 ? singular : pluralLabel}`

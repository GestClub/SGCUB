import { useMemo } from 'react'
import NotifyChannelModal from '../comunicaciones/NotifyChannelModal'
import { formatPeriod } from '../shared/periodFormat'
import { formatCount, memberName } from './cuotaPeriod'

const WHATSAPP_USAGES = ['RECORDATORIO_CUOTA', 'CUOTAS_VENCIDAS', 'DEUDA']

const defaultMessage = (period) => [
  'Hola {nombre},',
  '',
  `Te escribimos para recordarte la cuota de ${formatPeriod(period)} de {socio}. Si ya la abonaste, por favor desestimá este mensaje.`,
].join('\n')

function uniqueRecipients(rows) {
  const recipients = new Map()
  rows.forEach((row) => {
    if (!recipients.has(row.socio_id)) recipients.set(row.socio_id, { socioId: row.socio_id, name: memberName(row) })
  })
  return [...recipients.values()].sort((a, b) => a.name.localeCompare(b.name, 'es'))
}

function NotifyCuotasModal({ rows, period, onClose, onSent }) {
  const unpaidRows = useMemo(() => rows.filter((row) => !row.paid), [rows])
  const recipients = useMemo(() => uniqueRecipients(unpaidRows), [unpaidRows])
  const paidCount = rows.length - unpaidRows.length
  const notes = paidCount === 0
    ? []
    : [paidCount === 1 ? '1 cuota seleccionada ya está paga: no se notifica.' : `${formatCount(paidCount)} cuotas seleccionadas ya están pagas: no se notifican.`]

  const cuotaIds = useMemo(() => unpaidRows.map((row) => row.cuota_id), [unpaidRows])

  return (
    <NotifyChannelModal
      title="Notificar cuotas"
      email={{
        title: 'Notificar cuotas por email',
        recipients,
        notes,
        emptyText: 'No hay cuotas impagas para notificar.',
        defaultSubject: `Cuota de ${formatPeriod(period)}`,
        defaultMessage: defaultMessage(period),
      }}
      whatsapp={{
        title: 'Notificar cuotas por WhatsApp',
        usages: WHATSAPP_USAGES,
        cuotas: cuotaIds,
        emptyText: 'No hay cuotas impagas para notificar.',
      }}
      onClose={onClose}
      onSent={onSent}
    />
  )
}

export default NotifyCuotasModal

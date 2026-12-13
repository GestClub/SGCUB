import { useEffect, useState } from 'react'
import { Modal } from '@mantine/core'
import { getWhatsAppNoticeAvailability } from '../../api/whatsapp'
import { SECONDARY_BUTTON_CLASS } from '../finanzas/formParts'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import NotifyWhatsAppDialog from '../whatsapp/NotifyWhatsAppDialog'
import NotifyEmailDialog from './NotifyEmailDialog'

const CHANNELS = [
  {
    value: 'MAIL',
    icon: 'mail',
    label: 'Email',
    description: 'Mensaje editable, con asunto. Llega al email del socio o de su familiar.',
  },
  {
    value: 'WHATSAPP',
    icon: 'chat',
    label: 'WhatsApp',
    description: 'Plantilla aprobada por Meta. Llega a quienes aceptaron recibir mensajes de WhatsApp del club.',
  },
]

function useNoticeAvailability() {
  const [available, setAvailable] = useState(null)

  useEffect(() => {
    let active = true
    getWhatsAppNoticeAvailability()
      .then((data) => active && setAvailable(Boolean(data?.habilitado)))
      .catch(() => active && setAvailable(false))
    return () => {
      active = false
    }
  }, [])

  return available
}

function ChannelOption({ channel, onSelect }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(channel.value)}
      className="flex items-start gap-3 w-full rounded-lg border border-outline-variant/40 px-4 py-3 text-left cursor-pointer transition-colors hover:bg-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
    >
      <span className="material-symbols-outlined shrink-0 text-primary" style={{ fontSize: 24 }} aria-hidden="true">{channel.icon}</span>
      <span className="flex flex-col gap-0.5">
        <span className="text-base font-semibold text-on-surface">{channel.label}</span>
        <span className="text-sm text-on-surface-variant">{channel.description}</span>
      </span>
    </button>
  )
}

export default function NotifyChannelModal({ title, email, whatsapp, onClose, onSent }) {
  const available = useNoticeAvailability()
  const [channel, setChannel] = useState(null)
  const back = () => setChannel(null)

  if (available === false || channel === 'MAIL') {
    return <NotifyEmailDialog {...email} onClose={onClose} onSent={onSent} onBack={available ? back : undefined} />
  }
  if (channel === 'WHATSAPP') {
    return <NotifyWhatsAppDialog {...whatsapp} onClose={onClose} onSent={onSent} onBack={back} />
  }

  return (
    <Modal opened onClose={onClose} title={title} size="lg" centered>
      {available === null ? (
        <SkeletonStatus label="Revisando los canales disponibles..." className="flex flex-col gap-2">
          <LineSkeletons count={2} className="flex flex-col gap-2" />
        </SkeletonStatus>
      ) : (
        <div className="flex flex-col gap-3">
          <p className="text-base text-on-surface-variant">¿Por qué canal querés avisar?</p>
          {CHANNELS.map((option) => <ChannelOption key={option.value} channel={option} onSelect={setChannel} />)}
        </div>
      )}
      <div className="flex justify-end pt-6">
        <button type="button" onClick={onClose} className={`${SECONDARY_BUTTON_CLASS} justify-center max-sm:w-full`}>Cancelar</button>
      </div>
    </Modal>
  )
}

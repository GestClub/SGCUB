import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal } from '@mantine/core'
import { prepareWhatsAppNotice, sendWhatsAppNotice } from '../../api/whatsapp'
import RecipientSection from '../comunicaciones/RecipientSection'
import { SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { getErrorMessage } from '../personas/format'
import SegmentedControl from '../shared/SegmentedControl'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import { plural, recipientContact, recipientKey, usageOptions } from './whatsappNotices'
import { WHATSAPP_PATH } from './whatsappRoutes'

const NOTICE_CLASS = 'flex items-start gap-2 rounded-md border px-3 py-2.5 text-sm'

function Notice({ icon, tone = 'info', children }) {
  const toneClass = tone === 'alerta'
    ? 'border-amber-200 bg-amber-50 text-amber-900 [&>.icon]:text-amber-700'
    : 'border-outline-variant/40 bg-surface-container-low text-on-surface [&>.icon]:text-primary'
  return (
    <p role="status" className={`${NOTICE_CLASS} ${toneClass}`}>
      <span className="icon material-symbols-outlined shrink-0" style={{ fontSize: 20 }} aria-hidden="true">{icon}</span>
      <span>{children}</span>
    </p>
  )
}

function MessagePreview({ recipient }) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface-variant">Así le llega a {recipient.nombre}</p>
      <div className="rounded-lg bg-[#efeae2] p-3">
        <p className="max-w-[85%] whitespace-pre-line rounded-lg rounded-tl-none bg-white px-3 py-2 text-sm text-neutral-900 shadow-sm">{recipient.texto}</p>
      </div>
    </div>
  )
}

function SentResult({ count, onClose }) {
  return (
    <>
      <p className="flex items-start gap-2 text-base text-on-surface">
        <span className="material-symbols-outlined text-primary shrink-0" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
        <span>
          El aviso para <strong>{plural(count, 'socio', 'socios')}</strong> quedó en cola y se envía respetando el límite diario de WhatsApp. Podés seguir el avance en el{' '}
          <Link to={WHATSAPP_PATH} className="font-semibold text-primary hover:underline">historial de WhatsApp</Link>.
        </span>
      </p>
      <div className="flex justify-end pt-6">
        <button type="button" onClick={onClose} className={`${SUBMIT_BUTTON_CLASS} justify-center max-sm:w-full`}>Cerrar</button>
      </div>
    </>
  )
}

function useNoticePreview(usage, socios, cuotas) {
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const key = `${usage}|${socios.join(',')}|${cuotas.join(',')}`

  const load = useCallback(() => {
    let active = true
    setPreview(null)
    setError('')
    const [selectedUsage, socioIds, cuotaIds] = key.split('|')
    prepareWhatsAppNotice({
      uso: selectedUsage,
      socios: socioIds ? socioIds.split(',').map(Number) : [],
      cuotas: cuotaIds ? cuotaIds.split(',').map(Number) : [],
    })
      .then((data) => active && setPreview(data))
      .catch((requestError) => active && setError(getErrorMessage(requestError, 'No pudimos preparar el aviso por WhatsApp.')))
    return () => {
      active = false
    }
  }, [key])

  useEffect(() => load(), [load])

  return { preview, error, retry: load }
}

export default function NotifyWhatsAppDialog({
  title = 'Notificar por WhatsApp',
  usages,
  socios = [],
  cuotas = [],
  emptyText = 'No hay socios para notificar.',
  onClose,
  onSent,
  onBack,
}) {
  const [usage, setUsage] = useState(usages[0])
  const { preview, error, retry } = useNoticePreview(usage, socios, cuotas)
  const [sending, setSending] = useState(false)
  const [requestError, setRequestError] = useState('')
  const [sent, setSent] = useState(null)

  const reachable = useMemo(() => (preview?.destinatarios ?? []).map((recipient) => ({
    key: recipientKey(recipient),
    name: recipient.nombre,
    contact: recipientContact(recipient),
  })), [preview])
  const excluded = useMemo(() => (preview?.excluidos ?? []).map((recipient) => ({
    key: recipientKey(recipient),
    name: recipient.nombre,
    reason: recipient.motivo,
  })), [preview])

  const template = preview?.plantilla
  const canSend = Boolean(preview?.habilitado && template && reachable.length > 0 && !sending)
  const close = () => !sending && onClose()

  const send = async (event) => {
    event.preventDefault()
    setSending(true)
    setRequestError('')
    try {
      const result = await sendWhatsAppNotice({ uso: usage, socios, cuotas })
      setSent({ count: result.enviados })
      onSent?.()
    } catch (sendError) {
      setRequestError(getErrorMessage(sendError, 'No se pudo enviar el aviso por WhatsApp.'))
    } finally {
      setSending(false)
    }
  }

  const body = () => {
    if (error) {
      return (
        <p role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-base text-error">
          {error}
          <button type="button" onClick={retry} className="font-semibold text-primary hover:underline cursor-pointer">Reintentar</button>
        </p>
      )
    }
    if (!preview) {
      return (
        <SkeletonStatus label="Preparando el aviso por WhatsApp..." className="flex flex-col gap-2">
          <LineSkeletons count={3} className="flex flex-col gap-2" />
        </SkeletonStatus>
      )
    }
    return (
      <>
        {!preview.habilitado && (
          <Notice icon="block" tone="alerta">Los avisos por WhatsApp están desactivados en Configuración.</Notice>
        )}
        {template ? (
          <Notice icon="verified">
            Se envía con la plantilla <strong>{template.nombre}</strong>, aprobada por Meta. WhatsApp no permite editar el texto, y cada mensaje entregado tiene el costo de la tarifa de {template.categoria_display?.toLowerCase() || 'utilidad'}.
          </Notice>
        ) : (
          <Notice icon="warning" tone="alerta">
            No hay una plantilla aprobada para «{preview.uso_display}». Creala en WhatsApp Manager y sincronizá las plantillas desde Configuración.
          </Notice>
        )}
        {reachable.length > 0 ? (
          <RecipientSection
            id="notify-whatsapp-recipients"
            icon="chat"
            iconClass="text-primary"
            title={plural(reachable.length, 'destinatario', 'destinatarios')}
            toneClass="text-on-surface"
            recipients={reachable}
          />
        ) : (
          <p className="text-base text-on-surface-variant">{socios.length + cuotas.length === 0 ? emptyText : 'Ninguno de los socios puede recibir este aviso por WhatsApp.'}</p>
        )}
        {excluded.length > 0 && (
          <RecipientSection
            id="notify-whatsapp-excluded"
            icon="warning"
            iconClass="text-amber-700"
            title={`${plural(excluded.length, 'socio', 'socios')} no ${excluded.length === 1 ? 'recibirá' : 'recibirán'} el aviso`}
            toneClass="text-on-surface"
            recipients={excluded}
          />
        )}
        {preview.destinatarios[0] && <MessagePreview recipient={preview.destinatarios[0]} />}
      </>
    )
  }

  return (
    <Modal opened onClose={close} title={title} size="lg" centered>
      {sent ? (
        <SentResult count={sent.count} onClose={onClose} />
      ) : (
        <form onSubmit={send} noValidate>
          <div className="flex flex-col gap-4">
            {usages.length > 1 && (
              <SegmentedControl label="Tipo de aviso" options={usageOptions(usages)} value={usage} onChange={setUsage} />
            )}
            {body()}
            {requestError && <p className="text-base text-error" role="alert">{requestError}</p>}
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center gap-2 pt-6">
            {onBack && (
              <button type="button" onClick={onBack} disabled={sending} className={`${SECONDARY_BUTTON_CLASS} justify-center sm:mr-auto`}>
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_back</span>
                Cambiar canal
              </button>
            )}
            <button type="button" onClick={close} disabled={sending} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
              Cancelar
            </button>
            <button type="submit" disabled={!canSend} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">send</span>
              {sending ? 'Enviando...' : `Enviar a ${plural(reachable.length, 'socio', 'socios')}`}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

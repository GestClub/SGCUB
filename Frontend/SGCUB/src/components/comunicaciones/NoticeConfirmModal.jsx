import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal } from '@mantine/core'
import { previewNotice, sendNotice } from '../../api/comunicaciones'
import { SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { formatReceiptPhone, getErrorMessage } from '../personas/format'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import { WHATSAPP_PATH } from '../whatsapp/whatsappRoutes'
import EmailPreview from './EmailPreview'
import { EMAIL_PATH } from './emailRoutes'
import { plural } from './newNotice'
import RecipientSection from './RecipientSection'

const contactOf = (channel, recipient) => {
  const address = channel === 'MAIL' ? recipient.email : recipient.telefono && formatReceiptPhone(`+${recipient.telefono}`)
  return [recipient.destinatario !== recipient.nombre ? recipient.destinatario : '', address].filter(Boolean).join(' · ')
}

function WhatsAppExample({ recipient }) {
  return (
    <div className="rounded-lg bg-[#efeae2] p-3">
      <p className="max-w-[85%] whitespace-pre-line rounded-lg rounded-tl-none bg-white px-3 py-2 text-sm text-neutral-900 shadow-sm">{recipient.texto}</p>
    </div>
  )
}

function Example({ channel, recipient }) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface-variant">Ejemplo: así le llega a {recipient.nombre}</p>
      {channel === 'MAIL'
        ? <EmailPreview asunto={recipient.asunto} cuerpo={recipient.texto} />
        : <WhatsAppExample recipient={recipient} />}
    </div>
  )
}

function SentResult({ channel, count, onClose }) {
  return (
    <>
      <p className="flex items-start gap-2 text-base text-on-surface">
        <span className="material-symbols-outlined text-primary shrink-0" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
        <span>
          El aviso para <strong>{plural(count, 'destinatario', 'destinatarios')}</strong> quedó en cola y se envía respetando el límite diario
          {channel === 'MAIL' ? ' de emails' : ' de WhatsApp'}. Podés seguir el avance en el{' '}
          <Link to={channel === 'MAIL' ? EMAIL_PATH : WHATSAPP_PATH} className="font-semibold text-primary hover:underline">
            historial de {channel === 'MAIL' ? 'emails' : 'WhatsApp'}
          </Link>.
        </span>
      </p>
      <div className="flex justify-end pt-6">
        <button type="button" onClick={onClose} className={`${SUBMIT_BUTTON_CLASS} justify-center max-sm:w-full`}>Cerrar</button>
      </div>
    </>
  )
}

function usePreview(payload) {
  const [state, setState] = useState({ preview: null, error: '' })
  const key = JSON.stringify(payload)

  const load = useCallback(() => {
    let active = true
    setState({ preview: null, error: '' })
    previewNotice(JSON.parse(key))
      .then((preview) => active && setState({ preview, error: '' }))
      .catch((requestError) => active && setState({ preview: null, error: getErrorMessage(requestError, 'No pudimos preparar la vista previa del aviso.') }))
    return () => {
      active = false
    }
  }, [key])

  useEffect(() => load(), [load])

  return { ...state, retry: load }
}

export default function NoticeConfirmModal({ payload, noticeName, onClose, onSent }) {
  const { preview, error, retry } = usePreview(payload)
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')
  const [sent, setSent] = useState(null)
  const channel = payload.canal

  const reachable = useMemo(() => (preview?.destinatarios ?? []).map((recipient) => ({
    key: `${recipient.socio}-${recipient.cuota ?? ''}`,
    name: recipient.nombre,
    contact: contactOf(channel, recipient),
  })), [preview, channel])
  const excluded = useMemo(() => (preview?.excluidos ?? []).map((recipient) => ({
    key: `${recipient.socio}-${recipient.cuota ?? ''}`,
    name: recipient.nombre,
    reason: recipient.motivo,
  })), [preview])

  const canSend = Boolean(preview && !preview.no_disponible && reachable.length > 0 && !sending)
  const close = () => !sending && onClose()

  const send = async () => {
    setSending(true)
    setSendError('')
    try {
      const result = await sendNotice(payload)
      setSent({ count: result.enviados })
      onSent?.()
    } catch (requestError) {
      setSendError(getErrorMessage(requestError, 'No se pudo enviar el aviso.'))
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
        <SkeletonStatus label="Preparando la vista previa..." className="flex flex-col gap-2">
          <LineSkeletons count={4} className="flex flex-col gap-2" />
        </SkeletonStatus>
      )
    }
    return (
      <>
        {preview.no_disponible && (
          <p role="alert" className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900">
            <span className="material-symbols-outlined shrink-0 text-amber-700" style={{ fontSize: 20 }} aria-hidden="true">block</span>
            {preview.no_disponible}
          </p>
        )}
        {reachable.length > 0 ? (
          <RecipientSection
            id="notice-recipients"
            icon={channel === 'MAIL' ? 'mail' : 'chat'}
            iconClass="text-primary"
            title={`Se envía a ${plural(reachable.length, 'destinatario', 'destinatarios')}`}
            toneClass="text-on-surface"
            recipients={reachable}
          />
        ) : (
          <p className="text-base text-on-surface-variant">Ninguno de los seleccionados puede recibir este aviso{channel === 'MAIL' ? ' por email' : ' por WhatsApp'}.</p>
        )}
        {excluded.length > 0 && (
          <RecipientSection
            id="notice-excluded"
            icon="warning"
            iconClass="text-amber-700"
            title={`${plural(excluded.length, 'no lo recibe', 'no lo reciben')} por falta de datos o porque ya no corresponde`}
            toneClass="text-on-surface"
            recipients={excluded}
          />
        )}
        {preview.ejemplo && <Example channel={channel} recipient={preview.ejemplo} />}
      </>
    )
  }

  return (
    <Modal opened onClose={close} title={`Confirmar envío: ${noticeName}`} size="xl" centered>
      {sent ? (
        <SentResult channel={channel} count={sent.count} onClose={onClose} />
      ) : (
        <>
          <div className="flex flex-col gap-4">
            {body()}
            {sendError && <p className="text-base text-error" role="alert">{sendError}</p>}
          </div>
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-6">
            <button type="button" onClick={close} disabled={sending} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Volver</button>
            <button type="button" onClick={send} disabled={!canSend} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">send</span>
              {sending ? 'Enviando...' : `Confirmar y enviar a ${plural(reachable.length, 'destinatario', 'destinatarios')}`}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}

import { useEffect, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { IntegerInput } from './formattedInputs'
import { BUTTON_CLASSES, RECEIPT_CHANNEL_OPTIONS, SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, CompactSelect, SettingsSection, ToggleRow } from './settingsParts'

export const DEFAULT_RECEIPT_REPLY = '¡Hola {nombre}! Recibimos tu comprobante por ${monto}. Una vez validado, te enviaremos el recibo {via_recibo}.'
export const DEFAULT_NON_RECEIPT_REPLY = 'Este número es exclusivo para recibir comprobantes de transferencia. Para consultas comunicate con {telefono_club} o {email_club}.'

const REPLY_MESSAGES = {
  mensaje_respuesta_comprobante: {
    title: 'Respuesta al recibir un comprobante',
    description: 'Se envía al terminar la espera antes de responder (o antes de que cierre la ventana de 24 horas, si no se responde apenas llega), una sola vez aunque lleguen varios comprobantes juntos. Si el monto todavía no se cargó, {monto} se quita del mensaje. {via_recibo} dice por dónde llega el recibo según el canal de los pagos validados, y suma "por este medio" si el recibo puede salir por el chat; si no se envía recibo, se quita la oración que lo contiene. Es un mensaje de servicio: no usa plantilla y entra en los 1.000 mensajes de servicio gratis por mes.',
    defaultValue: DEFAULT_RECEIPT_REPLY,
    variables: ['{nombre}', '{monto}', '{via_recibo}', '{club}'],
  },
  mensaje_respuesta_no_comprobante: {
    title: 'Respuesta a mensajes que no son comprobantes',
    description: 'Se envía como máximo una vez cada 12 horas a cada número, para cuidar los 1.000 mensajes de servicio gratis por mes.',
    defaultValue: DEFAULT_NON_RECEIPT_REPLY,
    variables: ['{telefono_club}', '{email_club}', '{club}'],
  },
}

const CHANNEL_TEXTS = { MAIL: 'por email', WHATSAPP: 'por WhatsApp' }

const receiptSummary = (channel, byChat) => {
  const configured = CHANNEL_TEXTS[channel]
  if (byChat) {
    return configured
      ? `Si se valida dentro de las 24 horas, el recibo va por el chat; si no, ${configured}.`
      : 'Si se valida dentro de las 24 horas, el recibo va por el chat; si no, no se envía.'
  }
  return configured ? `El recibo va ${configured}.` : 'No se envía recibo.'
}

function ReplyMessageModal({ field, opened, initialValue, error, onClose, onSave }) {
  const [value, setValue] = useState(initialValue ?? '')
  const message = REPLY_MESSAGES[field]

  useEffect(() => {
    if (opened) setValue(initialValue ?? '')
  }, [opened, initialValue])

  if (!message) return null

  const save = () => {
    onSave(value)
    onClose()
  }

  return (
    <Modal opened={opened} onClose={onClose} centered size="lg" title={<Text fw={700} size="xl">{message.title}</Text>}>
      <div className="flex flex-col gap-4">
        <p className="text-base text-on-surface-variant">{message.description}</p>
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`modal-${field}`} className="text-sm font-semibold text-on-surface">Mensaje</label>
          <textarea
            id={`modal-${field}`}
            rows={5}
            maxLength={1000}
            className="w-full resize-y rounded-lg border border-outline-variant/60 bg-surface-container-lowest px-3 py-2 text-base text-on-surface transition-colors focus:border-primary focus:outline-none"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          {error && <p className="text-sm font-medium text-error" role="alert">{error}</p>}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-on-surface-variant/80">
            <span className="flex flex-wrap items-center gap-1">
              Podés usar
              {message.variables.map((variable) => (
                <code key={variable} className="rounded bg-surface-container-low px-1 py-0.5 font-mono text-primary">{variable}</code>
              ))}
            </span>
            <span className="font-mono">{value.length}/1000</span>
          </div>
        </div>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/30 pt-4">
          <button type="button" className={SMALL_BUTTON_CLASSES.link} onClick={() => setValue(message.defaultValue)}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">restart_alt</span>
            Restablecer el mensaje original
          </button>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" className={BUTTON_CLASSES.secondary} onClick={onClose}>Cancelar</button>
            <button type="button" className={BUTTON_CLASSES.primary} onClick={save} disabled={!value.trim()}>Aplicar cambios</button>
          </div>
        </div>
      </div>
    </Modal>
  )
}

function Group({ title, children }) {
  return (
    <div className="flex flex-col gap-3">
      <h4 className="text-base font-semibold text-on-surface">{title}</h4>
      {children}
    </div>
  )
}

const ACKNOWLEDGEMENT_OPTIONS = [
  {
    value: true,
    label: 'Al terminar la espera',
    description: 'Responde cuando la persona deja de escribir durante el tiempo de espera.',
  },
  {
    value: false,
    label: 'Solo si no se valida a tiempo',
    description: 'Avisa solo si el comprobante sigue sin validar media hora antes de que se cumplan las 24 horas. Si se valida antes, la persona recibe directamente el recibo.',
  },
]

function AcknowledgementTiming({ form, setField, disabled }) {
  const current = Boolean(form.responder_al_recibir_comprobante)
  return (
    <fieldset className="flex flex-col gap-2" disabled={disabled}>
      <legend className="mb-2 text-sm font-medium text-on-surface">¿Cuándo avisar que recibimos el comprobante?</legend>
      {ACKNOWLEDGEMENT_OPTIONS.map((option) => {
        const id = `aviso-recepcion-${option.value ? 'espera' : 'tarde'}`
        return (
          <div key={id} className="flex items-start gap-3">
            <input
              id={id}
              type="radio"
              name="responder_al_recibir_comprobante"
              className="mt-1 h-4 w-4 shrink-0 cursor-pointer accent-primary disabled:cursor-not-allowed"
              checked={current === option.value}
              onChange={() => setField('responder_al_recibir_comprobante', option.value)}
              aria-describedby={`${id}-descripcion`}
            />
            <div className="flex min-w-0 flex-col gap-0.5">
              <label htmlFor={id} className="cursor-pointer text-base font-medium text-on-surface">{option.label}</label>
              <p id={`${id}-descripcion`} className="text-sm text-on-surface-variant">{option.description}</p>
            </div>
          </div>
        )
      })}
    </fieldset>
  )
}

function EditMessageButton({ field, onOpen, disabled }) {
  return (
    <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={() => onOpen(field)} disabled={disabled}>
      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">edit_note</span>
      {REPLY_MESSAGES[field].title}
    </button>
  )
}

export default function WhatsAppReceiptSettings({ form, errors, setField, whatsappAvailable }) {
  const [openReply, setOpenReply] = useState(null)
  const enabled = Boolean(form.whatsapp_habilitado)
  const processing = enabled && Boolean(form.procesar_comprobantes_whatsapp)
  const channel = form.canal_recibo_pago_validado || 'NINGUNO'
  const effectiveChannel = channel === 'WHATSAPP' && !whatsappAvailable ? 'MAIL' : channel
  const byChat = processing && Boolean(form.enviar_recibo_en_ventana)

  return (
    <SettingsSection icon="receipt_long" title="Comprobantes recibidos por WhatsApp">
      <ul className="-my-2.5 divide-y divide-outline-variant/20">
        <ToggleRow
          idPrefix="comprobantes"
          field="procesar_comprobantes_whatsapp"
          label="Procesar comprobantes recibidos por WhatsApp"
          description="Guarda los comprobantes de transferencia que llegan al número del club y los deja pendientes de aprobación en Finanzas."
          form={form}
          setField={setField}
          disabled={!enabled}
        />
      </ul>

      <p className="text-sm text-on-surface-variant">
        Comprobante es lo que manda la persona por WhatsApp; recibo es lo que le envía el club cuando se valida el pago. Durante las 24 horas que siguen al último mensaje de la persona, el club puede responderle por el mismo chat sin plantilla.
      </p>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <CompactField id="club_cbu" label="CBU o CVU del club" help="Para advertir si la transferencia fue a otra cuenta." error={errors.club_cbu}>
          <input
            id="club_cbu"
            inputMode="numeric"
            className={compactInputClass(Boolean(errors.club_cbu))}
            maxLength={22}
            value={form.club_cbu}
            onChange={(event) => setField('club_cbu', event.target.value.replace(/\D/g, ''))}
          />
        </CompactField>
        <CompactField id="club_alias" label="Alias del club" error={errors.club_alias}>
          <input
            id="club_alias"
            className={compactInputClass(Boolean(errors.club_alias))}
            maxLength={20}
            value={form.club_alias}
            onChange={(event) => setField('club_alias', event.target.value.toLowerCase())}
          />
        </CompactField>
      </div>

      <Group title="Respuesta a quien envía">
        <CompactField
          id="minutos_espera_respuesta"
          label="Espera antes de responder"
          help="Junta los mensajes que la persona manda seguidos (texto y comprobante) para responder una sola vez. De 0 a 10 minutos; con 0 responde enseguida."
          error={errors.minutos_espera_respuesta}
        >
          <div className="w-28">
            <IntegerInput
              id="minutos_espera_respuesta"
              unit="min"
              maxLength={2}
              value={form.minutos_espera_respuesta}
              onChange={(value) => setField('minutos_espera_respuesta', value)}
              invalid={Boolean(errors.minutos_espera_respuesta)}
              disabled={!processing}
            />
          </div>
        </CompactField>
        <AcknowledgementTiming form={form} setField={setField} disabled={!processing} />
        <div className="flex flex-wrap gap-2">
          {Object.keys(REPLY_MESSAGES).map((field) => (
            <EditMessageButton key={field} field={field} onOpen={setOpenReply} disabled={!processing} />
          ))}
        </div>
      </Group>

      <Group title="Recibo del pago validado">
        <CompactField
          id="canal_recibo_pago_validado"
          label="Canal del recibo"
          error={errors.canal_recibo_pago_validado}
          notice={channel === 'WHATSAPP' && !whatsappAvailable ? 'WhatsApp no está habilitado: por ahora sale por email.' : ''}
        >
          <CompactSelect
            id="canal_recibo_pago_validado"
            className="w-64"
            value={channel}
            onChange={(event) => setField('canal_recibo_pago_validado', event.target.value)}
            invalid={Boolean(errors.canal_recibo_pago_validado)}
          >
            {RECEIPT_CHANNEL_OPTIONS.map((item) => (
              <option key={item.value} value={item.value} disabled={item.needsWhatsApp && !whatsappAvailable && channel !== item.value}>
                {item.label}
              </option>
            ))}
          </CompactSelect>
        </CompactField>
        <ul className="divide-y divide-outline-variant/20">
          <ToggleRow
            idPrefix="comprobantes"
            field="enviar_recibo_en_ventana"
            label="Enviar el recibo por el chat si se valida dentro de las 24 horas"
            description="Manda el recibo en PDF por el mismo chat en el que llegó el comprobante, en lugar del canal elegido arriba."
            form={form}
            setField={setField}
            disabled={!processing}
          />
        </ul>
        <p className="flex items-start gap-2 text-sm text-on-surface" role="status" aria-live="polite">
          <span className="material-symbols-outlined shrink-0 text-[18px] text-primary" aria-hidden="true">info</span>
          {receiptSummary(effectiveChannel, byChat)}
        </p>
      </Group>

      <Group title="Rechazo y archivos">
        <ul className="divide-y divide-outline-variant/20">
          <ToggleRow
            idPrefix="comprobantes"
            field="notificar_rechazo_comprobante"
            label="Avisar cuando se rechaza un comprobante"
            description="Le informa al socio el motivo del rechazo."
            form={form}
            setField={setField}
            disabled={!enabled}
          />
        </ul>
        <CompactField
          id="dias_retencion_comprobantes"
          label="Conservar las imágenes de los comprobantes"
          help="Después se borra el archivo y se conservan los datos leídos."
          error={errors.dias_retencion_comprobantes}
        >
          <div className="w-28">
            <IntegerInput
              id="dias_retencion_comprobantes"
              unit="días"
              maxLength={3}
              value={form.dias_retencion_comprobantes}
              onChange={(value) => setField('dias_retencion_comprobantes', value)}
              invalid={Boolean(errors.dias_retencion_comprobantes)}
            />
          </div>
        </CompactField>
      </Group>

      <ReplyMessageModal
        field={openReply}
        opened={Boolean(openReply)}
        initialValue={openReply ? form[openReply] : ''}
        error={openReply ? errors[openReply] : ''}
        onClose={() => setOpenReply(null)}
        onSave={(value) => setField(openReply, value)}
      />
    </SettingsSection>
  )
}

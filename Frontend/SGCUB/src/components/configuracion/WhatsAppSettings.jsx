import { useEffect, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { IntegerInput } from './formattedInputs'
import { BUTTON_CLASSES, SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, SettingsSection } from './settingsParts'
import WhatsAppIntegrationStatus from '../whatsapp/WhatsAppIntegrationStatus'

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

function ToggleRow({ field, label, description, form, setField, disabled = false, children }) {
  const id = `whatsapp-${field}`
  const checked = Boolean(form[field])
  return (
    <li className="flex flex-col gap-2 py-2.5">
      <div className="flex items-center gap-3">
        <input
          id={id}
          type="checkbox"
          className="h-4 w-4 shrink-0 cursor-pointer accent-primary disabled:cursor-not-allowed"
          checked={checked}
          disabled={disabled}
          onChange={(event) => setField(field, event.target.checked)}
          aria-describedby={`${id}-descripcion`}
        />
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <label htmlFor={id} className="cursor-pointer text-base font-medium text-on-surface">{label}</label>
          <p id={`${id}-descripcion`} className="text-sm text-on-surface-variant">{description}</p>
        </div>
      </div>
      {children && <div className="flex flex-wrap gap-2 pl-7">{children}</div>}
    </li>
  )
}

export default function WhatsAppSettings({ form, errors, setField, whatsapp }) {
  const [openReply, setOpenReply] = useState(null)
  const enabled = Boolean(form.whatsapp_habilitado)

  return (
    <SettingsSection icon="chat" title="Servicio de WhatsApp">
      <WhatsAppIntegrationStatus whatsapp={whatsapp} />

      <ul className="-my-2.5 divide-y divide-outline-variant/20">
        <ToggleRow
          field="whatsapp_habilitado"
          label="Habilitar el envío por WhatsApp"
          description="Permite elegir WhatsApp como canal de las notificaciones. Solo se envía a quienes aceptaron recibir mensajes del club."
          form={form}
          setField={setField}
        />
        <ToggleRow
          field="mostrar_whatsapp_en_notificar"
          label="Mostrar WhatsApp al notificar desde las tablas"
          description="Ofrece WhatsApp, además del email, al notificar cuotas, morosidad y documentación."
          form={form}
          setField={setField}
          disabled={!enabled}
        />
        <ToggleRow
          field="procesar_comprobantes_whatsapp"
          label="Procesar comprobantes recibidos por WhatsApp"
          description="Guarda los comprobantes de transferencia que llegan al número del club y los deja pendientes de aprobación en Finanzas."
          form={form}
          setField={setField}
          disabled={!enabled}
        >
          {Object.keys(REPLY_MESSAGES).map((field) => (
            <button
              key={field}
              type="button"
              className={SMALL_BUTTON_CLASSES.secondary}
              onClick={() => setOpenReply(field)}
              disabled={!enabled || !form.procesar_comprobantes_whatsapp}
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">edit_note</span>
              {REPLY_MESSAGES[field].title}
            </button>
          ))}
        </ToggleRow>
        <ToggleRow
          field="responder_al_recibir_comprobante"
          label="Responder apenas llega el comprobante"
          description="Si está desactivado, el aviso de recepción se envía solo si el comprobante sigue sin validar cuando faltan 30 minutos para que cierre la ventana de 24 horas."
          form={form}
          setField={setField}
          disabled={!enabled || !form.procesar_comprobantes_whatsapp}
        />
        <ToggleRow
          field="enviar_recibo_en_ventana"
          label="Enviar el recibo por el chat si se valida dentro de las 24 horas"
          description="Manda el recibo en PDF al número que envió el comprobante, sin plantilla, en lugar del canal de los pagos validados. Si la ventana ya cerró, el recibo sale por ese canal."
          form={form}
          setField={setField}
          disabled={!enabled || !form.procesar_comprobantes_whatsapp}
        />
        <ToggleRow
          field="notificar_rechazo_comprobante"
          label="Avisar cuando se rechaza un comprobante"
          description="Le informa al socio el motivo del rechazo."
          form={form}
          setField={setField}
          disabled={!enabled}
        />
      </ul>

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
        <CompactField id="whatsapp_limite_diario" label="Límite de destinatarios en 24 horas" error={errors.whatsapp_limite_diario}>
          <div className="w-36">
            <IntegerInput
              id="whatsapp_limite_diario"
              unit="mensajes"
              maxLength={6}
              value={form.whatsapp_limite_diario}
              onChange={(value) => setField('whatsapp_limite_diario', value)}
              invalid={Boolean(errors.whatsapp_limite_diario)}
            />
          </div>
        </CompactField>
        <CompactField id="whatsapp_reserva_critica" label="Reservados para comprobantes de pago" error={errors.whatsapp_reserva_critica}>
          <div className="w-36">
            <IntegerInput
              id="whatsapp_reserva_critica"
              unit="mensajes"
              maxLength={6}
              value={form.whatsapp_reserva_critica}
              onChange={(value) => setField('whatsapp_reserva_critica', value)}
              invalid={Boolean(errors.whatsapp_reserva_critica)}
            />
          </div>
        </CompactField>
        <CompactField
          id="minutos_espera_respuesta"
          label="Espera antes de responder"
          help="Junta los mensajes que la persona manda seguidos (texto y comprobante) y responde una sola vez. Con 0 responde enseguida."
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
              disabled={!enabled || !form.procesar_comprobantes_whatsapp}
            />
          </div>
        </CompactField>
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
      </div>
      <p className="text-sm text-on-surface-variant">
        Meta permite empezar con 250 destinatarios por día; el límite sube al verificar el negocio. Fuera de la ventana de 24 horas solo se pueden enviar plantillas aprobadas.
      </p>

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

import { useEffect, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { IntegerInput } from './formattedInputs'
import { BUTTON_CLASSES, SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, Notice, SettingsSection } from './settingsParts'

export const DEFAULT_RECEIPT_REPLY = '¡Gracias! Recibimos tu comprobante por ${monto}. Una vez validado, te enviaremos el recibo a tu correo electrónico.'
export const DEFAULT_NON_RECEIPT_REPLY = 'Este número es exclusivo para recibir comprobantes de transferencia. Para consultas comunicate con {telefono_club} o {email_club}.'

const REPLY_MESSAGES = {
  mensaje_respuesta_comprobante: {
    title: 'Respuesta al recibir un comprobante',
    description: 'Se envía apenas llega un comprobante legible. Es un mensaje de servicio: no usa plantilla y entra en el cupo gratuito.',
    defaultValue: DEFAULT_RECEIPT_REPLY,
    variables: ['{nombre}', '{monto}', '{club}'],
  },
  mensaje_respuesta_no_comprobante: {
    title: 'Respuesta a mensajes que no son comprobantes',
    description: 'Se envía como máximo una vez cada 12 horas a cada número, para cuidar el cupo gratuito.',
    defaultValue: DEFAULT_NON_RECEIPT_REPLY,
    variables: ['{telefono_club}', '{email_club}', '{club}'],
  },
}

const QUALITY_LABELS = {
  GREEN: { label: 'Alta', className: 'bg-emerald-50 text-emerald-700' },
  YELLOW: { label: 'Media', className: 'bg-amber-50 text-amber-800' },
  RED: { label: 'Baja', className: 'bg-red-50 text-red-700' },
}

const TEMPLATE_STATE_CLASSES = {
  APPROVED: 'bg-emerald-50 text-emerald-700',
  PENDING: 'bg-amber-50 text-amber-800',
  REJECTED: 'bg-red-50 text-red-700',
  PAUSED: 'bg-amber-50 text-amber-800',
  DISABLED: 'bg-slate-100 text-slate-600',
}

const FREE_SERVICE_QUOTA = 1000

const messagingLimitLabel = (limit) => {
  const value = typeof limit === 'object' && limit !== null ? limit.current_limit ?? limit.tier : limit
  if (!value) return '—'
  const match = String(value).match(/(\d+[KM]?)/)
  if (String(value).includes('UNLIMITED')) return 'Sin límite'
  return match ? `${match[1]} destinatarios por día` : String(value)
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

function StatusItem({ label, children }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="text-xs font-medium uppercase tracking-wider text-on-surface-variant">{label}</span>
      <span className="text-base text-on-surface">{children}</span>
    </div>
  )
}

function IntegrationStatus({ whatsapp }) {
  const { status, isLoading, isSyncing, error, reload, syncTemplates } = whatsapp

  if (isLoading && !status) {
    return <p className="text-sm text-on-surface-variant">Consultando el estado de WhatsApp...</p>
  }

  if (!status) {
    return <Notice tone="error">{error || 'No se pudo consultar el estado de WhatsApp.'}</Notice>
  }

  if (!status.configurado) {
    return (
      <Notice tone="warning">
        Faltan las credenciales de la API de WhatsApp en el servidor (variables WHATSAPP_ del archivo .env). Hasta configurarlas, todos los avisos salen por email.
      </Notice>
    )
  }

  const number = status.numero ?? {}
  const quality = QUALITY_LABELS[number.quality_rating]
  const templates = status.plantillas ?? []
  const approved = templates.filter((template) => template.estado === 'APPROVED').length

  return (
    <div className="flex flex-col gap-4">
      {error && <Notice tone="error">{error}</Notice>}
      {status.error && <Notice tone="error">{status.error}</Notice>}
      {(status.bloqueos ?? []).length > 0 && (
        <Notice tone="error">
          <p className="font-semibold">Meta tiene bloqueado el envío de mensajes de esta cuenta.</p>
          <ul className="mt-1 list-disc pl-5 text-sm">
            {status.bloqueos.map((problem) => (
              <li key={`${problem.entidad}-${problem.codigo}`}>{problem.descripcion} {problem.solucion}</li>
            ))}
          </ul>
        </Notice>
      )}
      {(status.alertas ?? []).map((alert) => <Notice key={alert} tone="warning">{alert}</Notice>)}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatusItem label="Número">
          {number.display_phone_number || '—'}
          {number.verified_name && <span className="block text-sm text-on-surface-variant">{number.verified_name}</span>}
        </StatusItem>
        <StatusItem label="Calidad">
          {quality ? (
            <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${quality.className}`}>{quality.label}</span>
          ) : '—'}
        </StatusItem>
        <StatusItem label="Límite de envíos">{messagingLimitLabel(number.whatsapp_business_manager_messaging_limit)}</StatusItem>
        <StatusItem label="Mensajes de servicio del mes">
          {status.servicio_mes} de {status.servicio_cupo_gratis ?? FREE_SERVICE_QUOTA} gratis
        </StatusItem>
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-semibold text-on-surface">
            Plantillas aprobadas: {approved} de {templates.length}
          </span>
          <div className="flex items-center gap-2">
            <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={reload} disabled={isLoading}>
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">refresh</span>
              Actualizar
            </button>
            <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={syncTemplates} disabled={isSyncing}>
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
              {isSyncing ? 'Sincronizando...' : 'Sincronizar plantillas'}
            </button>
          </div>
        </div>
        {templates.length > 0 && (
          <ul className="flex flex-col divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30">
            {templates.map((template) => (
              <li key={template.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="min-w-0">
                  <span className="font-mono text-on-surface">{template.nombre}</span>
                  <span className="ml-2 text-on-surface-variant">{template.uso_display || 'Sin uso asignado'}</span>
                </span>
                <span className="flex items-center gap-2">
                  <span className="text-xs text-on-surface-variant">{template.categoria_display}</span>
                  <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${TEMPLATE_STATE_CLASSES[template.estado] ?? TEMPLATE_STATE_CLASSES.DISABLED}`}>
                    {template.estado_display}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

export default function WhatsAppSettings({ form, errors, setField, whatsapp }) {
  const [openReply, setOpenReply] = useState(null)
  const enabled = Boolean(form.whatsapp_habilitado)

  return (
    <SettingsSection icon="chat" title="Servicio de WhatsApp">
      <IntegrationStatus whatsapp={whatsapp} />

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
          description="Lee los comprobantes de transferencia que llegan al número del club y los deja pendientes de aprobación."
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

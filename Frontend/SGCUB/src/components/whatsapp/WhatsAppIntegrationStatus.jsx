import { useState } from 'react'
import { SMALL_BUTTON_CLASSES } from '../configuracion/settingsForm'
import { Notice } from '../configuracion/settingsParts'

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

function StatusItem({ label, children }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="text-xs font-medium uppercase tracking-wider text-on-surface-variant">{label}</span>
      <span className="text-base text-on-surface">{children}</span>
    </div>
  )
}

export default function WhatsAppIntegrationStatus({ whatsapp }) {
  const { status, isLoading, isSyncing, error, reload, syncTemplates } = whatsapp
  const [showTemplates, setShowTemplates] = useState(false)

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
          <button
            type="button"
            onClick={() => setShowTemplates((open) => !open)}
            disabled={templates.length === 0}
            aria-expanded={showTemplates}
            aria-controls="whatsapp-templates"
            className="flex items-center gap-1 rounded-md text-sm font-semibold text-on-surface cursor-pointer hover:text-primary disabled:cursor-default disabled:hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
          >
            {templates.length > 0 && (
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{showTemplates ? 'expand_less' : 'expand_more'}</span>
            )}
            Plantillas aprobadas: {approved} de {templates.length}
          </button>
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
        {showTemplates && templates.length > 0 && (
          <ul id="whatsapp-templates" className="flex flex-col divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30">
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

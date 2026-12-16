import { useEffect, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { getPlantillasEmail, updatePlantillaEmail } from '../../api/comunicaciones'
import EmailPreview from '../comunicaciones/EmailPreview'
import { useVariableInsertion } from '../comunicaciones/mailVariables'
import { getErrorMessage } from '../personas/format'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import { BUTTON_CLASSES, SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, Notice, SettingsSection } from './settingsParts'

const SUBJECT_MAX_LENGTH = 150
const BODY_MAX_LENGTH = 3000
const SERVER_VARIABLES = new Set(['{nombre}', '{socio}', '{club}'])
const SAMPLE_VALUES = {
  '{periodo}': 'Marzo 2027',
  '{vencimiento}': '10/03/2027',
  '{cantidad}': '2',
  '{monto}': '58.000,00',
  '{detalle}': 'Apto Físico (vence el 20/03/2027, faltan 10 días)',
  '{enlace}': 'wa.me/5492210000000',
  '{texto}': 'Este sábado no hay entrenamiento por el feriado.',
}

const withSampleValues = (text) => (text || '').replace(/\{\w+\}/g, (token) => (SERVER_VARIABLES.has(token) ? token : SAMPLE_VALUES[token] ?? token))

function TemplateVariables({ variables, onInsert }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-on-surface-variant">Personalizar con:</span>
        {variables.map((variable) => (
          <button
            key={variable.token}
            type="button"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onInsert(variable.token)}
            aria-label={`Insertar ${variable.token}: ${variable.ayuda}`}
            title={variable.ayuda}
            className="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/5 px-2.5 py-1 font-mono text-sm font-medium text-primary transition-colors hover:bg-primary/10 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">add</span>
            {variable.token}
          </button>
        ))}
      </div>
      <p className="text-xs text-on-surface-variant">Pasá el mouse sobre cada variable para ver qué dato pone. Cada destinatario recibe los suyos.</p>
    </div>
  )
}

function TemplateModal({ template, onClose, onSaved }) {
  const [subject, setSubject] = useState(template.asunto)
  const [body, setBody] = useState(template.cuerpo)
  const [showPreview, setShowPreview] = useState(false)
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const { bind, insert } = useVariableInsertion({ subject: [subject, setSubject], body: [body, setBody] }, 'body')
  const changed = subject !== template.asunto || body !== template.cuerpo
  const isOriginal = subject === template.original.asunto && body === template.original.cuerpo

  const restore = () => {
    setSubject(template.original.asunto)
    setBody(template.original.cuerpo)
    setErrors({})
  }

  const save = async () => {
    setSaving(true)
    setErrors({})
    try {
      onSaved(await updatePlantillaEmail(template.uso, { asunto: subject, cuerpo: body }))
    } catch (requestError) {
      const data = requestError?.response?.data
      setErrors(data?.asunto || data?.cuerpo ? data : { general: getErrorMessage(requestError, 'No se pudo guardar la plantilla.') })
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal opened onClose={onClose} centered size="xl" title={<Text fw={700} size="xl">Plantilla de email: {template.nombre}</Text>}>
      <div className="flex flex-col gap-4">
        <div className="flex gap-2" role="tablist" aria-label="Modo de la plantilla">
          {[{ value: false, label: 'Editar', icon: 'edit' }, { value: true, label: 'Vista previa', icon: 'visibility' }].map((option) => (
            <button
              key={option.label}
              type="button"
              role="tab"
              aria-selected={showPreview === option.value}
              onClick={() => setShowPreview(option.value)}
              className={showPreview === option.value ? SMALL_BUTTON_CLASSES.primary : SMALL_BUTTON_CLASSES.secondary}
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{option.icon}</span>
              {option.label}
            </button>
          ))}
        </div>

        {showPreview ? (
          <EmailPreview asunto={withSampleValues(subject)} cuerpo={withSampleValues(body)} />
        ) : (
          <>
            <CompactField id="plantilla-email-asunto" label="Asunto" error={errors.asunto}>
              <input
                id="plantilla-email-asunto"
                className={compactInputClass(Boolean(errors.asunto))}
                maxLength={SUBJECT_MAX_LENGTH}
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                {...bind('subject')}
              />
            </CompactField>
            <CompactField id="plantilla-email-cuerpo" label="Texto del email" error={errors.cuerpo}>
              <textarea
                id="plantilla-email-cuerpo"
                rows={10}
                maxLength={BODY_MAX_LENGTH}
                className="w-full resize-y rounded-lg border border-outline-variant/60 bg-surface-container-lowest px-3 py-2 text-base text-on-surface transition-colors focus:border-primary focus:outline-none"
                value={body}
                onChange={(event) => setBody(event.target.value)}
                {...bind('body')}
              />
            </CompactField>
            <TemplateVariables variables={template.variables} onInsert={insert} />
            <p className="text-sm text-on-surface-variant">El email agrega solo el saludo final con la firma del club y los datos de contacto.</p>
          </>
        )}

        {errors.general && <Notice tone="error">{errors.general}</Notice>}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/30 pt-4">
          <button type="button" className={`${SMALL_BUTTON_CLASSES.link} disabled:cursor-default disabled:opacity-50`} onClick={restore} disabled={isOriginal}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">restart_alt</span>
            Restablecer el texto original
          </button>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" className={BUTTON_CLASSES.secondary} onClick={onClose} disabled={saving}>Cancelar</button>
            <button type="button" className={BUTTON_CLASSES.primary} onClick={save} disabled={saving || !changed}>
              {saving ? 'Guardando...' : 'Guardar plantilla'}
            </button>
          </div>
        </div>
      </div>
    </Modal>
  )
}

export default function EmailTemplatesSettings() {
  const [templates, setTemplates] = useState(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(null)
  const [savedName, setSavedName] = useState('')

  useEffect(() => {
    let active = true
    getPlantillasEmail()
      .then((data) => active && setTemplates(data))
      .catch((requestError) => active && setError(getErrorMessage(requestError, 'No se pudieron cargar las plantillas de email.')))
    return () => {
      active = false
    }
  }, [])

  const saved = (template) => {
    setTemplates((current) => current.map((item) => (item.uso === template.uso ? template : item)))
    setSavedName(template.nombre)
    setEditing(null)
  }

  return (
    <SettingsSection
      icon="forward_to_inbox"
      title="Plantillas de email"
      description="Textos de los avisos que se envían por email desde Nuevo envío. Cada plantilla se guarda por separado."
      flush
    >
      {error && <div className="px-6 py-4"><Notice tone="error">{error}</Notice></div>}
      {savedName && <div className="px-6 pt-4"><Notice tone="success">Se guardó la plantilla «{savedName}».</Notice></div>}
      {!templates && !error && (
        <SkeletonStatus label="Cargando plantillas de email..." className="px-6 py-4">
          <LineSkeletons count={4} className="flex flex-col gap-3" />
        </SkeletonStatus>
      )}
      {templates && (
        <ul className="divide-y divide-outline-variant/20">
          {templates.map((template) => (
            <li key={template.uso} className="flex flex-wrap items-center justify-between gap-3 px-6 py-3">
              <div className="flex min-w-0 flex-col">
                <span className="text-sm font-semibold text-on-surface">{template.nombre}</span>
                <span className="truncate text-sm text-on-surface-variant">Asunto: {template.asunto}</span>
              </div>
              <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={() => { setSavedName(''); setEditing(template) }}>
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">edit</span>
                Editar
              </button>
            </li>
          ))}
        </ul>
      )}
      {editing && <TemplateModal template={editing} onClose={() => setEditing(null)} onSaved={saved} />}
    </SettingsSection>
  )
}

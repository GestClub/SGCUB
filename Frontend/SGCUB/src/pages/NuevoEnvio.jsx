import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { getCategorias } from '../api/categorias'
import { getNoticeRecipients, getNoticeTypes } from '../api/comunicaciones'
import { getLigas } from '../api/ligas'
import NoticeConfirmModal from '../components/comunicaciones/NoticeConfirmModal'
import NoticeModelPreview from '../components/comunicaciones/NoticeModelPreview'
import NoticeRecipientsTable from '../components/comunicaciones/NoticeRecipientsTable'
import {
  ANNOUNCEMENT,
  ANNOUNCEMENT_MAX_LENGTH,
  CHANNELS,
  EMPTY_FILTERS,
  NOTICE_ICONS,
  SUBJECT_MAX_LENGTH,
  plural,
  recipientParams,
  rowKey,
  selectionPayload,
} from '../components/comunicaciones/newNotice'
import { OptionCard, SUBMIT_BUTTON_CLASS } from '../components/finanzas/formParts'
import { getErrorMessage } from '../components/personas/format'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_BODY_CLASS, PANEL_CLASS } from '../components/shared/panel'
import SectionHeading from '../components/shared/SectionHeading'
import { LineSkeletons, SkeletonStatus } from '../components/shared/Skeleton'
import { TEXT_BUTTON_CLASS } from '../components/shared/textButton'
import { claseInput } from '../components/socios/socioForm'
import { Campo } from '../components/socios/SocioFormFields'

const RELOAD_DELAY = 300

function useCatalogs() {
  const [catalogs, setCatalogs] = useState({ types: null, categories: [], leagues: [], error: '' })

  useEffect(() => {
    let active = true
    Promise.all([getNoticeTypes(), getCategorias(), getLigas()])
      .then(([types, categorias, ligas]) => {
        if (!active) return
        const categories = categorias
          .map((categoria) => ({ value: String(categoria.categoria_id), name: categoria.nombre, gender: categoria.genero ?? '' }))
          .sort((a, b) => a.name.localeCompare(b.name, 'es', { numeric: true }))
        setCatalogs({ types, categories, leagues: ligas, error: '' })
      })
      .catch((requestError) => active && setCatalogs((current) => ({ ...current, error: getErrorMessage(requestError, 'No se pudieron cargar los tipos de aviso.') })))
    return () => {
      active = false
    }
  }, [])

  return catalogs
}

function useRecipients(usage, filters) {
  const [state, setState] = useState({ key: '', data: null, error: '' })
  const [attempt, setAttempt] = useState(0)
  const key = usage ? JSON.stringify(recipientParams(usage, filters)) : ''

  useEffect(() => {
    if (!key) return undefined
    let active = true
    const timer = setTimeout(() => {
      getNoticeRecipients(JSON.parse(key))
        .then((data) => active && setState({ key, data, error: '' }))
        .catch((requestError) => active && setState({ key, data: null, error: getErrorMessage(requestError, 'No se pudieron cargar los destinatarios.') }))
    }, RELOAD_DELAY)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [key, attempt])

  const retry = useCallback(() => {
    setState({ key: '', data: null, error: '' })
    setAttempt((current) => current + 1)
  }, [])

  const isCurrent = state.key === key
  return {
    data: isCurrent ? state.data : null,
    error: isCurrent ? state.error : '',
    isLoading: Boolean(key) && !isCurrent,
    retry,
  }
}

function Step({ number, icon, title, children, actions }) {
  return (
    <section className={PANEL_CLASS} aria-labelledby={`paso-${number}`}>
      <SectionHeading id={`paso-${number}`} icon={icon} title={`${number}. ${title}`} actions={actions} />
      {children}
    </section>
  )
}

function NoticeTypeGroup({ title, description, types, channel, usage, onSelect }) {
  return (
    <div className="flex flex-col gap-2">
      <div>
        <p className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">{title}</p>
        <p className="text-sm text-on-surface-variant">{description}</p>
      </div>
      <div role="radiogroup" aria-label={title} className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {types.map((type) => {
          const reason = type.canales[channel]
          return (
            <OptionCard
              key={type.uso}
              icon={NOTICE_ICONS[type.uso]}
              title={type.nombre}
              description={reason}
              selected={usage === type.uso}
              disabled={Boolean(reason)}
              onSelect={() => onSelect(type.uso)}
            />
          )
        })}
      </div>
    </div>
  )
}

function AnnouncementComposer({ channel, model, text, onTextChange, subject, onSubjectChange }) {
  const values = { texto: channel === 'WHATSAPP' ? text.split(/\s+/).filter(Boolean).join(' ') : text.trim() }
  const shownModel = model && channel === 'MAIL' ? { ...model, asunto: subject.trim() || model.asunto } : model
  return (
    <div className={`${PANEL_BODY_CLASS} grid grid-cols-1 gap-5 border-t border-outline-variant/30 lg:grid-cols-2`}>
      <div className="flex flex-col gap-4">
        {channel === 'MAIL' && (
          <Campo id="comunicado-asunto" label="Asunto" opcional hint="(si lo dejás vacío se usa el de la plantilla)">
            <input
              id="comunicado-asunto"
              className={claseInput(false)}
              maxLength={SUBJECT_MAX_LENGTH}
              value={subject}
              onChange={(event) => onSubjectChange(event.target.value)}
            />
          </Campo>
        )}
        <Campo id="comunicado-texto" label="Texto del comunicado" requerido extra={<span className="text-sm text-outline font-normal tabular-nums">{text.length}/{ANNOUNCEMENT_MAX_LENGTH}</span>}>
          <textarea
            id="comunicado-texto"
            rows={6}
            maxLength={ANNOUNCEMENT_MAX_LENGTH}
            className={claseInput(false, '!h-auto py-2 resize-y')}
            value={text}
            onChange={(event) => onTextChange(event.target.value)}
          />
        </Campo>
        {channel === 'WHATSAPP' && (
          <p className="text-sm text-on-surface-variant">
            Meta no acepta saltos de línea dentro de la plantilla, así que se reemplazan por espacios. A quien le escribió al club en las últimas 24 horas le llega como mensaje común y conserva los saltos de línea.
          </p>
        )}
      </div>
      <NoticeModelPreview channel={channel} model={shownModel} values={values} />
    </div>
  )
}

export default function NuevoEnvio() {
  const { state } = useLocation()
  const initialChannel = CHANNELS.some((item) => item.value === state?.channel) ? state.channel : null
  const catalogs = useCatalogs()
  const [channel, setChannel] = useState(initialChannel)
  const [usage, setUsage] = useState(null)
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [selected, setSelected] = useState(() => new Map())
  const [text, setText] = useState('')
  const [subject, setSubject] = useState('')
  const [confirming, setConfirming] = useState(false)
  const recipients = useRecipients(usage, filters)

  const types = catalogs.types ?? []
  const utilityTypes = types.filter((type) => type.uso !== ANNOUNCEMENT)
  const announcementTypes = types.filter((type) => type.uso === ANNOUNCEMENT)
  const notice = types.find((type) => type.uso === usage)
  const selectedKeys = useMemo(() => new Set(selected.keys()), [selected])
  const rowsByKey = useMemo(() => new Map((recipients.data?.filas ?? []).map((row) => [rowKey(usage, row), row])), [recipients.data, usage])
  const missingText = usage === ANNOUNCEMENT && !text.trim()
  const canSend = Boolean(channel && usage && selected.size > 0 && !missingText)

  const chooseChannel = (value) => {
    setChannel(value)
    if (usage && types.find((type) => type.uso === usage)?.canales[value]) setUsage(null)
  }

  const chooseUsage = (value) => {
    if (value === usage) return
    setUsage(value)
    setSelected(new Map())
    setFilters((current) => ({ ...current, periodo: '' }))
  }

  const changeSelection = (keys) => {
    setSelected((current) => {
      const next = new Map()
      keys.forEach((key) => next.set(key, current.get(key) ?? rowsByKey.get(key)))
      return next
    })
  }

  const payload = () => ({
    canal: channel,
    uso: usage,
    ...selectionPayload(usage, [...selected.values()]),
    texto: usage === ANNOUNCEMENT ? text.trim() : '',
    asunto: usage === ANNOUNCEMENT && channel === 'MAIL' ? subject.trim() : '',
  })

  const sent = () => {
    setSelected(new Map())
    setText('')
    setSubject('')
  }

  const sendHint = !channel
    ? 'Elegí el medio.'
    : !usage
      ? 'Elegí el aviso.'
      : selected.size === 0
        ? 'Seleccioná al menos un destinatario.'
        : missingText
          ? 'Escribí el texto del comunicado.'
          : ''

  return (
    <div className="flex flex-col gap-5 pb-24">
      <PageHeader breadcrumb={[{ label: 'Comunicaciones' }, { label: 'Nuevo envío' }]} title="Nuevo envío" />

      {catalogs.error && <p role="alert" className="text-base text-error">{catalogs.error}</p>}

      <Step number={1} icon="forum" title="Medio">
        <div role="radiogroup" aria-label="Medio" className={`${PANEL_BODY_CLASS} grid grid-cols-1 gap-2 sm:grid-cols-2`}>
          {CHANNELS.map((option) => (
            <OptionCard
              key={option.value}
              icon={option.icon}
              title={option.label}
              description={option.description}
              selected={channel === option.value}
              onSelect={() => chooseChannel(option.value)}
            />
          ))}
        </div>
      </Step>

      {channel && (
        <Step number={2} icon="description" title="Aviso">
          {catalogs.types ? (
            <div className={`${PANEL_BODY_CLASS} flex flex-col gap-5`}>
              <NoticeTypeGroup
                title="Plantillas de utilidad"
                description="Avisos con texto armado: cada destinatario recibe sus propios datos."
                types={utilityTypes}
                channel={channel}
                usage={usage}
                onSelect={chooseUsage}
              />
              <NoticeTypeGroup
                title="Aviso personalizado"
                description={channel === 'WHATSAPP' ? 'Un texto propio para todos, con la plantilla de marketing.' : 'Un texto propio para todos.'}
                types={announcementTypes}
                channel={channel}
                usage={usage}
                onSelect={chooseUsage}
              />
            </div>
          ) : (
            <SkeletonStatus label="Cargando los tipos de aviso..." className={PANEL_BODY_CLASS}>
              <LineSkeletons count={3} className="flex flex-col gap-3" />
            </SkeletonStatus>
          )}
          {usage === ANNOUNCEMENT && (
            <AnnouncementComposer
              channel={channel}
              model={notice?.modelos[channel]}
              text={text}
              onTextChange={setText}
              subject={subject}
              onSubjectChange={setSubject}
            />
          )}
          {usage && usage !== ANNOUNCEMENT && notice?.modelos[channel] && (
            <div className={`${PANEL_BODY_CLASS} border-t border-outline-variant/30`}>
              <div className="max-w-2xl">
                <NoticeModelPreview channel={channel} model={notice.modelos[channel]} />
              </div>
            </div>
          )}
        </Step>
      )}

      {channel && usage && (
        <Step
          number={3}
          icon="group"
          title={`Destinatarios: ${notice?.nombre ?? ''}`}
          actions={recipients.data && <span className="text-sm text-on-surface-variant">{plural(recipients.data.total, 'resultado', 'resultados')}</span>}
        >
          <NoticeRecipientsTable
            key={usage}
            usage={usage}
            data={recipients.data}
            isLoading={recipients.isLoading}
            error={recipients.error}
            onRetry={recipients.retry}
            filters={{ ...filters, periodo: filters.periodo || recipients.data?.periodo || '' }}
            onFiltersChange={(changes) => setFilters((current) => ({ ...current, ...changes }))}
            categories={catalogs.categories}
            leagues={catalogs.leagues}
            selectedKeys={selectedKeys}
            onSelectionChange={changeSelection}
          />
        </Step>
      )}

      {channel && usage && (
        <div className="sticky bottom-0 z-10 -mx-1 flex flex-col gap-2 rounded-lg border border-outline-variant/30 bg-surface-container-lowest px-4 py-3 shadow-lg sm:flex-row sm:items-center">
          <p className="text-base text-on-surface" aria-live="polite">
            <strong className="tabular-nums">{selected.size.toLocaleString('es-AR')}</strong> {selected.size === 1 ? 'seleccionado' : 'seleccionados'}
            {sendHint && <span className="ml-2 text-sm text-on-surface-variant">{sendHint}</span>}
          </p>
          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            {selected.size > 0 && (
              <button type="button" onClick={() => setSelected(new Map())} className={`${TEXT_BUTTON_CLASS} h-10 text-base`}>
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
                Quitar selección
              </button>
            )}
            <button type="button" onClick={() => setConfirming(true)} disabled={!canSend} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">send</span>
              Enviar
            </button>
          </div>
        </div>
      )}

      {confirming && (
        <NoticeConfirmModal
          payload={payload()}
          noticeName={notice?.nombre ?? ''}
          onClose={() => setConfirming(false)}
          onSent={sent}
        />
      )}
    </div>
  )
}

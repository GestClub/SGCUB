import { useEffect, useState } from 'react'
import { Modal, MultiSelect, Text } from '@mantine/core'
import { createCuotaPause, previewCuotaPause } from '../../api/cuotas'
import { getErrorMessage } from '../personas/format'
import { claseInput } from '../socios/socioForm'
import { Campo, SelectConFlecha } from '../socios/SocioFormFields'
import { formatPeriod } from '../shared/periodFormat'
import { AuthorizerSelect, OptionCard, SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { formatCount, shiftPeriod } from './cuotaPeriod'

const PAUSE_MODES = { SOCIAL_ONLY: 'SoloSocial', NO_CUOTA: 'SinCuota' }

const MONTH_OPTIONS = 12
const REASON_MAX_LENGTH = 180
const INDEFINITE = 'indefinida'
const CHOSEN_MONTHS = 'meses'

const INITIAL_FORM = {
  mode: PAUSE_MODES.SOCIAL_ONLY,
  applyBenefits: true,
  duration: CHOSEN_MONTHS,
  months: [],
  from: '',
  reason: '',
  authorizer: '',
}

const plural = (count, singular, pluralForm) => `${formatCount(count)} ${count === 1 ? singular : pluralForm}`

const rangeLabel = (from, to) => (to ? `de ${formatPeriod(from)} a ${formatPeriod(to)}` : `desde ${formatPeriod(from)}, sin fecha de fin`)

const areConsecutive = (months) => months.every((month, index) => index === 0 || shiftPeriod(months[index - 1], 1) === month)

const monthsError = (form) => {
  if (form.duration === INDEFINITE) return ''
  if (!form.months.length) return 'Elegí al menos un mes.'
  return areConsecutive(form.months) ? '' : 'Elegí meses seguidos, sin saltear ninguno.'
}

const pauseRequest = (form) => ({
  modo: form.mode,
  periodo_desde: form.duration === INDEFINITE ? form.from : form.months[0],
  cantidad_periodos: form.duration === INDEFINITE ? null : form.months.length,
  aplicar_beneficios: form.mode === PAUSE_MODES.SOCIAL_ONLY && form.applyBenefits,
})

function RadioGroup({ label, children }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="text-base font-semibold text-on-surface">{label} <span className="text-error font-bold">*</span></span>
      <div role="radiogroup" aria-label={label} className="flex flex-col gap-2">{children}</div>
    </div>
  )
}

function PreviewSummary({ preview, mode }) {
  if (preview.loading) return <p className="text-base text-on-surface-variant">Calculando qué cuotas cambian...</p>
  if (preview.error) {
    return <p className="text-base text-error" role="alert">{preview.error}</p>
  }
  if (!preview.data) return null
  const { data } = preview
  const changed = mode === PAUSE_MODES.NO_CUOTA
    ? `Se ${data.cuotas_eliminadas === 1 ? 'elimina' : 'eliminan'} ${plural(data.cuotas_eliminadas, 'cuota ya generada', 'cuotas ya generadas')}.`
    : `Se ${data.cuotas_modificadas === 1 ? 'modifica' : 'modifican'} ${plural(data.cuotas_modificadas, 'cuota ya generada', 'cuotas ya generadas')}.`
  return (
    <div className="flex items-start gap-2.5 p-3 rounded-lg border bg-surface-container-low border-outline-variant/40 text-on-surface" role="status">
      <span className="material-symbols-outlined text-[20px] shrink-0 text-outline" aria-hidden="true">info</span>
      <div className="flex flex-col gap-1 text-base">
        <p>Períodos {rangeLabel(data.periodo_desde, data.periodo_hasta)}.</p>
        <p>{changed}</p>
        {data.cuotas_sin_cambios > 0 && (
          <p>{plural(data.cuotas_sin_cambios, 'cuota paga o con pagos no se modifica', 'cuotas pagas o con pagos no se modifican')}.</p>
        )}
        <p className="text-on-surface-variant">Los estados de socios y jugadores no cambian: al terminar la pausa se vuelve a cobrar como antes.</p>
      </div>
    </div>
  )
}

function PauseResult({ pause, result, inProgress }) {
  if (inProgress || !result) {
    return (
      <div className="flex items-start gap-2 text-base text-on-surface">
        <span className="material-symbols-outlined shrink-0 text-primary" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
        <div className="flex flex-col gap-1">
          <p>Pausa programada: <strong>{pause.descripcion}</strong>.</p>
          <p className="text-sm text-on-surface-variant">
            Se está aplicando en segundo plano. Podés cerrar esta ventana y seguir operando; la pantalla se actualizará al finalizar.
          </p>
        </div>
      </div>
    )
  }
  const lines = [
    result.cuotas_modificadas > 0 && plural(result.cuotas_modificadas, 'cuota modificada', 'cuotas modificadas'),
    result.cuotas_saldadas > 0 && plural(result.cuotas_saldadas, 'cuota quedó saldada por sus descuentos', 'cuotas quedaron saldadas por sus descuentos'),
    result.cuotas_eliminadas > 0 && plural(result.cuotas_eliminadas, 'cuota eliminada', 'cuotas eliminadas'),
    result.cuotas_sin_cambios > 0 && plural(result.cuotas_sin_cambios, 'cuota paga o con pagos sin cambios', 'cuotas pagas o con pagos sin cambios'),
  ].filter(Boolean)
  return (
    <div className="flex items-start gap-2 text-base text-on-surface">
      <span className="material-symbols-outlined shrink-0 text-emerald-700" style={{ fontSize: 20 }} aria-hidden="true">check_circle</span>
      <div className="flex flex-col gap-1">
        <p>Pausa programada: <strong>{pause.descripcion}</strong>.</p>
        {lines.map((line) => <p key={line}>{line}.</p>)}
      </div>
    </div>
  )
}

function PauseForm({ firstPeriod, onDone, onCancel }) {
  const [form, setForm] = useState({ ...INITIAL_FORM, from: firstPeriod })
  const [preview, setPreview] = useState({ loading: false, error: '', data: null })
  const [showErrors, setShowErrors] = useState(false)
  const [saving, setSaving] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const set = (field) => (value) => setForm((current) => ({ ...current, [field]: value }))
  const periodsError = monthsError(form)
  const previewKey = periodsError ? '' : JSON.stringify(pauseRequest(form))

  useEffect(() => {
    if (!previewKey) return undefined
    let active = true
    setPreview({ loading: true, error: '', data: null })
    previewCuotaPause(JSON.parse(previewKey))
      .then((data) => active && setPreview({ loading: false, error: '', data }))
      .catch((error) => active && setPreview({ loading: false, error: getErrorMessage(error, 'No se pudo calcular qué cuotas cambian.'), data: null }))
    return () => { active = false }
  }, [previewKey])

  const errors = {
    months: periodsError,
    reason: form.reason.trim() ? '' : 'Indicá el motivo.',
    authorizer: form.authorizer ? '' : 'Elegí quién autoriza.',
  }

  const submit = async (event) => {
    event.preventDefault()
    setShowErrors(true)
    if (Object.values(errors).some(Boolean) || preview.error) return
    setSaving(true)
    setSubmitError('')
    try {
      onDone(await createCuotaPause({ ...pauseRequest(form), motivo: form.reason.trim(), autorizado_por: form.authorizer }))
    } catch (error) {
      setSubmitError(getErrorMessage(error, 'No se pudo pausar el cobro de cuotas.'))
      setSaving(false)
    }
  }

  const monthOptions = Array.from({ length: MONTH_OPTIONS }, (_, index) => shiftPeriod(firstPeriod, index))

  return (
    <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
      <RadioGroup label="Qué se cobra">
        <OptionCard
          icon="person"
          title="Solo la cuota social"
          description="A los jugadores no se les cobra la cuota deportiva."
          selected={form.mode === PAUSE_MODES.SOCIAL_ONLY}
          onSelect={() => set('mode')(PAUSE_MODES.SOCIAL_ONLY)}
        />
        <OptionCard
          icon="block"
          title="No se cobra la cuota"
          description="No se generan cuotas en esos períodos."
          selected={form.mode === PAUSE_MODES.NO_CUOTA}
          onSelect={() => set('mode')(PAUSE_MODES.NO_CUOTA)}
        />
      </RadioGroup>

      {form.mode === PAUSE_MODES.SOCIAL_ONLY && (
        <RadioGroup label="Becas y descuentos en esos períodos">
          <OptionCard
            icon="percent"
            title="Aplicarlos igualmente"
            description="Se calculan sobre la cuota social. Si un descuento la supera, la cuota queda saldada."
            selected={form.applyBenefits}
            onSelect={() => set('applyBenefits')(true)}
          />
          <OptionCard
            icon="pause_circle"
            title="Detenerlos"
            description="Se cobra la cuota social completa. Al terminar la pausa vuelven a aplicarse."
            selected={!form.applyBenefits}
            onSelect={() => set('applyBenefits')(false)}
          />
        </RadioGroup>
      )}

      <RadioGroup label="Duración">
        <OptionCard
          icon="calendar_month"
          title="Meses elegidos"
          description="Elegí de la lista los meses en que se pausa el cobro."
          selected={form.duration === CHOSEN_MONTHS}
          onSelect={() => set('duration')(CHOSEN_MONTHS)}
        />
        <OptionCard
          icon="all_inclusive"
          title="Indefinida"
          description="Sigue hasta que reanudes el cobro normal."
          selected={form.duration === INDEFINITE}
          onSelect={() => set('duration')(INDEFINITE)}
        />
      </RadioGroup>

      {form.duration === CHOSEN_MONTHS ? (
        <Campo id="pause-months" label="Meses" requerido error={showErrors || form.months.length ? errors.months : ''}>
          <MultiSelect
            id="pause-months"
            aria-label="Meses"
            placeholder={form.months.length ? '' : 'Elegí los meses'}
            data={monthOptions.map((period) => ({ value: period, label: formatPeriod(period) }))}
            value={form.months}
            onChange={(values) => set('months')([...values].sort())}
            error={Boolean((showErrors || form.months.length) && errors.months)}
            clearable
          />
        </Campo>
      ) : (
        <Campo id="pause-from" label="Desde" requerido>
          <SelectConFlecha id="pause-from" value={form.from} onChange={(event) => set('from')(event.target.value)}>
            {monthOptions.map((period) => <option key={period} value={period}>{formatPeriod(period)}</option>)}
          </SelectConFlecha>
        </Campo>
      )}

      {!periodsError && <PreviewSummary preview={preview} mode={form.mode} />}

      <Campo
        id="pause-reason"
        label="Motivo"
        requerido
        extra={<span className="text-sm text-outline font-normal">{form.reason.length}/{REASON_MAX_LENGTH}</span>}
        error={showErrors ? errors.reason : ''}
      >
        <textarea
          id="pause-reason"
          value={form.reason}
          onChange={(event) => set('reason')(event.target.value)}
          maxLength={REASON_MAX_LENGTH}
          rows={2}
          aria-invalid={(showErrors && Boolean(errors.reason)) || undefined}
          className={claseInput(showErrors && Boolean(errors.reason), 'h-auto py-2.5 resize-none')}
        />
      </Campo>

      <Campo id="pause-authorizer" label="Autorizado por" requerido error={showErrors ? errors.authorizer : ''}>
        <AuthorizerSelect id="pause-authorizer" value={form.authorizer} onChange={set('authorizer')} invalid={showErrors && Boolean(errors.authorizer)} />
      </Campo>

      {submitError && <p className="text-base text-error" role="alert">{submitError}</p>}

      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
        <button type="button" onClick={onCancel} disabled={saving} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Cancelar</button>
        <button type="submit" disabled={saving || preview.loading || Boolean(preview.error)} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{saving ? 'progress_activity' : 'pause_circle'}</span>
          {saving ? 'Guardando...' : 'Pausar cuotas'}
        </button>
      </div>
    </form>
  )
}

function PauseCuotasModal({ opened, firstPeriod, onClose, onPaused }) {
  const [done, setDone] = useState(null)

  const close = () => {
    setDone(null)
    onClose()
  }

  const finish = (response) => {
    setDone(response)
    onPaused()
  }

  return (
    <Modal opened={opened} onClose={close} title={<Text fw={700} size="xl">Pausar cuotas</Text>} centered size="lg">
      {done ? (
        <div className="flex flex-col gap-4">
          <PauseResult pause={done.pausa} result={done.resultado} inProgress={done.en_proceso} />
          <div className="flex justify-end pt-2">
            <button type="button" onClick={close} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>Cerrar</button>
          </div>
        </div>
      ) : (
        opened && firstPeriod && <PauseForm firstPeriod={firstPeriod} onDone={finish} onCancel={close} />
      )}
    </Modal>
  )
}

export default PauseCuotasModal

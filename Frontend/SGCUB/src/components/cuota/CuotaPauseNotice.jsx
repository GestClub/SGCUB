import { useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { resumeCuotaPause } from '../../api/cuotas'
import { getErrorMessage } from '../personas/format'
import { claseInput } from '../socios/socioForm'
import { Campo, SelectConFlecha } from '../socios/SocioFormFields'
import { formatPeriod } from '../shared/periodFormat'
import { SecondaryButton } from '../personas/tabs/parts'
import { AuthorizerSelect, SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { shiftPeriod } from './cuotaPeriod'

const REASON_MAX_LENGTH = 180
const MAX_OPTIONS = 12

const STATUS_LABELS = { Activa: 'En curso', Programada: 'Programada' }

const resumeOptions = (pause, firstPeriod) => {
  const start = pause.periodo_desde > firstPeriod ? pause.periodo_desde : firstPeriod
  const options = []
  for (let period = start; options.length < MAX_OPTIONS; period = shiftPeriod(period, 1)) {
    if (pause.periodo_hasta && period > pause.periodo_hasta) break
    options.push(period)
  }
  return options
}

function ResumeForm({ pause, firstPeriod, onDone, onCancel }) {
  const options = resumeOptions(pause, firstPeriod)
  const [period, setPeriod] = useState(options[0] ?? '')
  const [reason, setReason] = useState('')
  const [authorizer, setAuthorizer] = useState('')
  const [showErrors, setShowErrors] = useState(false)
  const [saving, setSaving] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const cancelsAll = period <= pause.periodo_desde

  const errors = {
    reason: reason.trim() ? '' : 'Indicá el motivo.',
    authorizer: authorizer ? '' : 'Elegí quién autoriza.',
  }

  const submit = async (event) => {
    event.preventDefault()
    setShowErrors(true)
    if (errors.reason || errors.authorizer || !period) return
    setSaving(true)
    setSubmitError('')
    try {
      await resumeCuotaPause(pause.pausa_cuotas_id, { periodo: period, motivo: reason.trim(), autorizado_por: authorizer })
      onDone(cancelsAll)
    } catch (error) {
      setSubmitError(getErrorMessage(error, 'No se pudo reanudar el cobro normal.'))
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
      <p className="text-base text-on-surface-variant">
        Pausa vigente: <strong className="text-on-surface">{pause.descripcion}</strong>.
      </p>

      <Campo id="resume-period" label="Se cobra normal desde" requerido>
        <SelectConFlecha id="resume-period" value={period} onChange={(event) => setPeriod(event.target.value)}>
          {options.map((option) => <option key={option} value={option}>{formatPeriod(option)}</option>)}
        </SelectConFlecha>
      </Campo>

      <p className="text-base text-on-surface">
        {cancelsAll
          ? 'Se cancela la pausa completa.'
          : `Los períodos hasta ${formatPeriod(shiftPeriod(period, -1))} quedan como están.`}
        {' '}Las cuotas sin pagos vuelven a cobrarse completas, con sus becas y descuentos, según el estado actual de cada socio y jugador.
      </p>

      <Campo
        id="resume-reason"
        label="Motivo"
        requerido
        extra={<span className="text-sm text-outline font-normal">{reason.length}/{REASON_MAX_LENGTH}</span>}
        error={showErrors ? errors.reason : ''}
      >
        <textarea
          id="resume-reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          maxLength={REASON_MAX_LENGTH}
          rows={2}
          aria-invalid={(showErrors && Boolean(errors.reason)) || undefined}
          className={claseInput(showErrors && Boolean(errors.reason), 'h-auto py-2.5 resize-none')}
        />
      </Campo>

      <Campo id="resume-authorizer" label="Autorizado por" requerido error={showErrors ? errors.authorizer : ''}>
        <AuthorizerSelect id="resume-authorizer" value={authorizer} onChange={setAuthorizer} invalid={showErrors && Boolean(errors.authorizer)} />
      </Campo>

      {submitError && <p className="text-base text-error" role="alert">{submitError}</p>}

      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
        <button type="button" onClick={onCancel} disabled={saving} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Volver</button>
        <button type="submit" disabled={saving || !period} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{saving ? 'progress_activity' : 'play_circle'}</span>
          {saving ? 'Guardando...' : 'Reanudar cobro normal'}
        </button>
      </div>
    </form>
  )
}

function processingCopy(pause) {
  if (pause.estado_actual === 'Cancelada') {
    return {
      title: 'Procesando cancelación de pausa de cuotas:',
      detail: 'Restableciendo el cobro normal en segundo plano. Esta pantalla se refrescará al finalizar.',
    }
  }
  if (pause.fecha_reanudacion) {
    return {
      title: 'Procesando reanudación de cuotas:',
      detail: 'Restableciendo el cobro normal en segundo plano. Esta pantalla se refrescará al finalizar.',
    }
  }
  return {
    title: 'Procesando pausa de cuotas:',
    detail: 'Actualizando cuotas en segundo plano. Esta pantalla se refrescará al finalizar.',
  }
}

function CuotaPauseNotice({ pauses, firstPeriod, inProgress, onResumed }) {
  const [resuming, setResuming] = useState(null)
  if (!pauses?.length) return null

  const done = (cancelled) => {
    setResuming(null)
    onResumed(cancelled)
  }

  return (
    <>
      {pauses.map((pause) => {
        const processing = pause.en_proceso ? processingCopy(pause) : null
        return (
          <div
            key={pause.pausa_cuotas_id}
            className="flex flex-col sm:flex-row sm:items-center gap-3 p-4 bg-primary/5 border border-primary/30 rounded-md text-on-surface"
            role="status"
          >
            <span
              className={`material-symbols-outlined text-[20px] shrink-0 text-primary ${pause.en_proceso ? 'animate-spin' : ''}`}
              aria-hidden="true"
            >
              {pause.en_proceso ? 'progress_activity' : 'pause_circle'}
            </span>
            <div className="flex-1 flex flex-col gap-0.5 text-base">
              <p>
                <strong>
                  {processing
                    ? processing.title
                    : `Pausa de cuotas ${STATUS_LABELS[pause.estado_actual]?.toLowerCase() ?? ''}:`}
                </strong>{' '}
                {pause.descripcion}.
              </p>
              <p className="text-sm text-on-surface-variant">
                {processing
                  ? processing.detail
                  : `Motivo: "${pause.motivo}" · Autorizó: ${pause.autorizado_por || '—'}`}
              </p>
            </div>
            {!pause.en_proceso && resumeOptions(pause, firstPeriod).length > 0 && (
              <SecondaryButton icon="play_circle" onClick={() => setResuming(pause)} disabled={inProgress}>
                Reanudar cobro normal
              </SecondaryButton>
            )}
          </div>
        )
      })}
      <Modal
        opened={Boolean(resuming)}
        onClose={() => setResuming(null)}
        title={<Text fw={700} size="xl">Reanudar cobro normal</Text>}
        centered
      >
        {resuming && <ResumeForm pause={resuming} firstPeriod={firstPeriod} onDone={done} onCancel={() => setResuming(null)} />}
      </Modal>
    </>
  )
}

export default CuotaPauseNotice

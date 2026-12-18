import { forwardRef, useEffect, useMemo, useState } from 'react'
import { Checkbox, Modal, MultiSelect, Select, Text, Textarea } from '@mantine/core'
import { obtenerComprobantePdfBlob } from '../../api/comprobantes'
import { approveWhatsAppReceipt, discardWhatsAppReceipt, getWhatsAppReceiptAllocation, getWhatsAppReceiptSuggestedAmount, rejectWhatsAppReceipt } from '../../api/whatsapp'
import useClubName from '../../hooks/useClubName'
import { openWhatsAppChat } from '../../utils/whatsapp'
import ViewFinancesButton from '../finanzas/ViewFinancesButton'
import WhatsAppComprobanteButton, { WhatsAppIcon } from '../finanzas/WhatsAppComprobanteButton'
import { AmountInput, SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import SocioPicker from '../finanzas/SocioPicker'
import { formatAmount, formatDate, formatReceiptPhone, getErrorMessage } from '../personas/format'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import { formatPeriod } from '../shared/periodFormat'
import { claseInput } from '../socios/socioForm'
import { Campo } from '../socios/SocioFormFields'
import ReceiptFilePreview from './ReceiptFilePreview'
import { amountValue, isPending, nameSearchText, senderName, todayInput } from './whatsappReceipts'

const voucherNumber = (numero) => String(numero).padStart(8, '0')

function DataLine({ label, children }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-3 text-sm">
      <span className="text-on-surface-variant">{label}</span>
      <span className="text-on-surface text-right">{children || '—'}</span>
    </div>
  )
}

function Notice({ icon = 'warning', children }) {
  return (
    <p className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900">
      <span className="material-symbols-outlined shrink-0 text-amber-700" style={{ fontSize: 18 }} aria-hidden="true">{icon}</span>
      {children}
    </p>
  )
}

function Warnings({ items }) {
  if (!items?.length) return null
  return (
    <div className="flex flex-col gap-1">
      {items.map((item) => <Notice key={item}>{item}</Notice>)}
    </div>
  )
}

function Observations({ items }) {
  if (!items?.length) return null
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-sm font-semibold text-on-surface">Observaciones del remitente</p>
      <ul className="flex flex-col gap-1.5">
        {items.map((text, index) => (
          <li key={index} className="whitespace-pre-line rounded-lg border border-outline-variant/30 bg-surface-container-low px-3 py-2 text-sm text-on-surface">
            {text}
          </li>
        ))}
      </ul>
    </div>
  )
}

const dateProblem = (date, maxDate) => {
  if (!date) return 'Ingresá la fecha.'
  if (maxDate && date > maxDate) return `No puede ser posterior al ${formatDate(maxDate)}, el día en que se envió el comprobante.`
  return ''
}

function OperationFields({ amount, amountHint, onAmountChange, date, maxDate, onDateChange, number, onNumberChange, showErrors, disabled }) {
  const amountError = showErrors && !amountValue(amount) ? 'Ingresá el monto.' : ''
  const dateError = showErrors ? dateProblem(date, maxDate) : ''
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <Campo id="comprobante-monto" label="Monto" requerido error={amountError}>
        <AmountInput id="comprobante-monto" value={amount} onChange={onAmountChange} invalid={Boolean(amountError)} disabled={disabled} />
        {amountHint && <p className="text-sm text-on-surface-variant">{amountHint}</p>}
      </Campo>
      <Campo id="comprobante-fecha" label="Fecha de operación" requerido error={dateError}>
        <input
          id="comprobante-fecha"
          type="date"
          value={date}
          max={maxDate || undefined}
          onChange={(event) => onDateChange(event.target.value)}
          aria-invalid={Boolean(dateError) || undefined}
          className={claseInput(Boolean(dateError))}
          disabled={disabled}
        />
      </Campo>
      <Campo id="comprobante-numero" label="N° de operación" opcional>
        <input
          id="comprobante-numero"
          type="text"
          maxLength={100}
          value={number}
          onChange={(event) => onNumberChange(event.target.value)}
          className={claseInput(false)}
          disabled={disabled}
        />
      </Campo>
    </div>
  )
}

const SuggestionItem = forwardRef(function SuggestionItem({ label, description, ...others }, ref) {
  return (
    <div ref={ref} {...others}>
      <p className="font-semibold">{label}</p>
      {description && <p className="text-xs opacity-80">{description}</p>}
    </div>
  )
})

const socioOption = (socio, description) => ({ value: String(socio.socio_id), label: socio.nombre, description })

function SocioSelection({ suggestions, searchText, selected, onChange, multiple, onMultipleChange, showErrors, disabled }) {
  const phoneMatches = suggestions.filter((suggestion) => suggestion.por_telefono)
  const nameMatches = suggestions.filter((suggestion) => suggestion.por_nombre)
  const [searching, setSearching] = useState(Boolean(searchText))
  const options = useMemo(() => [
    ...suggestions.map((suggestion) => socioOption(suggestion, suggestion.motivos.join(' · '))),
    ...selected
      .filter((socio) => !suggestions.some((suggestion) => suggestion.socio_id === socio.socio_id))
      .map((socio) => socioOption(socio, 'Elegido desde la búsqueda')),
  ], [suggestions, selected])
  const toSocio = (value) => {
    const option = options.find((item) => item.value === value)
    return { socio_id: Number(value), nombre: option?.label ?? '' }
  }
  const showPicker = searching || options.length === 0
  const error = showErrors && selected.length === 0 ? 'Elegí a quién imputarle el pago.' : undefined
  const label = multiple ? 'Socios o jugadores' : 'Socio o jugador'

  const pick = (socio) => {
    const option = { socio_id: socio.socio_id, nombre: `${socio.nombre} ${socio.apellido}`.trim() }
    const already = selected.some((item) => item.socio_id === option.socio_id)
    if (!already) onChange(multiple ? [...selected, option] : [option])
    setSearching(false)
  }

  const toggleMultiple = (checked) => {
    onMultipleChange(checked)
    if (!checked && selected.length > 1) onChange(selected.slice(0, 1))
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-on-surface">
          {label}<span className="text-error font-bold"> *</span>
        </p>
        <Checkbox
          label="El pago corresponde a más de un socio"
          checked={multiple}
          onChange={(event) => toggleMultiple(event.currentTarget.checked)}
          disabled={disabled}
        />
      </div>
      {nameMatches.length > 1 && (
        <p className="text-sm text-on-surface-variant">El mensaje nombra a varios socios o jugadores. Elegí a quién corresponde el pago.</p>
      )}
      {nameMatches.length === 0 && phoneMatches.length > 1 && (
        <p className="text-sm text-on-surface-variant">El número es de un familiar asociado a varios socios o jugadores. Elegí a quién corresponde el pago.</p>
      )}
      {options.length > 0 && (multiple ? (
        <MultiSelect
          aria-label={label}
          placeholder={selected.length ? '' : 'Elegí los socios'}
          data={options}
          value={selected.map((socio) => String(socio.socio_id))}
          onChange={(values) => onChange(values.map(toSocio))}
          itemComponent={SuggestionItem}
          error={error}
          disabled={disabled}
        />
      ) : (
        <Select
          aria-label={label}
          placeholder="Elegí el socio"
          data={options}
          value={selected[0] ? String(selected[0].socio_id) : null}
          onChange={(value) => onChange(value ? [toSocio(value)] : [])}
          itemComponent={SuggestionItem}
          clearable
          error={error}
          disabled={disabled}
        />
      ))}
      {showPicker ? (
        <div className="flex flex-col gap-1.5">
          <SocioPicker compact includeInactive initialQuery={searchText} onSelect={pick} />
          {options.length > 0 && (
            <button type="button" onClick={() => setSearching(false)} disabled={disabled} className="self-start text-sm font-semibold text-primary hover:underline cursor-pointer">
              Cancelar búsqueda
            </button>
          )}
          {options.length === 0 && error && <p className="text-sm text-error font-medium">{error}</p>}
        </div>
      ) : (
        <button type="button" onClick={() => setSearching(true)} disabled={disabled} className="self-start text-sm font-semibold text-primary hover:underline cursor-pointer">
          {multiple ? 'Agregar otro socio' : 'Buscar otro socio'}
        </button>
      )}
    </div>
  )
}

function useSuggestedAmount(socioIds, date) {
  const key = socioIds.length > 0 && date ? `${socioIds.join(',')}|${date}` : ''
  const [state, setState] = useState({ key: '', data: null })

  useEffect(() => {
    if (!key) return undefined
    let active = true
    const [ids, paidOn] = key.split('|')
    getWhatsAppReceiptSuggestedAmount(ids.split(','), paidOn)
      .then((data) => active && setState({ key, data }))
      .catch(() => active && setState({ key, data: null }))
    return () => {
      active = false
    }
  }, [key])

  return key && state.key === key ? state.data : null
}

const suggestionHint = (suggestion) => {
  const cuotas = suggestion?.cuotas ?? []
  if (cuotas.length === 0) return ''
  if (cuotas.length === 1) return `Valor de la cuota de ${formatPeriod(cuotas[0].periodo)} a la fecha de la transferencia.`
  return 'Suma de la cuota más antigua de cada socio a la fecha de la transferencia.'
}

function useAllocation(socioIds, amount, date) {
  const key = socioIds.length > 0 && amount ? `${socioIds.join(',')}|${amount}|${date}` : ''
  const [state, setState] = useState({ key: '', data: null, error: '' })

  useEffect(() => {
    if (!key) return undefined
    let active = true
    const [ids, value, paidOn] = key.split('|')
    const timer = setTimeout(() => {
      getWhatsAppReceiptAllocation(ids.split(','), value, paidOn || undefined)
        .then((data) => active && setState({ key, data, error: '' }))
        .catch((requestError) => active && setState({ key, data: null, error: getErrorMessage(requestError, 'No se pudo calcular la imputación.') }))
    }, 300)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [key])

  if (!key) return { data: null, error: '', loading: false }
  if (state.key !== key) return { data: null, error: '', loading: true }
  return { data: state.data, error: state.error, loading: false }
}

function AllocationPreview({ allocation, multiple }) {
  const { data, error, loading } = allocation
  if (error) return <p role="alert" className="text-sm text-error">{error}</p>
  if (loading) {
    return (
      <SkeletonStatus label="Calculando la imputación...">
        <LineSkeletons count={2} className="flex flex-col gap-2" />
      </SkeletonStatus>
    )
  }
  if (!data) return null
  const surplus = Number(data.sobrante)

  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface">Se va a imputar</p>
      <ul className="flex flex-col divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30">
        {data.socios.map((part) => (
          <li key={part.socio_id} className="flex flex-col gap-1 px-3 py-2">
            {multiple && (
              <div className="flex justify-between gap-3">
                <span className="font-semibold text-on-surface">{part.nombre}</span>
                <span className="font-semibold tabular-nums text-on-surface">{formatAmount(part.monto)}</span>
              </div>
            )}
            {part.cuotas.length === 0 ? (
              <p className="text-sm text-on-surface-variant">No se le imputa ninguna cuota.</p>
            ) : (
              part.cuotas.map((cuota) => (
                <div key={cuota.cuota_id} className="flex flex-wrap justify-between gap-x-3 text-sm">
                  <span className="text-on-surface">
                    {formatPeriod(cuota.periodo)}
                    <span className="text-on-surface-variant">{cuota.completa ? ' · completa' : ' · pago parcial'}</span>
                    {Number(cuota.recargos_quitados) > 0 && (
                      <span className="text-on-surface-variant"> · sin recargos de {formatAmount(cuota.recargos_quitados)}, pagó en término</span>
                    )}
                  </span>
                  <span className="tabular-nums text-on-surface-variant">
                    {cuota.completa ? formatAmount(cuota.aplicado) : `${formatAmount(cuota.aplicado)} de ${formatAmount(cuota.pendiente)}`}
                  </span>
                </div>
              ))
            )}
          </li>
        ))}
      </ul>
      {surplus > 0 && (
        <p role="alert" className="text-sm text-error font-medium">
          El monto supera la deuda {multiple ? 'de los socios elegidos' : 'del socio'} por {formatAmount(surplus)}. Revisá el monto o agregá otro socio.
        </p>
      )}
    </div>
  )
}

function ViewVoucherButton({ voucherId }) {
  const [opening, setOpening] = useState(false)
  const [error, setError] = useState('')

  const open = async () => {
    const tab = window.open('', '_blank')
    setOpening(true)
    setError('')
    try {
      const url = URL.createObjectURL(await obtenerComprobantePdfBlob(voucherId))
      if (tab) tab.location.href = url
      else window.open(url, '_blank')
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch {
      tab?.close()
      setError('No se pudo abrir el recibo.')
    } finally {
      setOpening(false)
    }
  }

  return (
    <div className="flex flex-col items-start gap-1.5">
      <button type="button" onClick={open} disabled={opening} className={SECONDARY_BUTTON_CLASS}>
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">picture_as_pdf</span>
        {opening ? 'Abriendo...' : 'Ver recibo'}
      </button>
      {error && <p className="text-sm text-error" role="alert">{error}</p>}
    </div>
  )
}

const approvedVouchers = (receipt) => (receipt.estado === 'APROBADO' ? receipt.recibos || [] : [])

function SendVoucherButton({ voucher, clubName, variant }) {
  return (
    <WhatsAppComprobanteButton
      socio={voucher.socio_detalle}
      comprobanteId={voucher.id}
      comprobanteCodigo={voucher.codigo}
      montoTotal={voucher.monto}
      clubNombre={clubName}
      variant={variant}
    />
  )
}

function ResolvedSummary({ receipt, clubName, onClose }) {
  const vouchers = receipt.recibos || []
  if (receipt.estado === 'NO_ES_COMPROBANTE') {
    return (
      <p className="text-base text-on-surface">
        Marcado como «No es un comprobante» por {receipt.resuelto_por_nombre || 'el sistema'} el {formatDate(receipt.resuelto_en)}.
      </p>
    )
  }
  if (receipt.estado !== 'APROBADO') {
    return (
      <p className="text-base text-on-surface">
        Rechazado por {receipt.resuelto_por_nombre || 'el sistema'} el {formatDate(receipt.resuelto_en)}. Motivo: {receipt.motivo_rechazo}
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="text-base text-on-surface">
        Aprobado por {receipt.resuelto_por_nombre || 'el sistema'} el {formatDate(receipt.resuelto_en)}.
      </p>
      {vouchers.length > 0 && (
        <ul className="flex flex-col divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30">
          {vouchers.map((voucher) => (
            <li key={voucher.id} className="flex flex-col gap-3 px-3 py-3">
              <span className="flex flex-col">
                <span className="text-on-surface">Recibo N° <strong>{voucherNumber(voucher.numero)}</strong></span>
                <span className="text-sm text-on-surface-variant">{voucher.socio} · {formatAmount(voucher.monto)}</span>
              </span>
              <div className="flex flex-wrap items-start gap-2">
                <ViewVoucherButton voucherId={voucher.id} />
                <ViewFinancesButton socio={{ socio_id: voucher.socio_id }} onNavigate={onClose} />
                {vouchers.length > 1 && <SendVoucherButton voucher={voucher} clubName={clubName} variant="secondary" />}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ConversationButton({ phone, clubName }) {
  const open = () => openWhatsAppChat({
    phone: `+${phone}`,
    message: `¡Hola! Te escribimos de ${clubName} por el comprobante que nos enviaste.`,
  })
  const title = phone ? `Escribirle por WhatsApp a ${formatReceiptPhone(`+${phone}`)}` : 'El remitente no compartió su número de teléfono'
  return (
    <button
      type="button"
      onClick={open}
      disabled={!phone}
      title={title}
      aria-label={title}
      className={`inline-flex h-10 min-w-[125px] shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md px-4 text-base font-semibold text-white transition-colors ${phone ? 'bg-[#25D366] shadow-sm hover:bg-[#20ba5a] cursor-pointer' : 'bg-[#25D366]/40 opacity-60 cursor-not-allowed'}`}
    >
      <WhatsAppIcon className="w-4 h-4 shrink-0" />
      <span>WhatsApp</span>
    </button>
  )
}

const initialSelection = (suggestions) => {
  const nameMatches = suggestions.filter((suggestion) => suggestion.por_nombre)
  const phoneMatches = suggestions.filter((suggestion) => suggestion.por_telefono)
  const candidates = nameMatches.length > 0 ? nameMatches : phoneMatches
  return candidates.length === 1 ? [{ socio_id: candidates[0].socio_id, nombre: candidates[0].nombre }] : []
}

function ReviewForm({ receipt, onResolved }) {
  const [amount, setAmount] = useState(amountValue(receipt.monto))
  const [amountEdited, setAmountEdited] = useState(receipt.monto != null)
  const [operationDate, setOperationDate] = useState(receipt.fecha_operacion || receipt.fecha_envio || todayInput())
  const [operationNumber, setOperationNumber] = useState(receipt.numero_operacion || '')
  const [multiple, setMultiple] = useState(false)
  const [socios, setSocios] = useState(() => initialSelection(receipt.socios_sugeridos))
  const [mode, setMode] = useState('review')
  const [reason, setReason] = useState('')
  const [showErrors, setShowErrors] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const socioIds = useMemo(() => socios.map((socio) => socio.socio_id), [socios])
  const validDate = !dateProblem(operationDate, receipt.fecha_envio)
  const suggestion = useSuggestedAmount(amountEdited ? [] : socioIds, validDate ? operationDate : '')
  const shownAmount = amountEdited || !suggestion ? amount : amountValue(suggestion.monto)
  const amountText = amountValue(shownAmount)
  const allocation = useAllocation(socioIds, amountText, validDate ? operationDate : '')
  const operationReady = Boolean(amountText && validDate)
  const operationData = { monto: amountText, fecha_operacion: operationDate, numero_operacion: operationNumber.trim() }

  const changeAmount = (value) => {
    setAmountEdited(true)
    setAmount(value)
  }

  const submit = async (request, fallback) => {
    setBusy(true)
    setError('')
    try {
      onResolved(await request())
    } catch (requestError) {
      setError(getErrorMessage(requestError, fallback))
    } finally {
      setBusy(false)
    }
  }

  const approve = () => {
    setShowErrors(true)
    if (!operationReady || socios.length === 0 || !allocation.data || Number(allocation.data.sobrante) > 0) return
    submit(() => approveWhatsAppReceipt(receipt.id, { ...operationData, socio_ids: socioIds }), 'No se pudo aprobar el comprobante.')
  }

  const changeMode = (next) => {
    setMode(next)
    setShowErrors(false)
    setError('')
  }

  const discard = () => submit(() => discardWhatsAppReceipt(receipt.id), 'No se pudo marcar el archivo.')

  const reject = () => {
    setShowErrors(true)
    if (!operationReady || !reason.trim()) return
    submit(() => rejectWhatsAppReceipt(receipt.id, { ...operationData, motivo: reason.trim(), socio_ids: socioIds }), 'No se pudo rechazar el comprobante.')
  }

  return (
    <div className="flex flex-col gap-4">
      <Warnings items={receipt.advertencias} />
      <OperationFields
        amount={shownAmount}
        amountHint={amountEdited ? '' : suggestionHint(suggestion)}
        onAmountChange={changeAmount}
        date={operationDate}
        maxDate={receipt.fecha_envio}
        onDateChange={setOperationDate}
        number={operationNumber}
        onNumberChange={setOperationNumber}
        showErrors={showErrors}
        disabled={busy}
      />
      <div className="grid grid-cols-1 gap-x-6 gap-y-1 rounded-lg bg-surface-container-low px-4 py-3 sm:grid-cols-2">
        <DataLine label="Ordenante">{receipt.nombre_origen}</DataLine>
        <DataLine label="CUIT">{receipt.cuit_origen}</DataLine>
        <DataLine label="Banco o billetera">{receipt.banco_origen}</DataLine>
        <DataLine label="Cuenta de destino">{receipt.cuenta_destino}</DataLine>
      </div>
      {mode === 'discard' && (
        <>
          <Notice icon="do_not_disturb_on">
            El archivo se va a marcar como «No es un comprobante» y deja de estar pendiente. No se registra ningún pago ni se le avisa al remitente.
          </Notice>
          {error && <p role="alert" className="text-sm text-error">{error}</p>}
          <div className="flex flex-col-reverse gap-2 border-t border-outline-variant/30 pt-4 sm:flex-row sm:justify-end">
            <button type="button" onClick={() => changeMode('review')} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Volver</button>
            <button type="button" onClick={discard} disabled={busy} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              {busy ? 'Guardando...' : 'No es un comprobante'}
            </button>
          </div>
        </>
      )}
      {mode === 'reject' && (
        <>
          <Textarea
            label="Motivo del rechazo"
            description="Si está activado en Configuración, se le avisa al remitente por WhatsApp."
            required
            autosize
            minRows={3}
            maxLength={300}
            value={reason}
            onChange={(event) => setReason(event.currentTarget.value)}
            error={showErrors && !reason.trim() ? 'Ingresá el motivo del rechazo.' : undefined}
            disabled={busy}
          />
          {error && <p role="alert" className="text-sm text-error">{error}</p>}
          <div className="flex flex-col-reverse gap-2 border-t border-outline-variant/30 pt-4 sm:flex-row sm:justify-end">
            <button type="button" onClick={() => changeMode('review')} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Volver</button>
            <button type="button" onClick={reject} disabled={busy} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              {busy ? 'Rechazando...' : 'Rechazar comprobante'}
            </button>
          </div>
        </>
      )}
      {mode === 'review' && (
        <>
          <SocioSelection
            suggestions={receipt.socios_sugeridos}
            searchText={nameSearchText(receipt)}
            selected={socios}
            onChange={setSocios}
            multiple={multiple}
            onMultipleChange={setMultiple}
            showErrors={showErrors}
            disabled={busy}
          />
          <AllocationPreview allocation={allocation} multiple={multiple} />
          {error && <p role="alert" className="text-sm text-error">{error}</p>}
          <div className="flex flex-col-reverse gap-2 border-t border-outline-variant/30 pt-4 md:flex-row md:items-center md:justify-between">
            <div className="flex flex-col gap-2 sm:flex-row">
              <button type="button" onClick={() => changeMode('discard')} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">do_not_disturb_on</span>
                No es un comprobante
              </button>
              <button type="button" onClick={() => changeMode('reject')} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">block</span>
                Rechazar
              </button>
            </div>
            <button type="button" onClick={approve} disabled={busy || allocation.loading} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">check</span>
              {busy ? 'Registrando pago...' : 'Registrar pago'}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

export default function ReceiptReviewModal({ receipt: initialReceipt, onClose, onResolved }) {
  const [receipt, setReceipt] = useState(initialReceipt)
  const clubName = useClubName()
  const vouchers = approvedVouchers(receipt)
  const sender = useMemo(() => [senderName(receipt), receipt.telefono && formatReceiptPhone(`+${receipt.telefono}`)].filter(Boolean).join(' · '), [receipt])

  const resolved = (updated) => {
    setReceipt(updated)
    onResolved(updated)
  }

  return (
    <>
      <Modal
        opened
        onClose={onClose}
        title={<Text fw={700} size="xl">Comprobante recibido por WhatsApp #{receipt.id}</Text>}
        size="72rem"
        centered
      >
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <div className="flex flex-col gap-4 lg:sticky lg:top-0 lg:self-start">
            <Observations items={receipt.observaciones} />
            <ReceiptFilePreview receipt={receipt} />
          </div>
          <div className="flex min-w-0 flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-outline-variant/30 px-4 py-3">
              <div className="flex min-w-0 flex-col gap-1.5">
                <p className="truncate text-base font-semibold text-on-surface">{sender}</p>
                {!(receipt.socios_sugeridos || []).some((suggestion) => suggestion.por_telefono) && (
                  <p className="text-sm text-on-surface-variant">Contacto no registrado en la base de datos</p>
                )}
              </div>
              {vouchers.length === 1 && <SendVoucherButton voucher={vouchers[0]} clubName={clubName} />}
              {vouchers.length === 0 && <ConversationButton phone={receipt.telefono} clubName={clubName} />}
            </div>
            {isPending(receipt) ? (
              <ReviewForm receipt={receipt} onResolved={resolved} />
            ) : (
              <ResolvedSummary receipt={receipt} clubName={clubName} onClose={onClose} />
            )}
          </div>
        </div>
      </Modal>
    </>
  )
}

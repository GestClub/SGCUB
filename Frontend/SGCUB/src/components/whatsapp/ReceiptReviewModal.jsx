import { useEffect, useMemo, useState } from 'react'
import { Checkbox, Modal, TextInput, Textarea } from '@mantine/core'
import { approveWhatsAppReceipt, getWhatsAppReceiptCuotas, rejectWhatsAppReceipt } from '../../api/whatsapp'
import ComprobanteDetailModal from '../finanzas/ComprobanteDetailModal'
import { SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import SocioPicker from '../finanzas/SocioPicker'
import { formatAmount, formatDate, formatReceiptPhone, getErrorMessage } from '../personas/format'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import StatusBadge from '../shared/StatusBadge'
import { formatPeriod } from '../shared/periodFormat'
import ReceiptFilePreview from './ReceiptFilePreview'
import { amountInput, amountValue, isPending, receiptBadge, senderName } from './whatsappReceipts'

function DataLine({ label, children }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-3 text-sm">
      <span className="text-on-surface-variant">{label}</span>
      <span className="text-on-surface text-right">{children || '—'}</span>
    </div>
  )
}

function Warnings({ items }) {
  if (!items?.length) return null
  return (
    <ul className="flex flex-col gap-1 rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900">
      {items.map((item) => (
        <li key={item} className="flex items-start gap-2">
          <span className="material-symbols-outlined shrink-0 text-amber-700" style={{ fontSize: 18 }} aria-hidden="true">warning</span>
          {item}
        </li>
      ))}
    </ul>
  )
}

function SocioChoice({ suggestions, selected, onSelect }) {
  const [searching, setSearching] = useState(suggestions.length === 0)
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface">Socio</p>
      {suggestions.length > 0 && (
        <div role="radiogroup" aria-label="Socios sugeridos" className="flex flex-col gap-1.5">
          {suggestions.map((suggestion) => {
            const active = selected?.socio_id === suggestion.socio_id
            return (
              <button
                key={suggestion.socio_id}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => onSelect({ socio_id: suggestion.socio_id, nombre: suggestion.nombre })}
                className={`flex flex-col items-start gap-0.5 rounded-lg border px-3 py-2 text-left transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 ${active ? 'border-primary bg-primary-fixed/20' : 'border-outline-variant/40 hover:bg-surface-container-low'}`}
              >
                <span className="font-semibold text-on-surface">{suggestion.nombre}</span>
                <span className="text-sm text-on-surface-variant">{suggestion.motivos.join(' · ')}</span>
              </button>
            )
          })}
        </div>
      )}
      {selected && !suggestions.some((suggestion) => suggestion.socio_id === selected.socio_id) && (
        <p className="rounded-lg border border-primary bg-primary-fixed/20 px-3 py-2 font-semibold text-on-surface">{selected.nombre}</p>
      )}
      {searching ? (
        <SocioPicker
          compact
          includeInactive
          onSelect={(socio) => {
            onSelect({ socio_id: socio.socio_id, nombre: `${socio.nombre} ${socio.apellido}`.trim() })
            setSearching(false)
          }}
        />
      ) : (
        <button type="button" onClick={() => setSearching(true)} className="self-start text-sm font-semibold text-primary hover:underline cursor-pointer">
          Buscar otro socio
        </button>
      )}
    </div>
  )
}

function useSocioCuotas(socioId, amount) {
  const [state, setState] = useState({ key: '', cuotas: null, suggested: [], error: '' })
  const key = socioId ? `${socioId}|${amount}` : ''

  useEffect(() => {
    if (!socioId) return undefined
    let active = true
    getWhatsAppReceiptCuotas(socioId, amount)
      .then((data) => active && setState({ key: `${socioId}|${amount}`, cuotas: data.cuotas, suggested: data.sugeridas, error: '' }))
      .catch(() => active && setState({ key: `${socioId}|${amount}`, cuotas: [], suggested: [], error: 'No se pudieron cargar las cuotas del socio.' }))
    return () => {
      active = false
    }
  }, [socioId, amount])

  return state.key === key ? state : { key, cuotas: null, suggested: [], error: '' }
}

function CuotaChoice({ socioId, amount, selectedIds, onChange }) {
  const { cuotas, suggested, error } = useSocioCuotas(socioId, amount)

  useEffect(() => {
    if (cuotas) onChange(suggested)
  }, [cuotas, suggested, onChange])

  if (!socioId) return null
  if (error) return <p role="alert" className="text-sm text-error">{error}</p>
  if (!cuotas) {
    return (
      <SkeletonStatus label="Cargando las cuotas del socio...">
        <LineSkeletons count={2} className="flex flex-col gap-2" />
      </SkeletonStatus>
    )
  }
  if (cuotas.length === 0) return <p className="text-sm text-on-surface-variant">El socio no tiene cuotas impagas.</p>

  const selectedTotal = cuotas.filter((cuota) => selectedIds.includes(cuota.cuota_id)).reduce((sum, cuota) => sum + Number(cuota.pendiente), 0)
  const toggle = (cuotaId) => onChange(selectedIds.includes(cuotaId) ? selectedIds.filter((id) => id !== cuotaId) : [...selectedIds, cuotaId])

  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface">Cuotas a imputar</p>
      <ul className="flex flex-col divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30">
        {cuotas.map((cuota) => (
          <li key={cuota.cuota_id} className="flex items-center justify-between gap-3 px-3 py-2">
            <Checkbox
              label={formatPeriod(cuota.periodo)}
              checked={selectedIds.includes(cuota.cuota_id)}
              onChange={() => toggle(cuota.cuota_id)}
            />
            <span className="text-sm tabular-nums text-on-surface-variant">{formatAmount(cuota.pendiente)}</span>
          </li>
        ))}
      </ul>
      <p className="text-sm text-on-surface-variant">Saldo de las cuotas elegidas: <strong className="text-on-surface">{formatAmount(selectedTotal)}</strong></p>
    </div>
  )
}

function ResolvedSummary({ receipt, onShowVoucher }) {
  return (
    <div className="flex flex-col gap-3">
      {receipt.estado === 'APROBADO' ? (
        <>
          <p className="text-base text-on-surface">
            Aprobado por {receipt.resuelto_por_nombre || 'el sistema'} el {formatDate(receipt.resuelto_en)}
            {receipt.recibo && <> como recibo N° <strong>{String(receipt.recibo.numero).padStart(8, '0')}</strong></>}.
          </p>
          {receipt.recibo && (
            <button type="button" onClick={onShowVoucher} className={`${SECONDARY_BUTTON_CLASS} self-start`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">receipt</span>
              Ver recibo
            </button>
          )}
        </>
      ) : (
        <p className="text-base text-on-surface">
          Rechazado por {receipt.resuelto_por_nombre || 'el sistema'} el {formatDate(receipt.resuelto_en)}. Motivo: {receipt.motivo_rechazo}
        </p>
      )}
    </div>
  )
}

function ReviewForm({ receipt, onResolved }) {
  const [amount, setAmount] = useState(amountInput(receipt.monto))
  const [operationDate, setOperationDate] = useState(receipt.fecha_operacion || '')
  const [operationNumber, setOperationNumber] = useState(receipt.numero_operacion || '')
  const [socio, setSocio] = useState(receipt.socios_sugeridos[0] ? { socio_id: receipt.socios_sugeridos[0].socio_id, nombre: receipt.socios_sugeridos[0].nombre } : null)
  const [cuotaIds, setCuotaIds] = useState([])
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const amountText = amountValue(amount)

  const approve = async () => {
    setBusy(true)
    setError('')
    try {
      onResolved(await approveWhatsAppReceipt(receipt.id, {
        socio_id: socio.socio_id,
        cuota_ids: cuotaIds,
        monto: amountText,
        fecha_operacion: operationDate || null,
        numero_operacion: operationNumber.trim(),
      }))
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'No se pudo aprobar el comprobante.'))
    } finally {
      setBusy(false)
    }
  }

  const reject = async () => {
    setBusy(true)
    setError('')
    try {
      onResolved(await rejectWhatsAppReceipt(receipt.id, reason.trim()))
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'No se pudo rechazar el comprobante.'))
    } finally {
      setBusy(false)
    }
  }

  if (rejecting) {
    return (
      <div className="flex flex-col gap-3">
        <Textarea
          label="Motivo del rechazo"
          description="Si está activado en Configuración, se le avisa al remitente por WhatsApp."
          required
          autosize
          minRows={3}
          maxLength={300}
          value={reason}
          onChange={(event) => setReason(event.currentTarget.value)}
          disabled={busy}
        />
        {error && <p role="alert" className="text-sm text-error">{error}</p>}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={() => setRejecting(false)} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>Volver</button>
          <button type="button" onClick={reject} disabled={busy || !reason.trim()} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
            {busy ? 'Rechazando...' : 'Rechazar comprobante'}
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      <Warnings items={receipt.advertencias} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <TextInput label="Monto" required inputMode="decimal" value={amount} onChange={(event) => setAmount(event.currentTarget.value)} error={amount && !amountText ? 'Monto inválido' : undefined} disabled={busy} />
        <TextInput label="Fecha de operación" type="date" value={operationDate} onChange={(event) => setOperationDate(event.currentTarget.value)} disabled={busy} />
        <TextInput label="N° de operación" maxLength={100} value={operationNumber} onChange={(event) => setOperationNumber(event.currentTarget.value)} disabled={busy} />
      </div>
      <div className="flex flex-col gap-1 rounded-lg bg-surface-container-low px-3 py-2">
        <DataLine label="Ordenante">{receipt.nombre_origen}</DataLine>
        <DataLine label="CUIT">{receipt.cuit_origen}</DataLine>
        <DataLine label="Banco o billetera">{receipt.banco_origen}</DataLine>
        <DataLine label="Cuenta de destino">{receipt.cuenta_destino}</DataLine>
      </div>
      <SocioChoice suggestions={receipt.socios_sugeridos} selected={socio} onSelect={setSocio} />
      <CuotaChoice socioId={socio?.socio_id} amount={amountText} selectedIds={cuotaIds} onChange={setCuotaIds} />
      {error && <p role="alert" className="text-sm text-error">{error}</p>}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button type="button" onClick={() => setRejecting(true)} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">block</span>
          Rechazar
        </button>
        <button type="button" onClick={approve} disabled={busy || !socio || cuotaIds.length === 0 || !amountText} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">check</span>
          {busy ? 'Registrando pago...' : 'Aprobar y registrar el pago'}
        </button>
      </div>
    </div>
  )
}

export default function ReceiptReviewModal({ receipt: initialReceipt, onClose, onResolved }) {
  const [receipt, setReceipt] = useState(initialReceipt)
  const [showVoucher, setShowVoucher] = useState(false)
  const sender = useMemo(() => [senderName(receipt), receipt.telefono && formatReceiptPhone(`+${receipt.telefono}`)].filter(Boolean).join(' · '), [receipt])

  const resolved = (updated) => {
    setReceipt(updated)
    onResolved(updated)
    if (updated.recibo) setShowVoucher(true)
  }

  return (
    <>
      <Modal opened onClose={onClose} title={`Comprobante recibido por WhatsApp #${receipt.id}`} size="xl" centered>
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <ReceiptFilePreview receipt={receipt} />
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-on-surface-variant">{sender}</p>
              <StatusBadge badge={receiptBadge(receipt)} />
            </div>
            {isPending(receipt) ? (
              <ReviewForm receipt={receipt} onResolved={resolved} />
            ) : (
              <ResolvedSummary receipt={receipt} onShowVoucher={() => setShowVoucher(true)} />
            )}
          </div>
        </div>
      </Modal>
      {showVoucher && receipt.recibo && (
        <ComprobanteDetailModal comprobanteId={receipt.recibo.id} opened onClose={() => setShowVoucher(false)} readOnly zIndex={300} />
      )}
    </>
  )
}

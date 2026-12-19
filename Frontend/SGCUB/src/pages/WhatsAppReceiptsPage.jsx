import { useCallback, useEffect, useMemo, useState } from 'react'
import { getWhatsAppReceipt, getWhatsAppReceipts } from '../api/whatsapp'
import useToast from '../hooks/useToast'
import { formatAmount, formatDate, formatReceiptPhone } from '../components/personas/format'
import DataTable from '../components/shared/DataTable'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_CLASS } from '../components/shared/panel'
import SectionHeading from '../components/shared/SectionHeading'
import StatusBadge from '../components/shared/StatusBadge'
import TableMessageRow from '../components/shared/TableMessageRow'
import TableTabs from '../components/shared/TableTabs'
import ReceiptReviewModal from '../components/whatsapp/ReceiptReviewModal'
import { RECEIPT_TABS, formatReceivedAt, notifyReceiptsChanged, receiptBadge, senderName } from '../components/whatsapp/whatsappReceipts'

const HEADER_CLASS = 'py-3 px-4 whitespace-nowrap'

function useReceipts() {
  const [receipts, setReceipts] = useState([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState(false)

  const load = useCallback(async () => {
    setIsLoading(true)
    setLoadError(false)
    try {
      setReceipts(await getWhatsAppReceipts())
    } catch {
      setLoadError(true)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const replace = useCallback((updated) => {
    setReceipts((current) => current.map((receipt) => (receipt.id === updated.id ? updated : receipt)))
  }, [])

  return { receipts, isLoading, loadError, reload: load, replace }
}

function ReceiptRow({ receipt, onOpen, isOpening }) {
  const socios = (receipt.socios || []).map((socio) => socio.nombre).join(', ')
  const open = () => onOpen(receipt)
  return (
    <tr
      onClick={open}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          open()
        }
      }}
      tabIndex={0}
      aria-busy={isOpening}
      className="cursor-pointer aria-busy:cursor-progress aria-busy:opacity-60 transition-colors hover:bg-surface-container-low/70 focus-visible:outline-none focus-visible:bg-surface-container-low focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary/60"
    >
      <td className="py-3 px-4 whitespace-nowrap text-sm tabular-nums text-on-surface-variant">{formatReceivedAt(receipt.creado_en)}</td>
      <td className="py-3 px-4">
        <p className="font-semibold text-on-surface">{senderName(receipt)}</p>
        {receipt.telefono && <p className="text-sm text-on-surface-variant">{formatReceiptPhone(`+${receipt.telefono}`)}</p>}
      </td>
      <td className="py-3 px-4 text-right tabular-nums text-on-surface whitespace-nowrap">{receipt.monto ? formatAmount(receipt.monto) : '—'}</td>
      <td className="py-3 px-4 text-sm text-on-surface-variant max-md:hidden">
        <p>{formatDate(receipt.fecha_operacion)}</p>
        {receipt.numero_operacion && <p className="truncate">N° {receipt.numero_operacion}</p>}
      </td>
      <td className="py-3 px-4 text-sm text-on-surface max-sm:hidden">{socios || '—'}</td>
      <td className="py-3 px-4">
        <StatusBadge badge={receiptBadge(receipt)} />
        {receipt.advertencias.length > 0 && receipt.estado === 'PENDIENTE_APROBACION' && (
          <p className="mt-1 text-sm text-amber-800">{receipt.advertencias.length === 1 ? '1 advertencia' : `${receipt.advertencias.length} advertencias`}</p>
        )}
      </td>
    </tr>
  )
}

export default function WhatsAppReceiptsPage() {
  const { receipts, isLoading, loadError, reload, replace } = useReceipts()
  const [tab, setTab] = useState('PENDIENTES')
  const [selected, setSelected] = useState(null)
  const [openingId, setOpeningId] = useState(null)
  const { showToast } = useToast()

  const openReceipt = async (receipt) => {
    if (openingId) return
    setOpeningId(receipt.id)
    try {
      setSelected(await getWhatsAppReceipt(receipt.id))
    } catch {
      showToast({ tone: 'error', title: 'No se pudo abrir el comprobante', description: 'Probá de nuevo en unos segundos.' })
    } finally {
      setOpeningId(null)
    }
  }

  const tabOptions = useMemo(() => RECEIPT_TABS.map((option) => ({
    value: option.value,
    label: option.label,
    count: loadError ? null : receipts.filter(option.matches).length,
  })), [receipts, loadError])
  const visible = useMemo(() => receipts.filter(RECEIPT_TABS.find((option) => option.value === tab).matches), [receipts, tab])

  const resolved = (updated) => {
    replace(updated)
    notifyReceiptsChanged()
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        breadcrumb={[{ label: 'Finanzas' }, { label: 'Revisión de pagos' }]}
        title="Revisión de comprobantes por WhatsApp"
        subtitle="Transferencias que los socios enviaron al WhatsApp del club. Revisá los datos leídos y aprobalas para registrar el pago."
      />

      <div className={PANEL_CLASS} role="region" aria-labelledby="whatsapp-comprobantes-title">
        <SectionHeading id="whatsapp-comprobantes-title" icon="receipt_long" title="Comprobantes recibidos" />
        <TableTabs id="whatsapp-comprobantes-tabs" label="Filtrar comprobantes por estado" options={tabOptions} value={tab} onChange={setTab} />
        <DataTable
          headers={
            <>
              <th scope="col" className={`${HEADER_CLASS} w-44`}>Recibido</th>
              <th scope="col" className={HEADER_CLASS}>Remitente</th>
              <th scope="col" className={`${HEADER_CLASS} text-right`}>Monto</th>
              <th scope="col" className={`${HEADER_CLASS} max-md:hidden`}>Operación</th>
              <th scope="col" className={`${HEADER_CLASS} max-sm:hidden`}>Socio</th>
              <th scope="col" className={`${HEADER_CLASS} w-40`}>Estado</th>
            </>
          }
        >
          <TableMessageRow
            colSpan={6}
            isLoading={isLoading}
            isEmpty={loadError || visible.length === 0}
            error={loadError}
            loadingText="Cargando los comprobantes..."
            errorText="No se pudieron cargar los comprobantes."
            onRetry={reload}
            emptyText={tab === 'PENDIENTES' ? 'No hay comprobantes pendientes de revisión.' : 'No hay comprobantes en esta lista.'}
          />
          {!isLoading && !loadError && visible.map((receipt) => <ReceiptRow key={receipt.id} receipt={receipt} onOpen={openReceipt} isOpening={openingId === receipt.id} />)}
        </DataTable>
      </div>

      {selected && <ReceiptReviewModal key={selected.id} receipt={selected} onClose={() => setSelected(null)} onResolved={resolved} />}
    </div>
  )
}

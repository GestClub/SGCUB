import { useMemo, useState } from 'react'
import DataTable from '../shared/DataTable'
import { PANEL_CLASS } from '../shared/panel'
import SectionHeading from '../shared/SectionHeading'
import StatusBadge from '../shared/StatusBadge'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import TableTabs from '../shared/TableTabs'
import { deliveryBadge, deliveryNote, formatDateTime, matchesDelivery, tariffLabel } from './whatsappDeliveries'

const STATE_TABS = [
  { value: 'TODOS', label: 'Todos' },
  { value: 'PROGRAMADA', label: 'En cola' },
  { value: 'ENVIADA', label: 'Enviados' },
  { value: 'FALLIDA', label: 'Fallidos' },
  { value: 'CANCELADA', label: 'Cancelados' },
]

const HEADER_CLASS = 'py-3 px-4 whitespace-nowrap'

export default function WhatsAppDeliveriesTable({ envios, isLoading, loadError, onRetry }) {
  const [search, setSearch] = useState('')
  const [stateFilter, setStateFilter] = useState('TODOS')
  const [page, setPage] = useState(1)
  const [rowsPerPage, setRowsPerPage] = useState(25)

  const tabOptions = useMemo(() => STATE_TABS.map((tab) => ({
    ...tab,
    count: loadError ? null : envios.filter((envio) => tab.value === 'TODOS' || envio.estado === tab.value).length,
  })), [envios, loadError])

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase()
    return envios.filter((envio) => (
      (stateFilter === 'TODOS' || envio.estado === stateFilter)
      && (!query || matchesDelivery(envio, query))
    ))
  }, [envios, search, stateFilter])

  const totalPages = Math.max(1, Math.ceil(filtered.length / rowsPerPage))
  const currentPage = Math.min(page, totalPages)
  const paginated = filtered.slice((currentPage - 1) * rowsPerPage, currentPage * rowsPerPage)

  return (
    <div className={PANEL_CLASS} role="region" aria-labelledby="whatsapp-envios-title">
      <SectionHeading
        id="whatsapp-envios-title"
        icon="history"
        title="Historial de envíos"
        actions={
          <TableSearchInput
            value={search}
            onChange={(value) => {
              setSearch(value)
              setPage(1)
            }}
            label="Buscar en el historial de WhatsApp"
            placeholder="Buscar por socio, teléfono o aviso..."
            className="w-64 sm:w-72"
          />
        }
      />

      <TableTabs
        id="whatsapp-envios-tabs"
        label="Filtrar envíos por estado"
        options={tabOptions}
        value={stateFilter}
        onChange={(value) => {
          setStateFilter(value)
          setPage(1)
        }}
      />

      <DataTable
        headers={
          <>
            <th scope="col" className={`${HEADER_CLASS} w-44`}>Fecha</th>
            <th scope="col" className={HEADER_CLASS}>Aviso</th>
            <th scope="col" className={`${HEADER_CLASS} max-sm:hidden`}>Destinatario</th>
            <th scope="col" className={`${HEADER_CLASS} w-56`}>Estado</th>
            <th scope="col" className={`${HEADER_CLASS} max-md:hidden`}>Tarifa</th>
          </>
        }
      >
        <TableMessageRow
          colSpan={5}
          isLoading={isLoading}
          isEmpty={loadError || paginated.length === 0}
          error={loadError}
          loadingText="Cargando el historial de WhatsApp..."
          errorText="No se pudo cargar el historial de WhatsApp."
          onRetry={onRetry}
          emptyText={envios.length === 0 ? 'Todavía no se envió ningún mensaje por WhatsApp.' : 'No hay envíos con los filtros aplicados.'}
        />
        {!isLoading && !loadError && paginated.map((envio) => {
          const note = deliveryNote(envio)
          const failed = envio.estado === 'FALLIDA' || envio.estado_mensaje === 'FALLIDO'
          return (
            <tr key={envio.id}>
              <td className="py-3 px-4 whitespace-nowrap text-sm tabular-nums text-on-surface-variant">
                {formatDateTime(envio.fecha_envio || envio.fecha_creacion)}
              </td>
              <td className="py-3 px-4 max-w-sm">
                <p className="font-semibold text-on-surface truncate">{envio.notificacion_titulo}</p>
                {envio.plantilla && <p className="font-mono text-sm text-on-surface-variant truncate">{envio.plantilla}</p>}
                <p className="text-sm text-on-surface-variant sm:hidden">{envio.socio_nombre}</p>
              </td>
              <td className="py-3 px-4 max-sm:hidden">
                <p className="text-on-surface">{envio.socio_nombre}</p>
                {(envio.destinatario || envio.telefono) && (
                  <p className="text-sm text-on-surface-variant">
                    {[envio.destinatario !== envio.socio_nombre && envio.destinatario, envio.telefono && `+${envio.telefono}`].filter(Boolean).join(' · ')}
                  </p>
                )}
              </td>
              <td className="py-3 px-4">
                <StatusBadge badge={deliveryBadge(envio)} />
                {note && <p className={`mt-1 text-sm ${failed ? 'text-error' : 'text-on-surface-variant'}`}>{note}</p>}
              </td>
              <td className="py-3 px-4 text-sm text-on-surface-variant whitespace-nowrap max-md:hidden">{tariffLabel(envio)}</td>
            </tr>
          )
        })}
      </DataTable>

      {!isLoading && !loadError && filtered.length > 0 && (
        <TablePagination
          page={currentPage}
          totalPages={totalPages}
          rowsPerPage={rowsPerPage}
          onPageChange={setPage}
          onRowsPerPageChange={(size) => {
            setRowsPerPage(size)
            setPage(1)
          }}
        />
      )}
    </div>
  )
}

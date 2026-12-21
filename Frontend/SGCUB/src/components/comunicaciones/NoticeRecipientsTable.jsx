import { useMemo, useState } from 'react'
import { formatAmount, formatDate, formatDni } from '../personas/format'
import CategoryFilter from '../shared/CategoryFilter'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import DataTable from '../shared/DataTable'
import FilterSelect from '../shared/FilterSelect'
import { formatPeriod } from '../shared/periodFormat'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import { matchesSearch } from '../shared/search'
import {
  DOCUMENT_OPTIONS,
  DUE_REMINDER,
  EMPTY_FILTERS,
  ENTITY_OPTIONS,
  FINANCIAL_OPTIONS,
  rowKey,
} from './newNotice'

const FILTER_CLASS = 'bg-surface-container-lowest border border-outline-variant/40 rounded text-on-surface text-base font-medium focus:outline-none focus:border-primary cursor-pointer'
const AGE_INPUT_CLASS = 'h-10 w-16 px-2 bg-surface-container-lowest border border-outline-variant/40 rounded text-on-surface text-base text-center tabular-nums focus:outline-none focus:border-primary'
const CELL_CLASS = 'px-4 py-3 align-top'
const HEADER_CLASS = 'px-4 py-3'
const ROWS_PER_PAGE = 25

const FINANCIAL_TONES = {
  al_dia: 'text-emerald-700',
  por_vencer: 'text-on-surface-variant',
  vencido: 'text-red-700',
}

const DOCUMENT_TONES = {
  al_dia: 'text-emerald-700',
  por_vencer: 'text-amber-800',
  inhabilitada: 'text-red-700',
}

const DOCUMENT_STATE_TONES = {
  vencido: 'text-red-700',
  faltante: 'text-red-700',
  por_vencer: 'text-amber-800',
}

const EXTRA_COLUMNS = {
  RECORDATORIO_CUOTA: [
    { label: 'Período', render: (row) => formatPeriod(row.periodo) },
    { label: 'Vencimiento', render: (row) => formatDate(row.vencimiento) },
    { label: 'Pendiente', align: 'text-right', render: (row) => formatAmount(row.pendiente) },
  ],
  CUOTAS_VENCIDAS: [
    { label: 'Cuotas vencidas', align: 'text-right', render: (row) => row.cuotas_vencidas },
    { label: 'Monto vencido', align: 'text-right', render: (row) => formatAmount(row.monto_vencido) },
  ],
  DEUDA: [
    { label: 'Deuda vencida', align: 'text-right', render: (row) => formatAmount(row.monto_vencido) },
    { label: 'Cuotas vencidas', align: 'text-right', render: (row) => row.cuotas_vencidas },
  ],
  DOCUMENTACION_PENDIENTE: [{ label: 'Documentación', render: (row) => <DocumentList documents={row.documentos} /> }],
  DOCUMENTACION_POR_VENCER: [{ label: 'Documentación', render: (row) => <DocumentList documents={row.documentos} /> }],
  DOCUMENTACION_VENCIDA: [{ label: 'Documentación', render: (row) => <DocumentList documents={row.documentos} /> }],
  COMUNICADO: [
    { label: 'Ligas', render: (row) => row.ligas.join(', ') || '—' },
    { label: 'Estado financiero', render: (row) => <span className={FINANCIAL_TONES[row.estado_financiero]}>{row.estado_financiero_display}</span> },
    { label: 'Documentación', render: (row) => <span className={DOCUMENT_TONES[row.estado_documental] ?? 'text-on-surface-variant'}>{row.estado_documental_display}</span> },
  ],
}

function DocumentList({ documents }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {documents.map((document) => (
        <li key={document.tipo} className="text-sm">
          <span className="text-on-surface">{document.tipo}</span>
          <span className={`ml-1.5 ${DOCUMENT_STATE_TONES[document.estado] ?? 'text-on-surface-variant'}`}>
            {document.estado_display}{document.vencimiento ? ` · ${formatDate(document.vencimiento)}` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}

function AgeFilter({ filters, onChange }) {
  const setAge = (field) => (event) => {
    const value = event.target.value.replace(/\D/g, '').slice(0, 2)
    onChange({ [field]: value })
  }
  return (
    <div className="flex items-center gap-2" role="group" aria-label="Edad">
      <span className="text-base font-medium text-on-surface-variant">Edad:</span>
      <input inputMode="numeric" placeholder="desde" aria-label="Edad desde" className={AGE_INPUT_CLASS} value={filters.edadMin} onChange={setAge('edadMin')} />
      <span className="text-on-surface-variant" aria-hidden="true">a</span>
      <input inputMode="numeric" placeholder="hasta" aria-label="Edad hasta" className={AGE_INPUT_CLASS} value={filters.edadMax} onChange={setAge('edadMax')} />
    </div>
  )
}

function RecipientFilters({ usage, filters, onChange, categories, leagues, periods }) {
  const set = (field) => (event) => onChange({ [field]: event.target.value })
  const isDirty = Object.entries(EMPTY_FILTERS).some(([field, value]) => field !== 'periodo' && filters[field] !== value)
  return (
    <div className="flex flex-wrap items-center gap-3 px-4 sm:px-5 py-3 border-b border-outline-variant/30" role="group" aria-label="Filtros de destinatarios">
      {usage === DUE_REMINDER && periods.length > 0 && (
        <FilterSelect etiqueta="Período:" className={FILTER_CLASS} value={filters.periodo} onChange={set('periodo')}>
          {periods.map((period) => <option key={period} value={period}>{formatPeriod(period)}</option>)}
        </FilterSelect>
      )}
      <FilterSelect etiqueta="Quiénes:" className={FILTER_CLASS} value={filters.entidad} onChange={set('entidad')}>
        {ENTITY_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </FilterSelect>
      <CategoryFilter value={filters.categoria} categories={categories} hasUncategorized genderGroups onChange={(value) => onChange({ categoria: value })} />
      <FilterSelect etiqueta="Liga:" className={FILTER_CLASS} value={filters.liga} onChange={set('liga')}>
        <option value="">Todas</option>
        {leagues.map((league) => <option key={league.liga_id} value={league.liga_id}>{league.nombre}</option>)}
      </FilterSelect>
      <AgeFilter filters={filters} onChange={onChange} />
      <FilterSelect etiqueta="Estado financiero:" className={FILTER_CLASS} value={filters.financiero} onChange={set('financiero')}>
        {FINANCIAL_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </FilterSelect>
      <FilterSelect etiqueta="Documentación:" className={FILTER_CLASS} value={filters.documental} onChange={set('documental')}>
        {DOCUMENT_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </FilterSelect>
      <ClearFiltersButton visible={isDirty} onClick={() => onChange({ ...EMPTY_FILTERS, periodo: filters.periodo })} />
    </div>
  )
}

function SelectAll({ keys, selectedKeys, onChange }) {
  const selectedCount = keys.filter((key) => selectedKeys.has(key)).length
  const checked = keys.length > 0 && selectedCount === keys.length
  return (
    <input
      type="checkbox"
      className="h-4 w-4 accent-primary cursor-pointer"
      aria-label="Seleccionar todos los destinatarios filtrados"
      checked={checked}
      ref={(element) => {
        if (element) element.indeterminate = selectedCount > 0 && !checked
      }}
      onChange={() => {
        const next = new Set(selectedKeys)
        keys.forEach((key) => (checked ? next.delete(key) : next.add(key)))
        onChange(next)
      }}
      disabled={keys.length === 0}
    />
  )
}

export default function NoticeRecipientsTable({
  usage,
  data,
  isLoading,
  error,
  onRetry,
  filters,
  onFiltersChange,
  categories,
  leagues,
  selectedKeys,
  onSelectionChange,
}) {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [rowsPerPage, setRowsPerPage] = useState(ROWS_PER_PAGE)
  const extraColumns = EXTRA_COLUMNS[usage] ?? []
  const rows = useMemo(() => {
    const all = data?.filas ?? []
    return all.filter((row) => matchesSearch(search, [row.nombre, row.dni]))
  }, [data, search])
  const keys = useMemo(() => rows.map((row) => rowKey(usage, row)), [rows, usage])
  const totalPages = Math.max(1, Math.ceil(rows.length / rowsPerPage))
  const currentPage = Math.min(page, totalPages)
  const visible = rows.slice((currentPage - 1) * rowsPerPage, currentPage * rowsPerPage)
  const colSpan = 4 + extraColumns.length

  const toggle = (key) => {
    const next = new Set(selectedKeys)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    onSelectionChange(next)
  }

  const changeFilters = (changes) => {
    setPage(1)
    onFiltersChange(changes)
  }

  return (
    <div className="flex flex-col">
      <RecipientFilters
        usage={usage}
        filters={filters}
        onChange={changeFilters}
        categories={categories}
        leagues={leagues}
        periods={data?.periodos ?? []}
      />
      <div className="px-4 sm:px-5 py-3">
        <TableSearchInput value={search} onChange={(value) => { setSearch(value); setPage(1) }} placeholder="Buscar por nombre o DNI" label="Buscar destinatario" />
      </div>
      <DataTable
        headerCase="title"
        headers={(
          <>
            <th className={`${HEADER_CLASS} w-10`}><SelectAll keys={keys} selectedKeys={selectedKeys} onChange={onSelectionChange} /></th>
            <th className={HEADER_CLASS}>Nombre</th>
            <th className={HEADER_CLASS}>Categoría</th>
            <th className={`${HEADER_CLASS} text-right`}>Edad</th>
            {extraColumns.map((column) => <th key={column.label} className={`${HEADER_CLASS} ${column.align ?? ''}`}>{column.label}</th>)}
          </>
        )}
      >
        <TableMessageRow
          colSpan={colSpan}
          isLoading={isLoading}
          isEmpty={!isLoading && rows.length === 0}
          error={error}
          loadingText="Cargando destinatarios..."
          errorText={error}
          emptyText="No hay destinatarios con estos filtros."
          onRetry={onRetry}
        />
        {!isLoading && visible.map((row) => {
          const key = rowKey(usage, row)
          const checked = selectedKeys.has(key)
          return (
            <tr key={key} className={checked ? 'bg-primary/5' : 'hover:bg-surface-container-low'}>
              <td className={CELL_CLASS}>
                <input type="checkbox" className="h-4 w-4 accent-primary cursor-pointer" aria-label={`Seleccionar a ${row.nombre}`} checked={checked} onChange={() => toggle(key)} />
              </td>
              <td className={CELL_CLASS}>
                <span className="block font-medium text-on-surface">{row.nombre}</span>
                <span className="block text-sm text-on-surface-variant">{row.entidad} · DNI {formatDni(row.dni)}</span>
              </td>
              <td className={`${CELL_CLASS} text-sm`}>{row.categorias.join(', ') || '—'}</td>
              <td className={`${CELL_CLASS} text-right`}>{row.edad ?? '—'}</td>
              {extraColumns.map((column) => <td key={column.label} className={`${CELL_CLASS} ${column.align ?? ''}`}>{column.render(row)}</td>)}
            </tr>
          )
        })}
      </DataTable>
      {!isLoading && rows.length > rowsPerPage && (
        <TablePagination
          page={currentPage}
          totalPages={totalPages}
          rowsPerPage={rowsPerPage}
          onPageChange={setPage}
          onRowsPerPageChange={(value) => { setRowsPerPage(value); setPage(1) }}
          id="notice-rows-per-page"
        />
      )}
    </div>
  )
}

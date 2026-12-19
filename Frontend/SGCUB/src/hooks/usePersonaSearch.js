import { useCallback, useState } from 'react'
import { searchPersonas } from '../api/personas'
import useRemoteSearch from './useRemoteSearch'

const MIN_QUERY_LENGTH = 2

const fullName = (persona) => `${persona.nombre ?? ''} ${persona.apellido ?? ''}`.trim() || 'Sin nombre'

export const toSearchResults = (personas) => personas.flatMap((persona) => {
  const { socio_id, jugador_id, docente_id, vinculos = [] } = persona.perfiles ?? {}
  const base = { personaId: persona.persona_id, name: fullName(persona), dni: persona.dni }
  const results = []

  if (socio_id && !jugador_id) {
    results.push({ ...base, key: `socio-${socio_id}`, profile: 'socio', label: 'Socio', path: `/padron/socios/${socio_id}`, socioId: socio_id })
  }
  if (jugador_id) {
    results.push({ ...base, key: `jugador-${jugador_id}`, profile: 'jugador', label: 'Jugador', path: `/padron/jugadores/${jugador_id}`, socioId: socio_id })
  }
  if (docente_id) {
    results.push({ ...base, key: `docente-${docente_id}`, profile: 'docente', label: 'Docente', path: `/padron/docentes/${docente_id}` })
  }
  vinculos.forEach((vinculo) => {
    results.push({
      ...base,
      key: `vinculo-${persona.persona_id}-${vinculo.jugador_id}`,
      profile: 'vinculo',
      label: 'Vínculo familiar',
      detail: `Vínculo de ${vinculo.jugador_nombre} (${vinculo.relacion})`,
      path: `/padron/jugadores/${vinculo.jugador_id}?tab=familiar`,
    })
  })

  return results
})

const fetchSearchResults = async (term, options) => toSearchResults((await searchPersonas(term, options)) ?? [])

function usePersonaSearch() {
  const [query, setQuery] = useState('')
  const { isActive, isSearching, results, error } = useRemoteSearch(query, fetchSearchResults, { minLength: MIN_QUERY_LENGTH })

  const clear = useCallback(() => setQuery(''), [])

  return { query, setQuery, clear, isActive, isSearching, results, error }
}

export default usePersonaSearch

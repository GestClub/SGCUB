import { useCallback, useState } from 'react'
import { getPersona, searchPersonasByDniPrefix } from '../api/personas'
import useRemoteSearch from './useRemoteSearch'

const MIN_DIGITOS_BUSQUEDA = 5

const CAMPOS_EDITABLES_SOCIO = ['telefono', 'email']

// Contact data and the whole address can be updated even when the person is already a socio
const isEditableField = (campo) => CAMPOS_EDITABLES_SOCIO.includes(campo) || campo.startsWith('domicilio_')

export const campoBloqueadoPorSocio = (datosSocio, campo) => Boolean(datosSocio)
  && campo in datosSocio
  && !isEditableField(campo)
  && String(datosSocio[campo] ?? '').trim() !== ''

function usePersonaSearchDNI({ habilitada }) {
  const [dni, setDni] = useState('')
  const [abiertas, setAbiertas] = useState(false)
  const [cargandoPersona, setCargandoPersona] = useState(false)
  const { isSearching, results } = useRemoteSearch(dni, searchPersonasByDniPrefix, {
    minLength: MIN_DIGITOS_BUSQUEDA,
    enabled: habilitada,
  })

  const buscar = useCallback((value) => {
    setDni(value)
    setAbiertas(true)
  }, [])

  const limpiar = useCallback(() => setDni(''), [])

  const seleccionar = useCallback(async (resultado) => {
    setAbiertas(false)
    setCargandoPersona(true)
    try {
      return await getPersona(resultado.persona_id)
    } finally {
      setCargandoPersona(false)
    }
  }, [])

  return {
    coincidencias: results,
    buscando: isSearching || cargandoPersona,
    abiertas,
    setAbiertas,
    buscar,
    limpiar,
    seleccionar,
  }
}

export default usePersonaSearchDNI

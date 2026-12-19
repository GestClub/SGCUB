import { api } from './conf'

const personasEndpoint = 'padron/persona/'

export const searchPersonas = async (query, { signal } = {}) => {
  const response = await api.get(personasEndpoint, { params: { q: query }, signal })
  return response.data
}

export const searchPersonasByDniPrefix = async (dniPrefix, { signal } = {}) => {
  const response = await api.get(personasEndpoint, { params: { dni_prefix: dniPrefix }, signal })
  return response.data
}

export const getPersona = async (personaId) => {
  const response = await api.get(`${personasEndpoint}${personaId}/`)
  return response.data
}

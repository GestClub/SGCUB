import { api } from './conf'

const whatsappEndpoint = 'whatsapp/'

export const getWhatsAppStatus = async () => {
  const response = await api.get(`${whatsappEndpoint}estado/`)
  return response.data
}

export const syncWhatsAppTemplates = async () => {
  const response = await api.post(`${whatsappEndpoint}plantillas/sincronizar/`)
  return response.data
}

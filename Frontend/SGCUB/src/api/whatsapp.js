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

export const getWhatsAppNoticeAvailability = async () => {
  const response = await api.get(`${whatsappEndpoint}avisos/disponible/`)
  return response.data
}

export const prepareWhatsAppNotice = async (payload) => {
  const response = await api.post(`${whatsappEndpoint}avisos/preparar/`, payload)
  return response.data
}

export const sendWhatsAppNotice = async (payload) => {
  const response = await api.post(`${whatsappEndpoint}avisos/`, payload)
  return response.data
}

export const getWhatsAppDeliveries = async () => {
  const response = await api.get(`${whatsappEndpoint}envios/`)
  return response.data
}

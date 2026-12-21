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

export const getWhatsAppReceipts = async () => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/`)
  return response.data
}

export const getWhatsAppReceipt = async (id) => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/${id}/`)
  return response.data
}

export const getPendingWhatsAppReceiptCount = async () => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/pendientes/cantidad/`)
  return response.data
}

export const getWhatsAppReceiptFile = async (id) => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/${id}/archivo/`, { responseType: 'blob' })
  return response.data
}

export const getWhatsAppReceiptSuggestedAmount = async (socios, fecha) => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/monto-sugerido/`, { params: { socios: socios.join(','), fecha } })
  return response.data
}

export const getWhatsAppReceiptAllocation = async (socios, monto, fecha) => {
  const response = await api.get(`${whatsappEndpoint}comprobantes/imputacion/`, { params: { socios: socios.join(','), monto, fecha } })
  return response.data
}

export const approveWhatsAppReceipt = async (id, payload) => {
  const response = await api.post(`${whatsappEndpoint}comprobantes/${id}/aprobar/`, payload)
  return response.data
}

export const discardWhatsAppReceipt = async (id) => {
  const response = await api.post(`${whatsappEndpoint}comprobantes/${id}/no-comprobante/`)
  return response.data
}

export const rejectWhatsAppReceipt = async (id, payload) => {
  const response = await api.post(`${whatsappEndpoint}comprobantes/${id}/rechazar/`, payload)
  return response.data
}

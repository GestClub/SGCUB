import { useCallback, useEffect, useState } from 'react'
import { getWhatsAppStatus, syncWhatsAppTemplates } from '../api/whatsapp'

export default function useWhatsAppStatus() {
  const [status, setStatus] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isSyncing, setIsSyncing] = useState(false)
  const [error, setError] = useState('')

  const reload = useCallback(async () => {
    setIsLoading(true)
    setError('')
    try {
      setStatus(await getWhatsAppStatus())
    } catch {
      setError('No se pudo consultar el estado de WhatsApp.')
    } finally {
      setIsLoading(false)
    }
  }, [])

  const syncTemplates = useCallback(async () => {
    setIsSyncing(true)
    setError('')
    try {
      await syncWhatsAppTemplates()
      setStatus(await getWhatsAppStatus())
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'No se pudieron sincronizar las plantillas.')
    } finally {
      setIsSyncing(false)
    }
  }, [])

  useEffect(() => {
    reload()
  }, [reload])

  return { status, isLoading, isSyncing, error, reload, syncTemplates }
}

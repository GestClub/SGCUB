import { useCallback, useEffect, useState } from 'react'
import { getWhatsAppDeliveries } from '../api/whatsapp'
import useWhatsAppStatus from '../hooks/useWhatsAppStatus'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_BODY_CLASS, PANEL_CLASS } from '../components/shared/panel'
import SectionHeading from '../components/shared/SectionHeading'
import WhatsAppDeliveriesTable from '../components/whatsapp/WhatsAppDeliveriesTable'
import WhatsAppIntegrationStatus from '../components/whatsapp/WhatsAppIntegrationStatus'

function useWhatsAppDeliveries() {
  const [envios, setEnvios] = useState([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState(false)

  const load = useCallback(async () => {
    setIsLoading(true)
    setLoadError(false)
    try {
      setEnvios(await getWhatsAppDeliveries())
    } catch {
      setLoadError(true)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  return { envios, isLoading, loadError, reload: load }
}

export default function WhatsAppPage() {
  const whatsapp = useWhatsAppStatus()
  const deliveries = useWhatsAppDeliveries()

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        breadcrumb={[{ label: 'Comunicaciones' }, { label: 'WhatsApp' }]}
        title="WhatsApp"
        subtitle="Estado de la cuenta de WhatsApp del club, plantillas aprobadas e historial de envíos."
      />

      <div className={PANEL_CLASS} role="region" aria-labelledby="whatsapp-estado-title">
        <SectionHeading id="whatsapp-estado-title" icon="chat" title="Estado de la integración" />
        <div className={PANEL_BODY_CLASS}>
          <WhatsAppIntegrationStatus whatsapp={whatsapp} />
        </div>
      </div>

      <WhatsAppDeliveriesTable
        envios={deliveries.envios}
        isLoading={deliveries.isLoading}
        loadError={deliveries.loadError}
        onRetry={deliveries.reload}
      />
    </div>
  )
}

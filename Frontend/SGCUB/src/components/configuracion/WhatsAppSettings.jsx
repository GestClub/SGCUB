import { IntegerInput } from './formattedInputs'
import { CompactField, SettingsSection, ToggleRow } from './settingsParts'
import WhatsAppIntegrationStatus from '../whatsapp/WhatsAppIntegrationStatus'

export default function WhatsAppSettings({ form, errors, setField, whatsapp }) {
  const enabled = Boolean(form.whatsapp_habilitado)

  return (
    <SettingsSection icon="chat" title="Servicio de WhatsApp">
      <WhatsAppIntegrationStatus whatsapp={whatsapp} />

      <ul className="-my-2.5 divide-y divide-outline-variant/20">
        <ToggleRow
          idPrefix="whatsapp"
          field="whatsapp_habilitado"
          label="Habilitar el envío por WhatsApp"
          description="Permite elegir WhatsApp como canal de las notificaciones. Solo se envía a quienes aceptaron recibir mensajes del club."
          form={form}
          setField={setField}
        />
        <ToggleRow
          idPrefix="whatsapp"
          field="mostrar_whatsapp_en_notificar"
          label="Mostrar WhatsApp al notificar desde las tablas"
          description="Ofrece WhatsApp, además del email, al notificar cuotas, morosidad y documentación."
          form={form}
          setField={setField}
          disabled={!enabled}
        />
      </ul>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <CompactField id="whatsapp_limite_diario" label="Límite de destinatarios en 24 horas" error={errors.whatsapp_limite_diario}>
          <div className="w-36">
            <IntegerInput
              id="whatsapp_limite_diario"
              unit="mensajes"
              maxLength={6}
              value={form.whatsapp_limite_diario}
              onChange={(value) => setField('whatsapp_limite_diario', value)}
              invalid={Boolean(errors.whatsapp_limite_diario)}
            />
          </div>
        </CompactField>
        <CompactField id="whatsapp_reserva_critica" label="Reservados para recibos de pago" error={errors.whatsapp_reserva_critica}>
          <div className="w-36">
            <IntegerInput
              id="whatsapp_reserva_critica"
              unit="mensajes"
              maxLength={6}
              value={form.whatsapp_reserva_critica}
              onChange={(value) => setField('whatsapp_reserva_critica', value)}
              invalid={Boolean(errors.whatsapp_reserva_critica)}
            />
          </div>
        </CompactField>
      </div>
      <p className="text-sm text-on-surface-variant">
        Meta permite empezar con 250 destinatarios por día; el límite sube al verificar el negocio. Pasadas 24 horas desde el último mensaje de la persona, solo se pueden enviar mensajes con plantillas aprobadas por Meta.
      </p>
    </SettingsSection>
  )
}

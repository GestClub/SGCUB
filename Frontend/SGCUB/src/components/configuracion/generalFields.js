// Settings of the general configuration the screen edits; they apply as soon as they are saved

export const ADDRESS_FIELDS = [
  'domicilio_calle',
  'domicilio_numero',
  'domicilio_piso',
  'domicilio_departamento',
  'domicilio_entre_calle_1',
  'domicilio_entre_calle_2',
  'domicilio_localidad',
  'domicilio_barrio',
]

export const NOTIFICATION_FIELDS = [
  'notificar_generacion_cuota',
  'notificar_recordatorio_vencimiento',
  'notificar_cuota_vencida',
  'notificar_modificacion_cuota',
  'notificar_cumpleanos',
  'notificar_documentacion_por_vencer',
]

export const CHANNEL_LABELS = {
  MAIL: 'Email',
  WHATSAPP: 'WhatsApp',
  AMBOS: 'Email y WhatsApp',
  NINGUNO: 'No enviar',
}

const CHANNEL_FIELDS = ['canal_recibo_pago_manual', 'canal_recibo_pago_validado', 'canal_recordatorio_vencimiento', 'canal_documentacion_por_vencer']

export const GENERAL_FIELD_LABELS = {
  club_nombre: 'Nombre del club',
  club_cuit: 'CUIT',
  club_telefono: 'Teléfono del club',
  club_email: 'Email del club',
  cuotas_vencidas_morosidad: 'Cuotas vencidas para considerar moroso',
  dias_alerta_documentos: 'Días de aviso antes del vencimiento',
  notificar_generacion_cuota: 'Notificación al generar la cuota',
  notificar_recordatorio_vencimiento: 'Recordatorio antes del vencimiento',
  notificar_cuota_vencida: 'Notificación al cumplirse un vencimiento',
  notificar_modificacion_cuota: 'Notificación de modificaciones en la cuota',
  notificar_cumpleanos: 'Saludos de cumpleaños',
  mensaje_cumpleanos: 'Mensaje de felicitación de cumpleaños',
  dias_recordatorio_vencimiento: 'Días de anticipación del recordatorio',
  email_nombre_remitente: 'Nombre del remitente',
  email_firma: 'Firma de los mails',
  email_limite_diario: 'Límite de emails en 24 horas',
  email_reserva_critica: 'Emails reservados para recibos de pago',
  canal_recibo_pago_manual: 'Recibo de los pagos registrados manualmente',
  canal_recibo_pago_validado: 'Recibo de los pagos validados por WhatsApp',
  canal_recordatorio_vencimiento: 'Canal del recordatorio de vencimiento',
  notificar_documentacion_por_vencer: 'Aviso de documentación por vencer',
  dias_notificar_documentacion: 'Días de anticipación del aviso de documentación',
  canal_documentacion_por_vencer: 'Canal del aviso de documentación',
  whatsapp_habilitado: 'Servicio de WhatsApp habilitado',
  mostrar_whatsapp_en_notificar: 'Mostrar WhatsApp al notificar desde las tablas',
  whatsapp_limite_diario: 'Límite de WhatsApp en 24 horas',
  whatsapp_reserva_critica: 'WhatsApp reservados para recibos de pago',
  procesar_comprobantes_whatsapp: 'Procesar comprobantes recibidos por WhatsApp',
  minutos_espera_respuesta: 'Minutos de espera antes de responder',
  responder_al_recibir_comprobante: 'Avisar la recepción al terminar la espera',
  enviar_recibo_en_ventana: 'Enviar el recibo por el chat dentro de las 24 horas',
  notificar_rechazo_comprobante: 'Aviso de comprobante rechazado',
  mensaje_respuesta_comprobante: 'Respuesta al recibir un comprobante',
  mensaje_respuesta_no_comprobante: 'Respuesta a mensajes que no son comprobantes',
  club_cbu: 'CBU o CVU del club',
  club_alias: 'Alias del club',
  verificar_cuenta_destino: 'Verificar la cuenta de destino de los comprobantes',
  dias_retencion_comprobantes: 'Días de retención de los comprobantes',
  ruta_backup: 'Carpeta de backup',
}

export const GENERAL_FIELDS = [...Object.keys(GENERAL_FIELD_LABELS), ...ADDRESS_FIELDS]

// Labels of the changed settings, with the address fields as a single "Domicilio del club"
export const generalChangeLabels = (fields) => [
  ...fields.filter((field) => !ADDRESS_FIELDS.includes(field)).map((field) => GENERAL_FIELD_LABELS[field]),
  ...(fields.some((field) => ADDRESS_FIELDS.includes(field)) ? ['Domicilio del club'] : []),
]

const MAX_TEXT_LENGTH = 40

const formatGeneralValue = (value) => {
  if (value === true) return 'Sí'
  if (value === false) return 'No'
  if (value === null || value === undefined || value === '') return '—'
  const text = String(value)
  return text.length > MAX_TEXT_LENGTH ? `${text.slice(0, MAX_TEXT_LENGTH)}…` : text
}

const displayValue = (field, value) => (CHANNEL_FIELDS.includes(field) ? CHANNEL_LABELS[value] ?? value : value)

// 'Calle 8 4100, Piso 2 B, Berisso': the locality name is only known for the saved address
const formatAddress = (values, localityName) => {
  const street = [values.domicilio_calle, values.domicilio_numero].filter(Boolean).join(' ')
  const floor = [values.domicilio_piso && `Piso ${values.domicilio_piso}`, values.domicilio_departamento].filter(Boolean).join(' ')
  return [street, floor, localityName].filter(Boolean).join(', ') || '—'
}

/**
 * Before/after rows of the settings that apply on save, for the changes summary.
 * The address is a single row and the logo is described by the file chosen.
 */
export const generalChangeRows = ({ changes, general, draft }) => {
  const rows = changes.general
    .filter((field) => !ADDRESS_FIELDS.includes(field))
    .map((field) => ({
      key: field,
      label: GENERAL_FIELD_LABELS[field],
      before: formatGeneralValue(displayValue(field, general[field])),
      after: formatGeneralValue(displayValue(field, draft.general[field])),
    }))
  if (changes.general.some((field) => ADDRESS_FIELDS.includes(field))) {
    const sameLocality = String(draft.general.domicilio_localidad ?? '') === String(general.domicilio_localidad ?? '')
    rows.push({
      key: 'domicilio',
      label: 'Domicilio del club',
      before: formatAddress(general, general.domicilio_localidad_nombre),
      after: formatAddress(draft.general, sameLocality ? general.domicilio_localidad_nombre : draft.general.domicilio_localidad_nombre),
    })
  }
  if (changes.logo) {
    rows.push({
      key: 'logo',
      label: 'Logo del club',
      before: general.club_logo ? 'Cargado' : 'Sin logo',
      after: draft.logo ? draft.logo.name : 'Sin logo',
    })
  }
  return rows
}

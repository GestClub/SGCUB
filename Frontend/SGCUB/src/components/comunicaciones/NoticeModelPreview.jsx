const VARIABLE_LABELS = {
  nombre: 'nombre de quien lee',
  socio: 'socio',
  club: 'club',
  periodo: 'período',
  vencimiento: 'vencimiento',
  cantidad: 'cantidad de cuotas',
  monto: 'monto',
  detalle: 'documentos',
  enlace: 'enlace al WhatsApp del club',
  texto: 'tu texto',
}

const TOKEN_PATTERN = /(\{\w+\}|\*[^*\n]+\*|_[^_\n]+_)/g

function VariableChip({ name }) {
  return (
    <span className="mx-0.5 inline-flex items-center rounded bg-primary/10 px-1.5 py-px font-mono text-[0.85em] text-primary" title="Se completa con los datos de cada destinatario">
      {VARIABLE_LABELS[name] ?? name}
    </span>
  )
}

function FormattedText({ text, values = {}, whatsapp = false }) {
  return (text || '').split(TOKEN_PATTERN).map((part, index) => {
    const variable = part.match(/^\{(\w+)\}$/)
    if (variable) {
      const value = values[variable[1]]
      return value ? <span key={index}>{value}</span> : <VariableChip key={index} name={variable[1]} />
    }
    if (whatsapp && /^\*[^*]+\*$/.test(part)) return <strong key={index}><FormattedText text={part.slice(1, -1)} values={values} whatsapp /></strong>
    if (whatsapp && /^_[^_]+_$/.test(part)) return <em key={index}><FormattedText text={part.slice(1, -1)} values={values} whatsapp /></em>
    return <span key={index}>{part}</span>
  })
}

function WhatsAppModel({ model, values }) {
  return (
    <div className="rounded-lg bg-[#efeae2] p-3">
      <div className="max-w-md whitespace-pre-line rounded-lg rounded-tl-none bg-white px-3 py-2 text-sm text-neutral-900 shadow-sm">
        {model.encabezado && <p className="mb-1.5 font-bold"><FormattedText text={model.encabezado} values={values} whatsapp /></p>}
        <p><FormattedText text={model.cuerpo} values={values} whatsapp /></p>
        {model.pie && <p className="mt-1.5 text-xs text-neutral-500"><FormattedText text={model.pie} values={values} /></p>}
      </div>
    </div>
  )
}

function EmailModel({ model, values }) {
  return (
    <div className="overflow-hidden rounded-lg border border-outline-variant/60 bg-surface-container-lowest">
      <p className="border-b border-outline-variant/40 bg-surface-container-low px-4 py-2 text-sm">
        <span className="font-semibold text-on-surface">Asunto: </span>
        <span className="text-on-surface-variant"><FormattedText text={model.asunto} values={values} /></span>
      </p>
      <div className="whitespace-pre-line px-4 py-3 text-sm text-on-surface">
        <FormattedText text={model.cuerpo} values={values} />
        <p className="mt-3 text-xs text-on-surface-variant">Al final se agregan la firma del club y los datos de contacto.</p>
      </div>
    </div>
  )
}

export default function NoticeModelPreview({ channel, model, values = {} }) {
  if (!model) return null
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-semibold text-on-surface">Así se arma el mensaje</p>
      {channel === 'MAIL' ? <EmailModel model={model} values={values} /> : <WhatsAppModel model={model} values={values} />}
      <p className="text-xs text-on-surface-variant">
        Lo resaltado se completa con los datos de cada destinatario.
        {channel === 'MAIL' ? ' El texto se edita en Configuración > Comunicaciones.' : ' El texto es el de la plantilla aprobada por Meta y no se puede cambiar desde acá.'}
      </p>
    </div>
  )
}

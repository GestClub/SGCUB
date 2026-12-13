import useClubName from '../../hooks/useClubName'

export default function WhatsAppConsentCheckbox({ id = 'acepta_whatsapp', checked, onChange, disabled = false, className = '' }) {
  const clubName = useClubName()
  return (
    <label htmlFor={id} className={`flex items-start gap-2.5 cursor-pointer select-none ${className}`}>
      <input
        id={id}
        type="checkbox"
        className="size-5 mt-0.5 shrink-0 accent-primary cursor-pointer disabled:cursor-not-allowed"
        checked={Boolean(checked)}
        onChange={(event) => onChange(event.target.checked)}
        disabled={disabled}
        aria-describedby={`${id}-ayuda`}
      />
      <span className="flex flex-col">
        <span className="text-base font-medium text-on-surface">Acepta recibir mensajes de WhatsApp del {clubName}</span>
        <span id={`${id}-ayuda`} className="text-sm text-on-surface-variant">
          Avisos de cuotas, recibos de pago y documentación. Solo se envían a quienes lo aceptan.
        </span>
      </span>
    </label>
  )
}

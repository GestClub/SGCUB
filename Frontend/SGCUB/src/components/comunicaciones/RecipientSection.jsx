import { useState } from 'react'

function RecipientList({ recipients }) {
  return (
    <ul className="max-h-48 overflow-y-auto divide-y divide-outline-variant/20">
      {recipients.map((recipient) => (
        <li key={recipient.key ?? recipient.socioId} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 px-3 py-2 text-sm">
          <span className="font-medium text-on-surface">{recipient.name}</span>
          {recipient.contact && <span className="min-w-0 truncate text-on-surface-variant">{recipient.contact}</span>}
          {recipient.reason && <span className="text-on-surface-variant">{recipient.reason}</span>}
        </li>
      ))}
    </ul>
  )
}

export default function RecipientSection({ id, icon, iconClass, title, toneClass, recipients }) {
  const [expanded, setExpanded] = useState(false)
  const listId = `${id}-list`
  return (
    <div className="rounded border border-outline-variant/30">
      <button
        type="button"
        onClick={() => setExpanded((current) => !current)}
        aria-expanded={expanded}
        aria-controls={listId}
        className={`w-full flex items-center gap-2 px-3 py-2.5 text-left text-base font-semibold rounded cursor-pointer hover:bg-surface-container-low transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 ${toneClass}`}
      >
        <span className={`material-symbols-outlined shrink-0 ${iconClass}`} style={{ fontSize: 20 }} aria-hidden="true">{icon}</span>
        <span className="flex-1">{title}</span>
        <span className={`material-symbols-outlined text-outline transition-transform motion-reduce:transition-none ${expanded ? 'rotate-180' : ''}`} style={{ fontSize: 20 }} aria-hidden="true">expand_more</span>
      </button>
      {expanded && (
        <div id={listId} className="border-t border-outline-variant/30">
          <RecipientList recipients={recipients} />
        </div>
      )}
    </div>
  )
}

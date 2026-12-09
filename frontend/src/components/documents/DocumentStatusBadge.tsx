import type { DocumentStatus } from '../../types/api'

const STYLES: Record<DocumentStatus, { label: string; icon: string; className: string }> = {
  uploaded: { label: 'Queued', icon: '◌', className: 'bg-stone-100 text-stone-700' },
  processing: { label: 'Processing', icon: '◐', className: 'bg-amber-50 text-amber-800' },
  ready: { label: 'Ready', icon: '●', className: 'bg-emerald-50 text-emerald-800' },
  failed: { label: 'Failed', icon: '✕', className: 'bg-red-50 text-red-800' },
}

/** Status is always written out, never shown by colour alone. */
export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const style = STYLES[status]
  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs ${style.className}`}
    >
      <span aria-hidden="true">{style.icon}</span>
      {style.label}
    </span>
  )
}

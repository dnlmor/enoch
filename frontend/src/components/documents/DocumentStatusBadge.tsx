import type { DocumentStatus } from '../../types/api'
import { Spinner } from '../ui/Icons'

const LABELS: Record<DocumentStatus, string> = {
  uploaded: 'Queued',
  processing: 'Processing',
  ready: 'Ready',
  failed: 'Failed',
}

/** Status is always written out, never shown by colour alone. */
export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  if (status === 'uploaded' || status === 'processing') {
    return (
      <span className="inline-flex items-center gap-1 text-accent">
        <Spinner className="size-3" />
        {LABELS[status]}
      </span>
    )
  }
  return (
    <span
      className={`inline-flex items-center gap-1 ${status === 'failed' ? 'text-red-700' : 'text-zinc-500'}`}
    >
      <span
        aria-hidden="true"
        className={`size-1.5 rounded-full ${status === 'failed' ? 'bg-red-500' : 'bg-emerald-500'}`}
      />
      {LABELS[status]}
    </span>
  )
}

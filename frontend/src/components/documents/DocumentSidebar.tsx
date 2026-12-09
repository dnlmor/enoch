import type { DocumentInfo } from '../../types/api'
import { ErrorBanner } from '../ui/ErrorBanner'
import { DocumentList } from './DocumentList'
import { DocumentUpload } from './DocumentUpload'
import { StorageMeter } from './StorageMeter'

interface DocumentSidebarProps {
  documents: DocumentInfo[] | undefined
  loadError: Error | null
  onRetry: () => void
  selectedIds: Set<string>
  onToggle: (id: string) => void
  onDeleted: (id: string) => void
}

export function DocumentSidebar(props: DocumentSidebarProps) {
  const usedBytes = props.documents?.reduce((sum, d) => sum + d.size_bytes, 0) ?? 0
  const readyCount = props.documents?.filter((d) => d.status === 'ready').length ?? 0
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <DocumentUpload usedBytes={usedBytes} />
      <section
        aria-labelledby="documents-heading"
        className="min-h-0 flex-1 overflow-y-auto px-2 pt-4 pb-2"
      >
        <div className="mb-1 flex items-baseline justify-between px-1">
          <h2 id="documents-heading" className="text-xs font-medium text-zinc-500">
            Library
          </h2>
          {readyCount > 0 && (
            <span className="text-xs text-zinc-400 tabular-nums">
              {props.selectedIds.size} of {readyCount} selected
            </span>
          )}
        </div>
        {props.loadError ? (
          <div className="px-1">
            <ErrorBanner
              title="Could not load documents"
              message={props.loadError.message}
              onRetry={props.onRetry}
            />
          </div>
        ) : props.documents === undefined ? (
          <p className="px-1 text-zinc-500">Loading…</p>
        ) : (
          <DocumentList
            documents={props.documents}
            selectedIds={props.selectedIds}
            onToggle={props.onToggle}
            onDeleted={props.onDeleted}
          />
        )}
      </section>
      {props.documents !== undefined && <StorageMeter documents={props.documents} />}
    </div>
  )
}

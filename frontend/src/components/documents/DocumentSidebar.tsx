import type { DocumentInfo } from '../../types/api'
import { ErrorBanner } from '../ui/ErrorBanner'
import { DocumentList } from './DocumentList'
import { DocumentUpload } from './DocumentUpload'

interface DocumentSidebarProps {
  documents: DocumentInfo[] | undefined
  loadError: Error | null
  onRetry: () => void
  selectedIds: Set<string>
  onToggle: (id: string) => void
  onDeleted: (id: string) => void
}

export function DocumentSidebar(props: DocumentSidebarProps) {
  const readyCount = props.documents?.filter((d) => d.status === 'ready').length ?? 0
  return (
    <div className="flex h-full flex-col gap-4">
      <DocumentUpload />
      <section aria-labelledby="documents-heading" className="min-h-0 flex-1 overflow-y-auto">
        <div className="mb-2 flex items-baseline justify-between">
          <h2 id="documents-heading" className="text-sm font-semibold text-stone-900">
            Documents
          </h2>
          {readyCount > 0 && (
            <span className="text-xs text-stone-500">
              {props.selectedIds.size} of {readyCount} selected
            </span>
          )}
        </div>
        {props.loadError ? (
          <ErrorBanner
            title="Could not load documents"
            message={props.loadError.message}
            onRetry={props.onRetry}
          />
        ) : props.documents === undefined ? (
          <p className="text-sm text-stone-500">Loading…</p>
        ) : (
          <DocumentList
            documents={props.documents}
            selectedIds={props.selectedIds}
            onToggle={props.onToggle}
            onDeleted={props.onDeleted}
          />
        )}
      </section>
    </div>
  )
}

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { DOCUMENTS_KEY } from '../../hooks/useDocuments'
import { formatBytes } from '../../lib/format'
import { ApiError, deleteDocument } from '../../services/api'
import type { DocumentInfo } from '../../types/api'
import { DocumentStatusBadge } from './DocumentStatusBadge'

interface DocumentListProps {
  documents: DocumentInfo[]
  selectedIds: Set<string>
  onToggle: (id: string) => void
  onDeleted: (id: string) => void
}

export function DocumentList({ documents, selectedIds, onToggle, onDeleted }: DocumentListProps) {
  if (documents.length === 0) {
    return <p className="text-sm text-stone-500">No documents yet.</p>
  }
  return (
    <ul className="space-y-2" aria-label="Your documents">
      {documents.map((doc) => (
        <DocumentRow
          key={doc.id}
          doc={doc}
          selected={selectedIds.has(doc.id)}
          onToggle={() => onToggle(doc.id)}
          onDeleted={() => onDeleted(doc.id)}
        />
      ))}
    </ul>
  )
}

function DocumentRow({
  doc,
  selected,
  onToggle,
  onDeleted,
}: {
  doc: DocumentInfo
  selected: boolean
  onToggle: () => void
  onDeleted: () => void
}) {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const remove = useMutation({
    mutationFn: () => deleteDocument(doc.id),
    onSuccess: () => {
      onDeleted()
      return queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY })
    },
  })
  const ready = doc.status === 'ready'
  const checkboxId = `doc-${doc.id}`

  return (
    <li
      className={`rounded-lg border bg-white p-3 ${selected ? 'border-stone-400' : 'border-stone-200'}`}
    >
      <div className="flex items-start gap-2">
        <input
          id={checkboxId}
          type="checkbox"
          checked={selected}
          disabled={!ready}
          onChange={onToggle}
          className="mt-1 size-4 accent-stone-800"
        />
        <div className="min-w-0 flex-1">
          <label
            htmlFor={checkboxId}
            className="block truncate text-sm font-medium text-stone-900"
            title={doc.filename}
          >
            {doc.filename}
          </label>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-stone-500">
            <DocumentStatusBadge status={doc.status} />
            {doc.page_count !== null && <span>{doc.page_count} pages</span>}
            <span>{formatBytes(doc.size_bytes)}</span>
          </div>
          {doc.status === 'failed' && doc.error_message && (
            <p className="mt-1 text-xs text-red-700">{doc.error_message}</p>
          )}
          {remove.isError && (
            <p role="alert" className="mt-1 text-xs text-red-700">
              {remove.error instanceof ApiError ? remove.error.message : 'Could not delete.'}
            </p>
          )}
        </div>
        {!confirming ? (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            aria-label={`Delete ${doc.filename}`}
            className="rounded px-1.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
          >
            ✕
          </button>
        ) : (
          <div className="flex gap-1 text-xs">
            <button
              type="button"
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="rounded bg-red-700 px-2 py-0.5 font-medium text-white disabled:opacity-50"
            >
              {remove.isPending ? 'Deleting…' : 'Delete'}
            </button>
            <button
              type="button"
              onClick={() => setConfirming(false)}
              className="rounded px-2 py-0.5 text-stone-600 hover:bg-stone-100"
            >
              Cancel
            </button>
          </div>
        )}
      </div>
    </li>
  )
}

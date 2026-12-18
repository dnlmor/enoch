import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { DOCUMENTS_KEY } from '../../hooks/useDocuments'
import { formatBytes } from '../../lib/format'
import { ApiError, deleteDocument } from '../../services/api'
import type { DocumentInfo } from '../../types/api'
import { CheckIcon, FileIcon, SummaryIcon, TrashIcon } from '../ui/Icons'
import { DocumentStatusBadge } from './DocumentStatusBadge'

interface DocumentListProps {
  documents: DocumentInfo[]
  selectedIds: Set<string>
  onToggle: (id: string) => void
  onDeleted: (id: string) => void
  onSummary: (document: DocumentInfo) => void
}

export function DocumentList({
  documents,
  selectedIds,
  onToggle,
  onDeleted,
  onSummary,
}: DocumentListProps) {
  if (documents.length === 0) {
    return (
      <p className="px-1 py-2 text-zinc-500">
        No documents yet. Uploaded PDFs and slides appear here, ready to search.
      </p>
    )
  }
  return (
    <ul className="space-y-px" aria-label="Your documents">
      {documents.map((doc) => (
        <DocumentRow
          key={doc.id}
          doc={doc}
          selected={selectedIds.has(doc.id)}
          onToggle={() => onToggle(doc.id)}
          onDeleted={() => onDeleted(doc.id)}
          onSummary={() => onSummary(doc)}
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
  onSummary,
}: {
  doc: DocumentInfo
  selected: boolean
  onToggle: () => void
  onDeleted: () => void
  onSummary: () => void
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
      className={`group relative rounded-md px-2 py-1.5 transition-colors ${
        selected ? 'bg-white shadow-[0_0_0_1px_var(--color-zinc-200)]' : 'hover:bg-zinc-100'
      }`}
    >
      <div className="flex items-start gap-2.5">
        <span className="relative mt-0.5 inline-flex size-4 shrink-0">
          <input
            id={checkboxId}
            type="checkbox"
            checked={selected}
            disabled={!ready}
            onChange={onToggle}
            className="peer size-4 cursor-pointer appearance-none rounded border border-zinc-300 bg-white checked:border-accent checked:bg-accent disabled:cursor-not-allowed disabled:bg-zinc-100"
          />
          <CheckIcon
            width="12"
            height="12"
            strokeWidth="2"
            className="pointer-events-none absolute top-0.5 left-0.5 hidden text-white peer-checked:block"
          />
        </span>
        <div className="min-w-0 flex-1">
          <label
            htmlFor={checkboxId}
            className={`flex items-center gap-1.5 truncate text-[13px] font-medium ${ready ? 'cursor-pointer text-zinc-900' : 'text-zinc-600'}`}
            title={doc.filename}
          >
            <FileIcon width="14" height="14" className="shrink-0 text-zinc-400" />
            <span className="truncate">{doc.filename}</span>
          </label>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-zinc-500 tabular-nums">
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
          {confirming && (
            <div className="mt-1.5 flex items-center gap-1.5 text-xs">
              <span className="text-zinc-600">
                Delete this document? Past chats keep their quotes.
              </span>
              <button
                type="button"
                onClick={() => remove.mutate()}
                disabled={remove.isPending}
                className="rounded bg-red-600 px-2 py-0.5 font-medium text-white hover:bg-red-700 disabled:opacity-50"
              >
                {remove.isPending ? 'Deleting…' : 'Delete'}
              </button>
              <button
                type="button"
                onClick={() => setConfirming(false)}
                className="rounded px-2 py-0.5 text-zinc-600 hover:bg-zinc-200"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
        {!confirming && ready && (
          <button
            type="button"
            onClick={onSummary}
            aria-label={`Summary of ${doc.filename}`}
            title="Summary"
            className="inline-flex size-6 shrink-0 items-center justify-center rounded text-zinc-400 opacity-0 group-hover:opacity-100 hover:bg-zinc-200 hover:text-zinc-700 focus-visible:opacity-100"
          >
            <SummaryIcon width="14" height="14" />
          </button>
        )}
        {!confirming && (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            aria-label={`Delete ${doc.filename}`}
            className="inline-flex size-6 shrink-0 items-center justify-center rounded text-zinc-400 opacity-0 group-hover:opacity-100 hover:bg-zinc-200 hover:text-zinc-700 focus-visible:opacity-100"
          >
            <TrashIcon width="14" height="14" />
          </button>
        )}
      </div>
    </li>
  )
}

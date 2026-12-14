import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { ApiError, createSummary, getSummary } from '../../services/api'
import type { DocumentInfo } from '../../types/api'
import { AnswerText } from '../chat/AnswerText'
import { CitationList } from '../chat/CitationList'
import { ErrorBanner } from '../ui/ErrorBanner'
import { CloseIcon, Spinner } from '../ui/Icons'

const summaryKey = (id: string) => ['summary', id] as const

/** A document's summary, written on demand and then saved. */
export function SummaryPanel({
  document,
  onClose,
}: {
  document: DocumentInfo
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const closeRef = useRef<HTMLButtonElement>(null)
  const saved = useQuery({
    queryKey: summaryKey(document.id),
    queryFn: () => getSummary(document.id),
  })
  const write = useMutation({
    mutationFn: () => createSummary(document.id),
    onSuccess: (summary) => queryClient.setQueryData(summaryKey(document.id), summary),
  })

  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const summary = saved.data
  const messageId = `summary-${document.id}`

  return (
    <div
      className="fixed inset-0 z-20 flex items-start justify-center bg-zinc-900/20 p-4 pt-[8vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="summary-title"
        className="flex max-h-[84vh] w-full max-w-2xl flex-col rounded-xl border border-zinc-200 bg-white shadow-[0_12px_40px_rgb(0_0_0/0.12)]"
      >
        <header className="flex items-start justify-between gap-3 border-b border-zinc-200 px-4 py-3">
          <div className="min-w-0">
            <h2 id="summary-title" className="font-semibold text-zinc-900">
              Summary
            </h2>
            <p className="truncate text-xs text-zinc-500" title={document.filename}>
              {document.filename}
            </p>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close summary"
            className="inline-flex size-7 items-center justify-center rounded-md text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900"
          >
            <CloseIcon />
          </button>
        </header>

        <div className="overflow-y-auto px-4 py-4">
          {saved.isPending ? (
            <p className="flex items-center gap-2 text-zinc-500">
              <Spinner /> Loading…
            </p>
          ) : saved.isError ? (
            <ErrorBanner
              title="Could not load the summary"
              message={saved.error.message}
              onRetry={() => void saved.refetch()}
            />
          ) : write.isPending ? (
            <div role="status" className="flex items-center gap-2 text-zinc-600">
              <Spinner /> Writing the summary. This usually takes 10 to 30 seconds.
            </div>
          ) : summary ? (
            <>
              <AnswerText
                text={summary.summary}
                messageId={messageId}
                citations={summary.citations}
                onCite={(ids) => {
                  const card = window.document.getElementById(`${messageId}-${ids[0]}`)
                  card?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
                  card?.focus()
                }}
              />
              <CitationList citations={summary.citations} messageId={messageId} />
            </>
          ) : (
            <div className="py-4 text-center">
              <p className="text-zinc-700">No summary yet.</p>
              <p className="mt-1 text-[13px] text-zinc-500">
                Enoch writes it from the document's own text, with page citations.
              </p>
            </div>
          )}
          {write.isError && (
            <div className="mt-3">
              <ErrorBanner
                title="Could not write the summary"
                message={
                  write.error instanceof ApiError ? write.error.message : 'Something went wrong.'
                }
                onRetry={() => write.mutate()}
              />
            </div>
          )}
        </div>

        <footer className="flex items-center justify-between gap-3 border-t border-zinc-200 px-4 py-3">
          <p className="text-xs text-zinc-500 tabular-nums">
            {summary
              ? summary.passages_used < summary.passages_total
                ? `Based on ${summary.passages_used} of ${summary.passages_total} passages spread through the document.`
                : `Based on all ${summary.passages_total} passages of the document.`
              : ''}
          </p>
          <button
            type="button"
            onClick={() => write.mutate()}
            disabled={write.isPending || saved.isPending}
            className="inline-flex h-8 shrink-0 items-center rounded-lg bg-accent px-3 text-[13px] font-medium text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-zinc-200 disabled:text-zinc-400"
          >
            {summary ? 'Rewrite summary' : 'Write summary'}
          </button>
        </footer>
      </div>
    </div>
  )
}

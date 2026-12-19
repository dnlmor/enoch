import { useState } from 'react'
import { formatPages } from '../../lib/format'
import type { Citation } from '../../types/api'
import { FileIcon } from '../ui/Icons'

const LONG_EXCERPT = 260

export function CitationCard({ citation, messageId }: { citation: Citation; messageId: string }) {
  const [expanded, setExpanded] = useState(false)
  const long = citation.excerpt.length > LONG_EXCERPT
  return (
    <li
      id={`${messageId}-${citation.source_id}`}
      tabIndex={-1}
      className="scroll-mt-24 rounded-lg border border-zinc-200 bg-white p-3 transition-shadow target:border-accent-line target:shadow-[0_0_0_3px_var(--color-accent-soft)]"
    >
      <div className="flex min-w-0 items-center gap-2 text-xs">
        <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-accent px-1 text-[11px] font-semibold text-white tabular-nums">
          {citation.source_id.slice(1)}
        </span>
        <FileIcon width="13" height="13" className="shrink-0 text-zinc-400" />
        <span className="truncate font-medium text-zinc-800" title={citation.filename}>
          {citation.filename}
        </span>
        <span className="shrink-0 text-zinc-500 tabular-nums">
          {formatPages(citation.page_numbers, citation.filename)}
        </span>
        {citation.from_picture && (
          <span className="shrink-0 rounded border border-amber-200 bg-amber-50 px-1.5 text-[11px] text-amber-900">
            Picture, described by Enoch
          </span>
        )}
      </div>
      <p
        className={`mt-2 text-[13px] leading-relaxed text-zinc-600 ${long && !expanded ? 'line-clamp-4' : ''}`}
      >
        {citation.excerpt}
      </p>
      {long && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((open) => !open)}
          className="mt-1 text-xs font-medium text-accent hover:text-accent-hover"
        >
          {expanded ? 'Show less' : 'Show full excerpt'}
        </button>
      )}
    </li>
  )
}

export function CitationList({
  citations,
  messageId,
}: {
  citations: Citation[]
  messageId: string
}) {
  if (citations.length === 0) return null
  return (
    <section aria-label="Sources" className="mt-3">
      <h3 className="mb-1.5 px-0.5 text-xs font-medium text-zinc-500">
        {citations.length === 1 ? '1 source' : `${citations.length} sources`}
      </h3>
      <ol className="grid gap-2 sm:grid-cols-2">
        {citations.map((c) => (
          <CitationCard key={c.source_id} citation={c} messageId={messageId} />
        ))}
      </ol>
    </section>
  )
}

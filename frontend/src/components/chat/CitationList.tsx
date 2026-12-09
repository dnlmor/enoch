import { formatPages } from '../../lib/format'
import type { Citation } from '../../types/api'

export function CitationCard({ citation, messageId }: { citation: Citation; messageId: string }) {
  return (
    <li
      id={`${messageId}-${citation.source_id}`}
      tabIndex={-1}
      className="scroll-mt-24 rounded-lg border border-stone-200 bg-stone-50 p-3 text-sm target:border-stone-500 target:bg-white"
    >
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="rounded bg-stone-800 px-1.5 text-xs font-semibold text-white">
          {citation.source_id}
        </span>
        <span className="font-medium text-stone-900">{citation.filename}</span>
        <span className="text-stone-500">{formatPages(citation.page_numbers)}</span>
      </div>
      <blockquote className="mt-2 border-l-2 border-stone-300 pl-3 text-stone-600">
        {citation.excerpt}
      </blockquote>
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
    <section aria-label="Sources" className="mt-4">
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-stone-500 uppercase">Sources</h3>
      <ol className="space-y-2">
        {citations.map((c) => (
          <CitationCard key={c.source_id} citation={c} messageId={messageId} />
        ))}
      </ol>
    </section>
  )
}

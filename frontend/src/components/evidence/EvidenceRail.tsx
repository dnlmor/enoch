import { useEffect, useMemo, useRef, useState } from 'react'
import { formatPages, isSlides } from '../../lib/format'
import { documentFileUrl } from '../../services/api'
import { highlightParts, matchTerms, shortName } from '../../lib/sources'
import type { Citation } from '../../types/api'
import { CloseIcon, FileIcon } from '../ui/Icons'
import { useEvidence, type Focus } from '../../hooks/useEvidence'

const LONG_EXCERPT = 240

/** The pinned panel of source passages for one answer, synced with the answer text. */
export function EvidenceRail() {
  const { evidence, hovered, pinned, setRailOpen, pin } = useEvidence()
  const focus: Focus | null = hovered ?? pinned
  const terms = useMemo(() => matchTerms(focus?.claim ?? ''), [focus])
  const listRef = useRef<HTMLOListElement>(null)

  // Bring the first pinned passage into view when the user picks a source.
  useEffect(() => {
    const first = pinned?.ids[0]
    if (!first || !evidence) return
    const el = listRef.current?.querySelector<HTMLElement>(`[data-source="${first}"]`)
    el?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
  }, [pinned, evidence])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-start justify-between gap-3 border-b border-zinc-200 px-4 py-3">
        <div className="min-w-0">
          <h2 className="text-[13px] font-semibold text-zinc-900">Sources</h2>
          <p className="truncate text-xs text-zinc-500" title={evidence?.question}>
            {evidence ? evidence.question : 'Sources for an answer appear here.'}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setRailOpen(false)}
          aria-label="Close sources"
          className="inline-flex size-7 shrink-0 items-center justify-center rounded-md text-zinc-500 hover:bg-zinc-200/60 hover:text-zinc-800"
        >
          <CloseIcon />
        </button>
      </div>
      {evidence && evidence.citations.length > 0 ? (
        <>
          <p className="shrink-0 px-4 pt-3 text-xs text-zinc-500">
            {focus
              ? 'Showing the passages behind the highlighted claim. Shared words are marked.'
              : 'Point at a sentence in the answer to see the passages behind it.'}
          </p>
          <ol ref={listRef} className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 pt-2 pb-4">
            {evidence.citations.map((citation) => {
              const inFocus = focus?.ids.includes(citation.source_id) ?? false
              return (
                <Passage
                  key={citation.source_id}
                  citation={citation}
                  state={focus === null ? 'idle' : inFocus ? 'focus' : 'dim'}
                  expanded={pinned?.ids.includes(citation.source_id) ?? false}
                  terms={inFocus ? terms : undefined}
                  onPick={() =>
                    pin(evidence, { ids: [citation.source_id], claim: focus?.claim ?? '' })
                  }
                />
              )
            })}
          </ol>
        </>
      ) : (
        <p className="px-4 py-6 text-[13px] text-zinc-500">
          Ask a question and the passages Enoch quoted will be listed here, next to the answer.
        </p>
      )}
    </div>
  )
}

function Passage({
  citation,
  state,
  expanded,
  terms,
  onPick,
}: {
  citation: Citation
  state: 'idle' | 'focus' | 'dim'
  expanded: boolean
  terms?: Set<string>
  onPick: () => void
}) {
  const [showAll, setShowAll] = useState(false)
  const long = citation.excerpt.length > LONG_EXCERPT
  const full = expanded || showAll || !long
  const parts = terms
    ? highlightParts(citation.excerpt, terms)
    : [{ text: citation.excerpt, hit: false }]
  return (
    <li
      data-source={citation.source_id}
      className={`scroll-my-3 rounded-lg border bg-white transition-[opacity,border-color,box-shadow] duration-200 ${
        state === 'focus'
          ? 'border-accent-line shadow-[0_0_0_3px_var(--color-accent-soft)]'
          : 'border-zinc-200'
      } ${state === 'dim' ? 'opacity-40' : ''}`}
    >
      <button
        type="button"
        onClick={onPick}
        aria-label={`Source ${citation.source_id.slice(1)}: ${citation.filename}, ${formatPages(citation.page_numbers, citation.filename)}`}
        className="flex w-full min-w-0 items-center gap-2 rounded-t-lg px-3 pt-2.5 text-left text-xs"
      >
        <FileIcon width="13" height="13" className="shrink-0 text-zinc-400" />
        <span className="truncate font-medium text-zinc-800" title={citation.filename}>
          {shortName(citation.filename, 40)}
        </span>
        <span className="shrink-0 text-zinc-500 tabular-nums">
          {formatPages(citation.page_numbers, citation.filename)}
        </span>
        {citation.from_picture && (
          <span className="shrink-0 rounded border border-amber-200 bg-amber-50 px-1.5 text-[11px] text-amber-900">
            Picture, described by Enoch
          </span>
        )}
      </button>
      <p
        className={`px-3 pt-1.5 text-[13px] leading-relaxed text-zinc-700 ${full ? '' : 'line-clamp-3'} ${long ? '' : 'pb-3'}`}
      >
        {parts.map((p, i) =>
          p.hit ? (
            <mark key={i} className="rounded-[2px] bg-accent-soft text-zinc-950">
              {p.text}
            </mark>
          ) : (
            <span key={i}>{p.text}</span>
          ),
        )}
      </p>
      {long && !expanded && (
        <button
          type="button"
          aria-expanded={showAll}
          onClick={() => setShowAll((s) => !s)}
          className="px-3 pt-1 pb-2.5 text-xs font-medium text-accent hover:text-accent-hover"
        >
          {showAll ? 'Show less' : 'Show the full passage'}
        </button>
      )}
      {long && expanded && <div className="pb-3" />}
      <OpenOriginal citation={citation} />
    </li>
  )
}

/** Opens the cited page of the original PDF (the passage is shown above), or downloads
 * the presentation, which browsers can't display. */
function OpenOriginal({ citation }: { citation: Citation }) {
  const page = citation.page_numbers.length ? Math.min(...citation.page_numbers) : undefined
  const slides = isSlides(citation.filename)
  const className =
    'mx-3 mb-2.5 -mt-1 inline-block text-xs font-medium text-accent hover:text-accent-hover'
  return slides ? (
    <a
      href={documentFileUrl(citation.document_id)}
      download={citation.filename}
      className={className}
    >
      Download the slides
    </a>
  ) : (
    <a
      href={documentFileUrl(citation.document_id, page)}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
    >
      {page ? `Open page ${page} in the PDF` : 'Open the PDF'}
    </a>
  )
}

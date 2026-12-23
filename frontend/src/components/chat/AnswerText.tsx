import { Fragment, type ReactNode } from 'react'
import { parseIdeaCards, type IdeaCard } from '../../lib/ideas'
import { groupAriaLabel, groupLabel, groupSources, splitReasoning } from '../../lib/sources'
import type { Citation } from '../../types/api'

/** One or more [S#] markers in a row, e.g. "[S1][S2]" or "[S1] [S2]". */
const MARKER_RUN = /((?:\s*\[S\d+\])+)/g
const MARKER = /\[(S\d+)\]/g
const BULLET = /^\s*[-*•]\s+/
const NUMBERED = /^\s*\d+[.)]\s+/
/** "Term: rest" at the start of a list item, with a short term. */
const LEAD_IN = /^([^:[\]\n]{2,40}?):\s+/

interface AnswerTextProps {
  text: string
  messageId: string
  citations: Citation[]
  /** A source chip was clicked: its IDs and the claim it supports. */
  onCite?: (ids: string[], claim: string) => void
  /** The pointer entered (or left, with null) a cited claim. */
  onFocusClaim?: (ids: string[] | null, claim: string) => void
  /** Source IDs currently shown in the evidence rail, drawn as active. */
  activeIds?: ReadonlySet<string>
}

type Block = { kind: 'p'; text: string } | { kind: 'ul' | 'ol'; items: string[] }

/** Splits the answer into paragraphs and the lists the model already wrote line by line. */
function toBlocks(text: string): Block[] {
  const blocks: Block[] = []
  for (const chunk of text.split(/\n{2,}/)) {
    let paragraph: string[] = []
    const flush = () => {
      if (paragraph.length) blocks.push({ kind: 'p', text: paragraph.join(' ') })
      paragraph = []
    }
    for (const line of chunk.split('\n')) {
      const kind = BULLET.test(line) ? 'ul' : NUMBERED.test(line) ? 'ol' : null
      if (kind === null) {
        if (line.trim()) paragraph.push(line.trim())
        continue
      }
      flush()
      const item = line.replace(kind === 'ul' ? BULLET : NUMBERED, '')
      const last = blocks[blocks.length - 1]
      if (last && last.kind === kind) last.items.push(item)
      else blocks.push({ kind, items: [item] })
    }
    flush()
  }
  return blocks
}

function Bold({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*)/).map((part, i) =>
        part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
          <strong key={i} className="font-semibold text-zinc-950">
            {part.slice(2, -2)}
          </strong>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  )
}

function Inline({
  text,
  props,
  leadIn,
}: {
  text: string
  props: AnswerTextProps
  leadIn?: boolean
}) {
  const parts = text.split(MARKER_RUN)
  const nodes: ReactNode[] = []
  let rest = parts[0]
  if (leadIn) {
    const match = LEAD_IN.exec(rest)
    if (match && !rest.startsWith('**')) {
      nodes.push(
        <strong key="lead" className="font-semibold text-zinc-950">
          {match[1]}:
        </strong>,
        ' ',
      )
      rest = rest.slice(match[0].length)
    }
  }
  parts[0] = rest
  for (let i = 0; i < parts.length; i += 2) {
    const claim = parts[i]
    const run = parts[i + 1]
    if (run === undefined) {
      if (claim) nodes.push(<Bold key={i} text={claim} />)
      continue
    }
    const ids = [...run.matchAll(MARKER)].map((m) => m[1])
    const active = ids.some((id) => props.activeIds?.has(id))
    const claimText = claim.replace(/\*\*/g, '').trim()
    nodes.push(
      <span
        key={i}
        data-claim-ids={ids.join(' ')}
        onMouseEnter={() => props.onFocusClaim?.(ids, claimText)}
        onMouseLeave={() => props.onFocusClaim?.(null, claimText)}
        className={`rounded-[3px] transition-colors duration-150 ${active ? 'bg-accent-soft' : 'hover:bg-zinc-100'}`}
      >
        <Bold text={claim} />
        {groupSources(ids, props.citations).map((group) => {
          const groupActive = group.ids.some((id) => props.activeIds?.has(id))
          return (
            <button
              key={group.ids.join('-')}
              type="button"
              data-source-ids={group.ids.join(' ')}
              aria-label={groupAriaLabel(group)}
              title={group.filename || undefined}
              onClick={() => props.onCite?.(group.ids, claimText)}
              className={`mr-px ml-1 inline-flex h-[19px] max-w-[18rem] translate-y-[-1px] items-center rounded-full border px-1.5 align-middle text-[11.5px] leading-none font-medium whitespace-nowrap tabular-nums transition-colors ${
                groupActive
                  ? 'border-accent-line bg-accent-soft text-accent'
                  : 'border-zinc-200 bg-white text-zinc-500 hover:border-accent-line hover:text-accent'
              }`}
            >
              <span className="truncate">{groupLabel(group)}</span>
            </button>
          )
        })}
      </span>,
    )
  }
  return <>{nodes}</>
}

/** Renders an answer: paragraphs, lists, and each [S#] run as a document-and-page chip. */
function Blocks({ text, props }: { text: string; props: AnswerTextProps }) {
  return (
    <>
      {toBlocks(text).map((block, b) =>
        block.kind === 'p' ? (
          <p key={b}>
            <Inline text={block.text} props={props} />
          </p>
        ) : (
          <List key={b} ordered={block.kind === 'ol'}>
            {block.items.map((item, i) => (
              <li key={i} className="pl-1.5 marker:text-zinc-400">
                <Inline text={item} props={props} leadIn />
              </li>
            ))}
          </List>
        ),
      )}
    </>
  )
}

/** Renders an answer: paragraphs, lists, each [S#] run as a document-and-page chip, and
 * Enoch's own reasoning set apart from what the documents state. */
export function AnswerText(props: AnswerTextProps) {
  const ideas = parseIdeaCards(props.text)
  if (ideas) {
    return (
      <div className="max-w-[68ch] space-y-3.5 text-[15px] leading-[1.7] text-zinc-800">
        {ideas.intro && <Blocks text={ideas.intro} props={props} />}
        <ol aria-label="Ideas" className="space-y-3">
          {ideas.cards.map((card, i) => (
            <IdeaCardView key={i} card={card} props={props} />
          ))}
        </ol>
      </div>
    )
  }
  const { facts, reasoning } = splitReasoning(props.text)
  return (
    <div className="max-w-[68ch] space-y-3.5 text-[15px] leading-[1.7] text-zinc-800">
      {facts && <Blocks text={facts} props={props} />}
      {reasoning && (
        <section
          aria-label="Enoch's reasoning"
          className="space-y-3 border-l-2 border-accent-line pl-4"
        >
          <div>
            <h4 className="text-[13px] font-semibold text-zinc-900">Enoch's reasoning</h4>
            <p className="text-xs leading-relaxed text-zinc-500">
              Worked out from the cited facts. The documents don't state this directly.
            </p>
          </div>
          <Blocks text={reasoning} props={props} />
        </section>
      )}
    </div>
  )
}

function List({ ordered, children }: { ordered: boolean; children: ReactNode }) {
  const className = `space-y-1.5 pl-5 ${ordered ? 'list-decimal' : 'list-disc'}`
  return ordered ? (
    <ol className={className}>{children}</ol>
  ) : (
    <ul className={className}>{children}</ul>
  )
}

const KIND_LABEL = { idea: 'Idea', for: 'For', against: 'Against' } as const

/** One idea: the cited facts it builds on, then Enoch's reasoning, assumptions and what
 * to check, set apart as not stated in the documents. */
function IdeaCardView({ card, props }: { card: IdeaCard; props: AnswerTextProps }) {
  const own = (
    [
      ['Why', card.why],
      ['Assumes', card.assumes],
      ['To check', card.check],
    ] as const
  ).filter(([, text]) => text)
  return (
    <li className="rounded-lg border border-zinc-200 bg-white px-4 py-3.5">
      <h4 className="text-[15px] leading-snug font-semibold text-zinc-950">
        <span className="mr-2 text-[11.5px] font-semibold tracking-wide text-accent uppercase">
          {KIND_LABEL[card.kind]}
        </span>
        {card.title}
      </h4>
      <p className="mt-2">
        <span className="font-medium text-zinc-900">From the documents: </span>
        {card.evidence ? (
          <Inline text={card.evidence} props={props} />
        ) : (
          <span className="text-zinc-500">nothing on this.</span>
        )}
      </p>
      {own.length > 0 && (
        <section
          aria-label="Enoch's reasoning"
          className="mt-2.5 border-l-2 border-accent-line pl-3 text-[14px] leading-relaxed"
        >
          <dl className="space-y-1">
            {own.map(([label, text]) => (
              <div key={label}>
                <dt className="inline font-medium text-zinc-900">{label}: </dt>
                <dd className="inline text-zinc-700">
                  <Inline text={text} props={props} />
                </dd>
              </div>
            ))}
          </dl>
          <p className="pt-1 text-xs text-zinc-500">
            Enoch's reasoning. The documents don't state this directly.
          </p>
        </section>
      )}
    </li>
  )
}

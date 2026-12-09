import { Fragment } from 'react'

/** One or more [S#] markers in a row, e.g. "[S1][S2]" or "[S1] [S2]". */
const MARKER_RUN = /((?:\s*\[S\d+\])+)/g
const MARKER = /\[(S\d+)\]/g

function Markers({ run, messageId }: { run: string; messageId: string }) {
  const ids = [...run.matchAll(MARKER)].map((m) => m[1])
  return (
    <span className="ml-1 inline-flex gap-0.5 align-[1px] whitespace-nowrap">
      {ids.map((id, i) => (
        <a
          key={`${id}-${i}`}
          href={`#${messageId}-${id}`}
          aria-label={`Source ${id.slice(1)}`}
          className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-accent-soft px-1 text-[11px] leading-none font-semibold text-accent no-underline tabular-nums hover:bg-accent hover:text-white"
        >
          {id.slice(1)}
        </a>
      ))}
    </span>
  )
}

/** Renders answer text with each [S#] marker as a link to its citation card. */
export function AnswerText({ text, messageId }: { text: string; messageId: string }) {
  return (
    <div className="space-y-3 text-[14.5px] leading-[1.65] text-zinc-800">
      {text.split(/\n{2,}/).map((paragraph, p) => (
        <p key={p}>
          {paragraph
            .split(MARKER_RUN)
            .map((part, i) =>
              i % 2 === 1 ? (
                <Markers key={i} run={part} messageId={messageId} />
              ) : (
                <Fragment key={i}>{part}</Fragment>
              ),
            )}
        </p>
      ))}
    </div>
  )
}

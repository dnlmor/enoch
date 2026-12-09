import { Fragment } from 'react'

const MARKER = /\[(S\d+)\]/g

/** Renders answer text with each [S#] marker as a link to its citation card. */
export function AnswerText({ text, messageId }: { text: string; messageId: string }) {
  return (
    <div className="space-y-3 leading-relaxed text-stone-800">
      {text.split(/\n{2,}/).map((paragraph, p) => (
        <p key={p}>
          {paragraph.split(MARKER).map((part, i) =>
            i % 2 === 1 ? (
              <a
                key={i}
                href={`#${messageId}-${part}`}
                className="ml-0.5 rounded bg-stone-100 px-1 py-px align-baseline text-xs font-semibold text-stone-700 no-underline hover:bg-stone-200 focus:outline-2 focus:outline-stone-500"
                aria-label={`Source ${part.slice(1)}`}
              >
                {part}
              </a>
            ) : (
              <Fragment key={i}>{part}</Fragment>
            ),
          )}
        </p>
      ))}
    </div>
  )
}

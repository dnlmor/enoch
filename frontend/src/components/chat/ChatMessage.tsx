import { useMemo } from 'react'
import { ApiError } from '../../services/api'
import type { AnswerView, ChatStage } from '../../types/api'
import { evidenceOf } from '../../lib/sources'
import { useEvidence } from '../../hooks/useEvidence'
import { EnochMark } from '../ui/Icons'
import { ErrorBanner } from '../ui/ErrorBanner'
import { AnswerText } from './AnswerText'
import { AnswerTrace } from './AnswerTrace'
import { BeyondDocuments } from './BeyondDocuments'
import { CoverageHeader } from './CoverageHeader'
import { ProcessingState } from './ProcessingState'

export interface Turn {
  id: string
  question: string
  startedAt: number
  stage: ChatStage | null
  response?: AnswerView
  error?: Error
  /** The "Beyond your documents" section was asked for with this question. */
  generalKnowledge?: boolean
}

const ERROR_TITLES: Record<string, string> = {
  llm_unavailable: 'The language model is not available',
  network_error: 'Cannot reach Enoch',
  document_not_ready: 'A selected document is not ready',
  not_found: 'A selected document no longer exists',
  no_documents_selected: 'No documents selected',
  rate_limited: 'Too many questions in a short time',
}

export function ChatMessage({ turn, onRetry }: { turn: Turn; onRetry: () => void }) {
  const { evidence, hovered, pinned, hover, pin, show, setRailOpen } = useEvidence()
  const shown = evidence?.turnId === turn.id
  const activeIds = useMemo(
    () => new Set(shown ? [...(pinned?.ids ?? []), ...(hovered?.ids ?? [])] : []),
    [shown, pinned, hovered],
  )

  return (
    <article className="space-y-4" aria-label={`Question: ${turn.question}`}>
      <div className="flex flex-col items-end gap-1">
        <p className="max-w-[80%] rounded-2xl rounded-br-md bg-zinc-900 px-3.5 py-2 text-[14.5px] leading-relaxed whitespace-pre-wrap text-white">
          {turn.question}
        </p>
        {turn.response?.standalone_question &&
          turn.response.standalone_question !== turn.question && (
            <p className="max-w-[80%] text-right text-xs text-zinc-500">
              Searched as:{' '}
              <span className="text-zinc-700">{turn.response.standalone_question}</span>
            </p>
          )}
      </div>
      <div data-answer={turn.id} className="min-w-0">
        {turn.error ? (
          <ErrorBanner
            title={
              (turn.error instanceof ApiError && ERROR_TITLES[turn.error.code]) ||
              'Something went wrong'
            }
            message={turn.error.message}
            onRetry={onRetry}
            reference={turn.error instanceof ApiError ? turn.error.requestId : undefined}
          />
        ) : !turn.response ? (
          <div className="flex gap-2.5">
            <EnochMark className="mt-0.5 shrink-0" />
            <ProcessingState
              stage={turn.stage}
              startedAt={turn.startedAt}
              withGeneralKnowledge={turn.generalKnowledge}
            />
          </div>
        ) : turn.response.abstained ? (
          <div className="max-w-[68ch]">
            <div className="flex items-center gap-3 text-[13px]">
              <EnochMark className="shrink-0" />
              <span className="inline-flex items-center gap-1.5 text-zinc-600">
                <span className="size-1.5 rounded-full bg-zinc-400" aria-hidden="true" />
                Not found in your documents
              </span>
            </div>
            <p className="mt-3 text-[15px] leading-[1.7] text-zinc-700">
              Enoch only answers from the documents you selected, and it could not find support for
              this question there. Try rephrasing, or select other documents.
            </p>
            {turn.response.beyond_documents && (
              <div className="mt-4">
                <BeyondDocuments text={turn.response.beyond_documents} />
              </div>
            )}
            {turn.response.trace && (
              <AnswerTrace trace={turn.response.trace} timings={turn.response.timings_ms} />
            )}
          </div>
        ) : (
          <>
            <CoverageHeader
              response={turn.response}
              onShowSources={() => {
                show(evidenceOf(turn))
                setRailOpen(true)
              }}
            />
            <AnswerText
              text={turn.response.answer}
              messageId={turn.id}
              citations={turn.response.citations}
              activeIds={activeIds}
              onCite={(ids, claim) => pin(evidenceOf(turn), { ids, claim })}
              onFocusClaim={(ids, claim) => hover(evidenceOf(turn), ids ? { ids, claim } : null)}
            />
            {turn.response.beyond_documents && (
              <BeyondDocuments text={turn.response.beyond_documents} />
            )}
            {turn.response.trace && (
              <AnswerTrace trace={turn.response.trace} timings={turn.response.timings_ms} />
            )}
          </>
        )}
      </div>
    </article>
  )
}

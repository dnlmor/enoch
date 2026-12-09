import { ApiError } from '../../services/api'
import type { AnswerView, ChatStage } from '../../types/api'
import { EnochMark } from '../ui/Icons'
import { ErrorBanner } from '../ui/ErrorBanner'
import { AnswerText } from './AnswerText'
import { CitationList } from './CitationList'
import { ProcessingState } from './ProcessingState'

export interface Turn {
  id: string
  question: string
  startedAt: number
  stage: ChatStage | null
  response?: AnswerView
  error?: Error
}

const ERROR_TITLES: Record<string, string> = {
  llm_unavailable: 'The language model is not available',
  network_error: 'Cannot reach Enoch',
  document_not_ready: 'A selected document is not ready',
  not_found: 'A selected document no longer exists',
  no_documents_selected: 'No documents selected',
}

export function ChatMessage({ turn, onRetry }: { turn: Turn; onRetry: () => void }) {
  return (
    <article className="space-y-3" aria-label={`Question: ${turn.question}`}>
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
      <div className="flex gap-2.5">
        <EnochMark className="mt-1 shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="w-fit max-w-full rounded-2xl rounded-tl-md border border-zinc-200 bg-white px-4 py-3 shadow-[0_1px_2px_rgb(0_0_0/0.03)]">
            {turn.error ? (
              <ErrorBanner
                title={
                  (turn.error instanceof ApiError && ERROR_TITLES[turn.error.code]) ||
                  'Something went wrong'
                }
                message={turn.error.message}
                onRetry={onRetry}
              />
            ) : !turn.response ? (
              <ProcessingState stage={turn.stage} startedAt={turn.startedAt} />
            ) : turn.response.abstained ? (
              <div>
                <p className="font-medium text-zinc-900">Not found in your documents</p>
                <p className="mt-1 text-[13px] leading-relaxed text-zinc-600">
                  Enoch only answers from the documents you selected, and it could not find support
                  for this question there. Try rephrasing, or select other documents.
                </p>
              </div>
            ) : (
              <>
                <AnswerText text={turn.response.answer} messageId={turn.id} />
                {turn.response.partial && (
                  <p className="mt-3 rounded-md border border-amber-200 bg-amber-50/70 px-3 py-2 text-[13px] text-amber-900">
                    <span className="font-medium">Partly answered.</span>{' '}
                    {turn.response.not_covered
                      ? `Not covered by your documents: ${turn.response.not_covered}`
                      : 'Part of this question is not covered by your documents.'}
                  </p>
                )}
              </>
            )}
          </div>
          {turn.response && !turn.response.abstained && (
            <CitationList citations={turn.response.citations} messageId={turn.id} />
          )}
        </div>
      </div>
    </article>
  )
}

import { ApiError } from '../../services/api'
import type { ChatResponse, ChatStage } from '../../types/api'
import { ErrorBanner } from '../ui/ErrorBanner'
import { AnswerText } from './AnswerText'
import { CitationList } from './CitationList'
import { ProcessingState } from './ProcessingState'

export interface Turn {
  id: string
  question: string
  startedAt: number
  stage: ChatStage | null
  response?: ChatResponse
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
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-stone-800 px-4 py-2 text-white">
          {turn.question}
        </p>
      </div>
      <div className="rounded-2xl rounded-bl-sm border border-stone-200 bg-white p-4">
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
            <p className="font-medium text-stone-900">Not found in your documents</p>
            <p className="mt-1 text-sm text-stone-600">
              Enoch only answers from the documents you selected, and it could not find support for
              this question there. Try rephrasing, or select other documents.
            </p>
          </div>
        ) : (
          <>
            <AnswerText text={turn.response.answer} messageId={turn.id} />
            {turn.response.partial && (
              <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                <span className="font-medium">Partly answered.</span>{' '}
                {turn.response.not_covered
                  ? `Not covered by your documents: ${turn.response.not_covered}`
                  : 'Part of this question is not covered by your documents.'}
              </p>
            )}
            <CitationList citations={turn.response.citations} messageId={turn.id} />
          </>
        )}
      </div>
    </article>
  )
}

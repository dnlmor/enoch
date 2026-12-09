import { useEffect, useRef, useState } from 'react'
import { askQuestion } from '../../services/api'
import { EmptyState } from '../ui/EmptyState'
import { ChatInput } from './ChatInput'
import { ChatMessage, type Turn } from './ChatMessage'

const SAMPLE_QUESTIONS = [
  'What are the main findings?',
  'Summarise the key definitions.',
  'What evidence supports the conclusion?',
]

interface ChatWindowProps {
  selectedIds: string[]
  hasReadyDocuments: boolean
}

export function ChatWindow({ selectedIds, hasReadyDocuments }: ChatWindowProps) {
  const [turns, setTurns] = useState<Turn[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)
  const busy = turns.some((t) => !t.response && !t.error)

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [turns.length])

  function update(id: string, patch: Partial<Turn>) {
    setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...patch } : t)))
  }

  async function run(id: string, question: string, documentIds: string[]) {
    try {
      const response = await askQuestion(question, documentIds, (stage) => update(id, { stage }))
      update(id, { response })
    } catch (error) {
      update(id, { error: error instanceof Error ? error : new Error('Unknown error') })
    }
  }

  function ask(question: string) {
    const id = crypto.randomUUID()
    setTurns((all) => [...all, { id, question, startedAt: Date.now(), stage: null }])
    void run(id, question, selectedIds)
  }

  function retry(turn: Turn) {
    update(turn.id, { error: undefined, response: undefined, stage: null, startedAt: Date.now() })
    void run(turn.id, turn.question, selectedIds)
  }

  const disabledReason = !hasReadyDocuments
    ? 'Upload a PDF to start'
    : selectedIds.length === 0
      ? 'Select at least one document'
      : undefined

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-8">
          {turns.length === 0 &&
            (!hasReadyDocuments ? (
              <EmptyState title="Upload a PDF to get started">
                Enoch answers questions using only your documents, and shows the pages it used.
              </EmptyState>
            ) : selectedIds.length === 0 ? (
              <EmptyState title="Select the documents to search">
                Tick one or more documents in the sidebar.
              </EmptyState>
            ) : (
              <EmptyState title="Ask a question about your documents">
                <ul className="mt-3 space-y-1">
                  {SAMPLE_QUESTIONS.map((q) => (
                    <li key={q}>
                      <button
                        type="button"
                        onClick={() => ask(q)}
                        className="text-stone-700 underline decoration-stone-300 underline-offset-4 hover:decoration-stone-700"
                      >
                        {q}
                      </button>
                    </li>
                  ))}
                </ul>
              </EmptyState>
            ))}
          {turns.map((turn) => (
            <ChatMessage key={turn.id} turn={turn} onRetry={() => retry(turn)} />
          ))}
          <div ref={bottomRef} />
        </div>
      </div>
      <ChatInput
        disabled={busy || disabledReason !== undefined}
        disabledReason={disabledReason}
        onSubmit={ask}
      />
    </div>
  )
}

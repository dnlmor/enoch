import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { CONVERSATIONS_KEY, conversationKey } from '../../hooks/useConversations'
import { askQuestion, getConversation } from '../../services/api'
import type { StoredMessage } from '../../types/api'
import { useEvidence } from '../../hooks/useEvidence'
import { EmptyState } from '../ui/EmptyState'
import { ErrorBanner } from '../ui/ErrorBanner'
import { Spinner } from '../ui/Icons'
import { ChatInput } from './ChatInput'
import { evidenceOf } from '../../lib/sources'
import { ChatMessage, type Turn } from './ChatMessage'
import { SelectionToolbar } from './SelectionToolbar'

const SAMPLE_QUESTIONS = [
  'What are the main findings?',
  'Summarise the key definitions.',
  'What evidence supports the conclusion?',
]

interface ChatWindowProps {
  selectedIds: string[]
  hasReadyDocuments: boolean
  /** An existing conversation to continue; null starts a new one. */
  conversationId: string | null
  /** Called once the first answer of a new conversation has been saved. */
  onConversationStarted: (id: string) => void
}

function turnFromMessage(m: StoredMessage): Turn {
  return {
    id: m.id,
    question: m.question,
    startedAt: Date.parse(m.created_at),
    stage: null,
    response: m,
  }
}

export function ChatWindow({
  selectedIds,
  hasReadyDocuments,
  conversationId,
  onConversationStarted,
}: ChatWindowProps) {
  const queryClient = useQueryClient()
  const [turns, setTurns] = useState<Turn[]>([])
  const [activeId, setActiveId] = useState<string | null>(conversationId)
  // Off by default: answers come only from the documents unless the user asks.
  const [generalKnowledge, setGeneralKnowledge] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const [prefill, setPrefill] = useState<{ text: string; nonce: number }>()
  const { show, pin, clear } = useEvidence()
  const busy = turns.some((t) => !t.response && !t.error)

  // Opening a saved conversation: load its turns once. A conversation that starts in
  // this window (its ID arrives with the first answer) is not reloaded.
  const [openedId] = useState(conversationId)
  const saved = useQuery({
    queryKey: conversationKey(openedId ?? ''),
    queryFn: () => getConversation(openedId as string),
    enabled: openedId !== null,
    staleTime: 0,
    gcTime: 0,
  })
  const loadedFor = useRef<string | null>(null)
  useEffect(() => {
    if (saved.data && loadedFor.current !== saved.data.id) {
      loadedFor.current = saved.data.id
      setTurns(saved.data.messages.map(turnFromMessage))
    }
  }, [saved.data])

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [turns.length])

  // The rail follows the latest answer with sources; a new chat starts with an empty rail.
  const latest = [...turns]
    .reverse()
    .find((t) => t.response && !t.response.abstained && t.response.citations.length > 0)
  useEffect(() => {
    if (latest) show(evidenceOf(latest), { auto: true })
  }, [latest, show])
  useEffect(() => clear, [clear])

  function update(id: string, patch: Partial<Turn>) {
    setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...patch } : t)))
  }

  // The conversation a new turn belongs to; updated as soon as the first answer is saved.
  const conversationRef = useRef<string | null>(openedId)

  async function run(
    id: string,
    question: string,
    documentIds: string[],
    withGeneralKnowledge: boolean,
  ) {
    try {
      const response = await askQuestion(question, documentIds, (stage) => update(id, { stage }), {
        conversationId: conversationRef.current,
        generalKnowledge: withGeneralKnowledge,
      })
      update(id, { response })
      if (response.conversation_id && conversationRef.current === null) {
        conversationRef.current = response.conversation_id
        setActiveId(response.conversation_id)
        onConversationStarted(response.conversation_id)
      }
      void queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY })
    } catch (error) {
      update(id, { error: error instanceof Error ? error : new Error('Unknown error') })
    }
  }

  function ask(question: string) {
    const id = crypto.randomUUID()
    setTurns((all) => [
      ...all,
      { id, question, startedAt: Date.now(), stage: null, generalKnowledge },
    ])
    void run(id, question, selectedIds, generalKnowledge)
  }

  function retry(turn: Turn) {
    update(turn.id, { error: undefined, response: undefined, stage: null, startedAt: Date.now() })
    void run(turn.id, turn.question, selectedIds, turn.generalKnowledge ?? false)
  }

  const disabledReason = !hasReadyDocuments
    ? 'Upload a PDF to start'
    : selectedIds.length === 0
      ? 'Select at least one document'
      : undefined

  if (openedId !== null && saved.isPending) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-zinc-500">
        <Spinner /> Opening chat…
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col">
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 pt-6 pb-2 sm:px-8">
        <div className="mx-auto max-w-3xl space-y-10">
          {saved.isError && (
            <ErrorBanner
              title="Could not open this chat"
              message={saved.error.message}
              onRetry={() => void saved.refetch()}
            />
          )}
          {turns.length === 0 &&
            !saved.isError &&
            (!hasReadyDocuments ? (
              <EmptyState title="Upload a PDF to get started">
                Enoch answers questions using only your documents, and shows the pages it used.
              </EmptyState>
            ) : selectedIds.length === 0 ? (
              <EmptyState title="Select the documents to search">
                Tick one or more documents in the library on the left.
              </EmptyState>
            ) : (
              <EmptyState title="Ask a question about your documents">
                <p>Answers cite the exact pages they come from. Follow-up questions work too.</p>
                <ul className="mt-5 flex flex-wrap justify-center gap-2">
                  {SAMPLE_QUESTIONS.map((q) => (
                    <li key={q}>
                      <button
                        type="button"
                        onClick={() => ask(q)}
                        className="h-8 rounded-full border border-zinc-200 bg-white px-3 text-[13px] text-zinc-700 hover:border-accent-line hover:bg-accent-soft hover:text-accent"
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
      <SelectionToolbar
        root={scrollRef}
        onShowSources={(turnId, ids, text) => {
          const turn = turns.find((t) => t.id === turnId)
          if (turn) pin(evidenceOf(turn), { ids, claim: text })
        }}
        onAsk={(text) =>
          setPrefill({
            text: `Explain this in more detail: "${text.slice(0, 400)}"`,
            nonce: Date.now(),
          })
        }
      />
      <ChatInput
        prefill={prefill}
        disabled={busy || disabledReason !== undefined}
        disabledReason={disabledReason}
        documentCount={selectedIds.length}
        placeholderOverride={activeId !== null && turns.length > 0 ? 'Ask a follow-up…' : undefined}
        generalKnowledge={generalKnowledge}
        onGeneralKnowledgeChange={setGeneralKnowledge}
        onSubmit={ask}
      />
    </div>
  )
}

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { CONVERSATIONS_KEY, useConversations } from '../../hooks/useConversations'
import { formatRelative } from '../../lib/format'
import { ApiError, deleteConversation } from '../../services/api'
import type { ConversationSummary } from '../../types/api'
import { ChatIcon, PlusIcon, TrashIcon } from '../ui/Icons'

interface ConversationListProps {
  activeId: string | null
  onOpen: (id: string) => void
  onNew: () => void
  onDeleted: (id: string) => void
}

export function ConversationList({ activeId, onOpen, onNew, onDeleted }: ConversationListProps) {
  const conversations = useConversations()
  return (
    <section aria-labelledby="chats-heading" className="px-2 pt-3 pb-2">
      <div className="mb-1 flex items-center justify-between px-1">
        <h2 id="chats-heading" className="text-xs font-medium text-zinc-500">
          Chats
        </h2>
        <button
          type="button"
          onClick={onNew}
          className="inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-xs font-medium text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900"
        >
          <PlusIcon width="12" height="12" />
          New chat
        </button>
      </div>
      {conversations.isError ? (
        <p className="px-1 text-xs text-red-700">Could not load chats.</p>
      ) : conversations.data === undefined ? (
        <p className="px-1 text-xs text-zinc-500">Loading…</p>
      ) : conversations.data.length === 0 ? (
        <p className="px-1 text-xs text-zinc-500">Your conversations appear here.</p>
      ) : (
        <ul className="space-y-px" aria-label="Your chats">
          {conversations.data.map((c) => (
            <ConversationRow
              key={c.id}
              conversation={c}
              active={c.id === activeId}
              onOpen={() => onOpen(c.id)}
              onDeleted={() => onDeleted(c.id)}
            />
          ))}
        </ul>
      )}
    </section>
  )
}

function ConversationRow({
  conversation,
  active,
  onOpen,
  onDeleted,
}: {
  conversation: ConversationSummary
  active: boolean
  onOpen: () => void
  onDeleted: () => void
}) {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const remove = useMutation({
    mutationFn: () => deleteConversation(conversation.id),
    onSuccess: () => {
      onDeleted()
      return queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY })
    },
  })

  return (
    <li
      className={`group rounded-md transition-colors ${
        active ? 'bg-white shadow-[0_0_0_1px_var(--color-zinc-200)]' : 'hover:bg-zinc-100'
      }`}
    >
      <div className="flex items-center gap-1 pr-1">
        <button
          type="button"
          onClick={onOpen}
          aria-current={active ? 'true' : undefined}
          className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left"
        >
          <ChatIcon width="14" height="14" className="shrink-0 text-zinc-400" />
          <span className="min-w-0 flex-1">
            <span
              className={`block truncate text-[13px] ${active ? 'font-medium text-zinc-900' : 'text-zinc-700'}`}
              title={conversation.title}
            >
              {conversation.title}
            </span>
            <span className="block text-[11px] text-zinc-400 tabular-nums">
              {formatRelative(conversation.updated_at)}
            </span>
          </span>
        </button>
        {!confirming && (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            aria-label={`Delete chat "${conversation.title}"`}
            className="inline-flex size-6 shrink-0 items-center justify-center rounded text-zinc-400 opacity-0 group-hover:opacity-100 hover:bg-zinc-200 hover:text-zinc-700 focus-visible:opacity-100"
          >
            <TrashIcon width="14" height="14" />
          </button>
        )}
      </div>
      {confirming && (
        <div className="flex items-center gap-1.5 px-2 pb-1.5 text-xs">
          <span className="text-zinc-600">Delete this chat?</span>
          <button
            type="button"
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
            className="rounded bg-red-600 px-2 py-0.5 font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {remove.isPending ? 'Deleting…' : 'Delete'}
          </button>
          <button
            type="button"
            onClick={() => setConfirming(false)}
            className="rounded px-2 py-0.5 text-zinc-600 hover:bg-zinc-200"
          >
            Cancel
          </button>
        </div>
      )}
      {remove.isError && (
        <p role="alert" className="px-2 pb-1.5 text-xs text-red-700">
          {remove.error instanceof ApiError ? remove.error.message : 'Could not delete.'}
        </p>
      )}
    </li>
  )
}

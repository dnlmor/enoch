import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { isApplePlatform } from '../../lib/files'
import { ArrowUpIcon, Kbd } from '../ui/Icons'

interface ChatInputProps {
  disabled: boolean
  disabledReason?: string
  /** Number of documents that will be searched, shown in the placeholder. */
  documentCount?: number
  /** Replaces the default placeholder, e.g. "Ask a follow-up…" inside a conversation. */
  placeholderOverride?: string
  /** Text to place in the box (e.g. from "Ask about this"); a new nonce re-applies it. */
  prefill?: { text: string; nonce: number }
  /** Ask for a "Beyond your documents" section from the model's general knowledge. */
  generalKnowledge?: boolean
  onGeneralKnowledgeChange?: (on: boolean) => void
  onSubmit: (question: string) => void
}

export function ChatInput({
  disabled,
  disabledReason,
  documentCount,
  placeholderOverride,
  prefill,
  generalKnowledge = false,
  onGeneralKnowledgeChange,
  onSubmit,
}: ChatInputProps) {
  const [value, setValue] = useState('')
  const boxRef = useRef<HTMLTextAreaElement>(null)
  const canSend = !disabled && value.trim().length > 0
  const mod = isApplePlatform() ? '⌘' : 'Ctrl'

  // ⌘K / Ctrl+K focuses the question box from anywhere.
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        boxRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Apply a new prefill while rendering (not in an effect), then focus the box.
  const [appliedNonce, setAppliedNonce] = useState<number>()
  if (prefill && prefill.nonce !== appliedNonce) {
    setAppliedNonce(prefill.nonce)
    setValue(prefill.text)
  }
  useEffect(() => {
    const box = boxRef.current
    if (!box || appliedNonce === undefined) return
    box.focus()
    box.setSelectionRange(box.value.length, box.value.length)
  }, [appliedNonce])

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!canSend) return
    onSubmit(value.trim())
    setValue('')
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) submit(event)
  }

  const placeholder =
    disabled && disabledReason
      ? disabledReason
      : placeholderOverride
        ? placeholderOverride
        : documentCount
          ? `Ask about ${documentCount === 1 ? '1 document' : `${documentCount} documents`}…`
          : 'Ask about your documents…'

  return (
    <form onSubmit={submit} className="px-4 pt-2 pb-4">
      <div className="mx-auto max-w-3xl rounded-xl border border-zinc-200 bg-white shadow-[0_1px_3px_rgb(0_0_0/0.05)] focus-within:border-accent-line focus-within:shadow-[0_0_0_3px_var(--color-accent-soft)]">
        <label htmlFor="question" className="sr-only">
          Ask a question about your documents
        </label>
        <textarea
          ref={boxRef}
          id="question"
          rows={2}
          maxLength={2000}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          className="block w-full resize-none rounded-t-xl bg-transparent px-3.5 pt-3 pb-1 text-[14.5px] text-zinc-900 placeholder:text-zinc-400 focus:outline-none"
        />
        <div className="flex items-center justify-between gap-2 px-2.5 pb-2.5">
          <p className="hidden items-center gap-3 text-xs text-zinc-400 sm:flex">
            <span className="inline-flex items-center gap-1">
              <Kbd>↵</Kbd> send
            </span>
            <span className="inline-flex items-center gap-1">
              <Kbd>⇧</Kbd>
              <Kbd>↵</Kbd> new line
            </span>
            <span className="inline-flex items-center gap-1">
              <Kbd>{mod}</Kbd>
              <Kbd>K</Kbd> focus
            </span>
          </p>
          {onGeneralKnowledgeChange && (
            <label
              className="ml-auto inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-500 select-none"
              title="Adds a separate section from the model's own knowledge, not checked against your documents"
            >
              <input
                type="checkbox"
                role="switch"
                checked={generalKnowledge}
                onChange={(e) => onGeneralKnowledgeChange(e.target.checked)}
                className="peer sr-only"
              />
              <span
                aria-hidden="true"
                className="relative h-4 w-7 rounded-full bg-zinc-200 transition-colors peer-checked:bg-amber-500 peer-focus-visible:ring-2 peer-focus-visible:ring-accent-line after:absolute after:top-0.5 after:left-0.5 after:size-3 after:rounded-full after:bg-white after:transition-transform peer-checked:after:translate-x-3"
              />
              General knowledge
            </label>
          )}
          <button
            type="submit"
            disabled={!canSend}
            aria-label="Ask"
            className={`${onGeneralKnowledgeChange ? '' : 'ml-auto '}inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 text-[13px] font-medium text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-zinc-200 disabled:text-zinc-400`}
          >
            Ask
            <ArrowUpIcon width="14" height="14" />
          </button>
        </div>
      </div>
    </form>
  )
}

import { useState, type FormEvent, type KeyboardEvent } from 'react'

interface ChatInputProps {
  disabled: boolean
  disabledReason?: string
  onSubmit: (question: string) => void
}

export function ChatInput({ disabled, disabledReason, onSubmit }: ChatInputProps) {
  const [value, setValue] = useState('')
  const canSend = !disabled && value.trim().length > 0

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!canSend) return
    onSubmit(value.trim())
    setValue('')
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) submit(event)
  }

  return (
    <form onSubmit={submit} className="border-t border-stone-200 bg-white p-3">
      <div className="flex items-end gap-2">
        <label htmlFor="question" className="sr-only">
          Ask a question about your documents
        </label>
        <textarea
          id="question"
          rows={2}
          maxLength={2000}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={disabled && disabledReason ? disabledReason : 'Ask about your documents…'}
          className="min-h-[2.75rem] flex-1 resize-none rounded-lg border border-stone-300 px-3 py-2 text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!canSend}
          className="rounded-lg bg-stone-900 px-4 py-2 font-medium text-white hover:bg-stone-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Ask
        </button>
      </div>
      <p className="mt-1 text-xs text-stone-500">Enter to send · Shift+Enter for a new line</p>
    </form>
  )
}

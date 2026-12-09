import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ChatMessage, type Turn } from '../src/components/chat/ChatMessage'
import { ApiError } from '../src/services/api'
import { ANSWER } from './utils'

const base: Turn = {
  id: 't1',
  question: 'Which region grew fastest?',
  startedAt: Date.now(),
  stage: null,
}

describe('ChatMessage', () => {
  it('renders the answer with linked markers and citation cards', () => {
    render(<ChatMessage turn={{ ...base, response: ANSWER }} onRetry={vi.fn()} />)

    const marker = screen.getByRole('link', { name: 'Source 1' })
    expect(marker).toHaveAttribute('href', '#t1-S1')
    expect(document.getElementById('t1-S1')).toHaveTextContent('report.pdf')
    expect(document.getElementById('t1-S1')).toHaveTextContent('pp. 2–3')
    expect(screen.getByText(/fastest-growing region at 17.1%/)).toBeInTheDocument()
  })

  it('keeps adjacent markers as separate, spaced links', () => {
    const response = { ...ANSWER, answer: 'Both regions grew [S1][S2] in 2025.' }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    const one = screen.getByRole('link', { name: 'Source 1' })
    const two = screen.getByRole('link', { name: 'Source 2' })
    expect(one.parentElement).toBe(two.parentElement)
    expect(one.parentElement).toHaveClass('gap-0.5')
    expect(one).toHaveTextContent('1')
    expect(two).toHaveTextContent('2')
  })

  it('shows abstentions as a calm, normal answer', () => {
    const response = { ...ANSWER, abstained: true, answer: 'x', citations: [] }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    expect(screen.getByText('Not found in your documents')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('explains which part of a partial answer is not covered', () => {
    const response = { ...ANSWER, partial: true, not_covered: 'US CD sales in 2026.' }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    expect(screen.getByText(/Partly answered/)).toBeInTheDocument()
    expect(screen.getByText(/US CD sales in 2026/)).toBeInTheDocument()
  })

  it('shows the real stage while waiting', () => {
    render(<ChatMessage turn={{ ...base, stage: 'generating' }} onRetry={vi.fn()} />)
    expect(screen.getByText(/Writing the answer/)).toHaveTextContent('(in progress)')
    expect(screen.getByText(/Searching your documents/)).toHaveTextContent('(done)')
  })

  it('offers a retry when the language model is down', () => {
    const onRetry = vi.fn()
    const error = new ApiError(503, { code: 'llm_unavailable', message: 'Is Ollama running?' })
    render(<ChatMessage turn={{ ...base, error }} onRetry={onRetry} />)

    expect(screen.getByRole('alert')).toHaveTextContent('The language model is not available')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalled()
  })
})

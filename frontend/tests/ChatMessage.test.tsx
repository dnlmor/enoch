import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ChatMessage, type Turn } from '../src/components/chat/ChatMessage'
import { EvidenceProvider } from '../src/components/evidence/EvidenceContext'
import { EvidenceRail } from '../src/components/evidence/EvidenceRail'
import { ApiError } from '../src/services/api'
import type { AnswerTrace } from '../src/types/api'
import { ANSWER, json, mockApi, renderWithClient } from './utils'

const base: Turn = {
  id: 't1',
  question: 'Which region grew fastest?',
  startedAt: Date.now(),
  stage: null,
}

describe('ChatMessage', () => {
  it('shows each cited claim with a document-and-page chip', () => {
    render(<ChatMessage turn={{ ...base, response: ANSWER }} onRetry={vi.fn()} />)

    const chip = screen.getByRole('button', { name: 'Source 1: report.pdf, pp. 2–3' })
    expect(chip).toHaveTextContent('report pp. 2–3')
    expect(screen.getByText(/Latin America grew fastest/)).toBeInTheDocument()
    expect(screen.getByText('Answered from your documents')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '1 passage from 1 document' })).toBeInTheDocument()
  })

  it('shows a brainstorm answer as idea cards, reasoning set apart from the facts', () => {
    const answer = [
      'Two ways to fill the new cafes.',
      '',
      'Idea: Early access for members [S1].',
      'From the documents: Latin America grew fastest [S1].',
      'Why: Members already visit often.',
      'Assumes: Members live nearby.',
      'To check: Where members live.',
      '',
      '**Against:** No decision yet',
      '**From the documents:** The plan is still under study [S1].',
    ].join('\n')
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, answer } }} onRetry={vi.fn()} />)

    const cards = within(screen.getByRole('list', { name: 'Ideas' })).getAllByRole('listitem')
    expect(cards).toHaveLength(2)
    expect(cards[0]).toHaveTextContent('IdeaEarly access for members')
    expect(within(cards[0]).getByRole('button', { name: /Source 1/ })).toBeInTheDocument()
    const own = within(cards[0]).getByRole('region', { name: "Enoch's reasoning" })
    expect(own).toHaveTextContent('Assumes: Members live nearby.')
    expect(own).not.toHaveTextContent('Latin America')
    expect(cards[1]).toHaveTextContent('AgainstNo decision yet')
    expect(within(cards[1]).queryByRole('region')).not.toBeInTheDocument()
    expect(screen.getByText('Two ways to fill the new cafes.')).toBeInTheDocument()
  })

  it('keeps an argument the documents give nothing for as a card', () => {
    const answer = [
      'For: Spring dates',
      'From the documents: Latin America grew fastest [S1].',
      '',
      'Against: Nothing in the documents',
      'From the documents: None',
      '',
      'For: Small squad',
      'From the documents: The plan is still under study [S1].',
    ].join('\n')
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, answer } }} onRetry={vi.fn()} />)
    const cards = within(screen.getByRole('list', { name: 'Ideas' })).getAllByRole('listitem')
    expect(cards).toHaveLength(3)
    expect(cards[1]).toHaveTextContent('From the documents: nothing on this.')
  })

  it('keeps an answer that is not written as cards as ordinary text', () => {
    const answer = 'Idea: Early access\nFrom the documents: Latin America grew fastest [S1].'
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, answer } }} onRetry={vi.fn()} />)
    expect(screen.queryByRole('list', { name: 'Ideas' })).not.toBeInTheDocument()
  })

  it('flags an answer that rests on a picture the model described', () => {
    const response = {
      ...ANSWER,
      answer: 'There were 25 lane bookings on Tuesday [S1].',
      citations: [
        {
          ...ANSWER.citations[0],
          filename: 'results-review.pptx',
          page_numbers: [6],
          from_picture: true,
        },
      ],
    }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    expect(screen.getByText(/rests on a picture that Enoch described/)).toHaveTextContent(
      'check slide 6 of results review',
    )
  })

  it('shows no picture note for ordinary passages', () => {
    render(<ChatMessage turn={{ ...base, response: ANSWER }} onRetry={vi.fn()} />)
    expect(screen.queryByText(/rests on a picture/)).not.toBeInTheDocument()
  })

  it('opens the retrieval trace on request, with each step and passage', () => {
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 2,
      hybrid: true,
      top_k: 5,
      every_document: false,
      vector_candidates: 20,
      keyword_candidates: 14,
      removed_as_redundant: 1,
      passages: [
        {
          chunk_id: 'c1',
          filename: 'report.pdf',
          page_numbers: [2, 3],
          similarity: 0.81,
          vector_rank: 1,
          keyword_rank: 3,
          fused_score: 0.032,
          selected: true,
          reason: 'ranked',
          in_prompt: true,
          cited: true,
        },
        {
          chunk_id: 'c9',
          filename: 'europe.pdf',
          page_numbers: [7],
          similarity: 0.42,
          vector_rank: 9,
          keyword_rank: null,
          fused_score: 0.015,
          selected: false,
          reason: null,
          in_prompt: false,
          cited: false,
        },
      ],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: 'self_correction',
        sentences_removed: 0,
        truncated: false,
      },
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)

    const toggle = screen.getByRole('button', { name: 'How Enoch found this answer' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)

    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('2 documents searched by meaning (20 candidates)')
    expect(panel).toHaveTextContent('by keywords (14 candidates)')
    expect(panel).toHaveTextContent('changed its result midway')
    const rows = within(panel).getAllByRole('row')
    expect(rows[1]).toHaveTextContent('Top match, given to the model, cited')
    expect(rows[2]).toHaveTextContent('Not selected')
  })

  it('shows the reranking step and column when a reranker was used', () => {
    const passage = {
      chunk_id: 'c1',
      filename: 'report.pdf',
      page_numbers: [2],
      similarity: 0.6,
      vector_rank: 4,
      keyword_rank: null,
      fused_score: 0.02,
      rerank_rank: 1,
      rerank_score: 8.6,
      selected: true,
      reason: 'ranked' as const,
      in_prompt: true,
      cited: true,
    }
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 1,
      hybrid: true,
      top_k: 5,
      every_document: false,
      vector_candidates: 20,
      keyword_candidates: 8,
      removed_as_redundant: 0,
      reranker: 'cross-encoder/ms-marco-MiniLM-L6-v2',
      reranked: 20,
      rerank_truncated: 2,
      rerank_ms: 140,
      passages: [passage],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: null,
        sentences_removed: 0,
        truncated: false,
      },
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))

    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('The best 20 candidates re-scored by ms-marco-MiniLM-L6-v2')
    expect(panel).toHaveTextContent('2 long passages were cut')
    expect(within(panel).getByRole('columnheader', { name: 'Re-ranked' })).toBeInTheDocument()
    const cells = within(within(panel).getAllByRole('row')[1]).getAllByRole('cell')
    expect(cells[1]).toHaveTextContent('4') // meaning rank
    expect(cells[3]).toHaveTextContent('1') // reranker rank
  })

  it('lists sentences whose cited passages share few of their words', () => {
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 1,
      hybrid: false,
      top_k: 5,
      every_document: false,
      vector_candidates: 4,
      keyword_candidates: 0,
      removed_as_redundant: 0,
      passages: [],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: null,
        sentences_removed: 0,
        truncated: false,
      },
      claims: [
        { text: 'Revenue grew.', sources: ['S1'], score: 1, low: false, skipped: null },
        { text: 'Margins doubled.', sources: ['S2'], score: 0.25, low: true, skipped: null },
        { text: 'It is 59%.', sources: ['S1'], score: null, low: false, skipped: 'calculation' },
      ],
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))

    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('2 cited sentences compared word by word')
    expect(panel).toHaveTextContent('(1 not compared')
    expect(panel).toHaveTextContent('1 shares few words with what it cites')
    expect(panel).toHaveTextContent('“Margins doubled.” S2 · 25% of its words')
  })

  it('says plainly when no sentence could be compared', () => {
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 1,
      hybrid: false,
      top_k: 5,
      every_document: false,
      vector_candidates: 4,
      keyword_candidates: 0,
      removed_as_redundant: 0,
      passages: [],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: null,
        sentences_removed: 0,
        truncated: false,
      },
      claims: [
        {
          text: '12.7 + 9.8 = 22.5.',
          sources: ['S1'],
          score: null,
          low: false,
          skipped: 'calculation',
        },
      ],
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))
    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent(
      'No cited sentence was compared word by word: it is a calculation',
    )
    expect(panel).not.toHaveTextContent('0 cited sentences')
  })

  it('shows neighbouring passages added for context', () => {
    const base_passage = {
      filename: 'results.pdf',
      vector_rank: null,
      keyword_rank: null,
      fused_score: null,
      in_prompt: true,
      cited: false,
    }
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 1,
      hybrid: false,
      top_k: 5,
      every_document: false,
      vector_candidates: 4,
      keyword_candidates: 0,
      removed_as_redundant: 0,
      neighbours_added: 1,
      passages: [
        {
          ...base_passage,
          chunk_id: 'c1',
          page_numbers: [2],
          similarity: 0.7,
          vector_rank: 1,
          selected: true,
          reason: 'ranked',
          cited: true,
        },
        {
          ...base_passage,
          chunk_id: 'c2',
          page_numbers: [3],
          similarity: null,
          selected: true,
          reason: 'neighbour',
        },
      ],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: null,
        sentences_removed: 0,
        truncated: false,
      },
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))

    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('2 passages given to the model (1 of them next to a selected')
    const rows = within(panel).getAllByRole('row')
    expect(rows[2]).toHaveTextContent('Next to a selected passage, given to the model')
    expect(within(rows[2]).getAllByRole('cell')[2]).toHaveTextContent('–')
  })

  it('explains a corrective search in the trace', () => {
    const trace: AnswerTrace = {
      mode: 'lookup',
      documents_searched: 1,
      hybrid: false,
      top_k: 5,
      every_document: false,
      vector_candidates: 4,
      keyword_candidates: 0,
      removed_as_redundant: 0,
      corrective: 'partial',
      corrective_query: 'opening hours',
      corrective_kept: true,
      passages: [],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: null,
        sentences_removed: 0,
        truncated: false,
      },
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))
    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('searched again for the missing part (“opening hours”)')
    expect(panel).toHaveTextContent('The second answer covers more, so it is the one shown.')
  })

  it('flags a verdict that still looks wrong after its retry', () => {
    const trace: AnswerTrace = {
      mode: 'judgement',
      documents_searched: 1,
      hybrid: false,
      top_k: 5,
      every_document: false,
      vector_candidates: 4,
      keyword_candidates: 0,
      removed_as_redundant: 0,
      passages: [],
      checks: {
        outcome: 'answered',
        reason: null,
        retry: 'verdict',
        sentences_removed: 0,
        truncated: false,
        verdict_problems: ['“May had the most swims” names 1720, but S1 has 1905'],
      },
    }
    render(<ChatMessage turn={{ ...base, response: { ...ANSWER, trace } }} onRetry={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'How Enoch found this answer' }))
    const panel = screen.getByRole('region', { name: 'How Enoch found this answer' })
    expect(panel).toHaveTextContent('named a maximum or minimum that its source contradicts')
    expect(panel).toHaveTextContent('Verdict may be wrong: “May had the most swims” names 1720')
  })

  it('shows no trace button for saved answers without a trace', () => {
    render(<ChatMessage turn={{ ...base, response: ANSWER }} onRetry={vi.fn()} />)
    expect(screen.queryByRole('button', { name: /How Enoch found/ })).not.toBeInTheDocument()
  })

  it('merges adjacent markers from the same document into one chip', () => {
    const response = {
      ...ANSWER,
      answer: 'Both regions grew [S1][S2] in 2025.',
      citations: [
        ANSWER.citations[0],
        { ...ANSWER.citations[0], source_id: 'S2', chunk_id: 'c2', page_numbers: [5] },
      ],
    }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    const chip = screen.getByRole('button', { name: /^Sources 1 and 2:/ })
    expect(chip).toHaveTextContent('report pp. 2, 3, 5')
  })

  it('renders lines starting with dashes as a list with bold lead-ins', () => {
    const response = {
      ...ANSWER,
      answer: 'Two regions stand out:\n- Latin America: grew 17.1% [S1].\n- Europe: grew 9% [S1].',
    }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    const items = screen.getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(within(items[0]).getByText('Latin America:').tagName).toBe('STRONG')
  })

  it('brings a claim’s passage into focus in the sources rail', () => {
    const response = {
      ...ANSWER,
      answer: 'Latin America grew fastest [S1]. Europe grew too [S2].',
      citations: [
        ANSWER.citations[0],
        {
          ...ANSWER.citations[0],
          source_id: 'S2',
          chunk_id: 'c2',
          document_id: 'doc-2',
          filename: 'europe.pdf',
          page_numbers: [7],
          excerpt: 'Europe grew by 9% in the same year.',
        },
      ],
    }
    render(
      <EvidenceProvider>
        <ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />
        <EvidenceRail />
      </EvidenceProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /^Source 1:/ }))
    const rail = screen.getByRole('list')
    const [first, second] = within(rail).getAllByRole('listitem')
    expect(first).not.toHaveClass('opacity-40')
    expect(second).toHaveClass('opacity-40')
    // Words shared by the claim and the passage are marked.
    expect(within(first).getByText('fastest-growing').tagName).toBe('SPAN')
    expect(within(first).getByText('Latin').tagName).toBe('MARK')
  })

  it('links each passage in the rail to its page in the original file', () => {
    const response = {
      ...ANSWER,
      answer: 'Latin America grew fastest [S1]. The plan grows too [S2].',
      citations: [
        ANSWER.citations[0],
        {
          ...ANSWER.citations[0],
          source_id: 'S2',
          chunk_id: 'c2',
          document_id: 'doc-2',
          filename: 'plan.pptx',
          page_numbers: [5],
          excerpt: 'Target: 480 members.',
        },
      ],
    }
    render(
      <EvidenceProvider>
        <ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />
        <EvidenceRail />
      </EvidenceProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: /^Source 1:/ }))
    const rail = screen.getByRole('list')
    const open = within(rail).getByRole('link', { name: 'Open page 2 in the PDF' })
    expect(open).toHaveAttribute('href', expect.stringMatching(/\/documents\/doc-1\/file#page=2$/))
    expect(open).toHaveAttribute('target', '_blank')
    const slides = within(rail).getByRole('link', { name: 'Download the slides' })
    expect(slides).toHaveAttribute('href', expect.stringMatching(/\/documents\/doc-2\/file$/))
    expect(slides).toHaveAttribute('download', 'plan.pptx')
  })

  it('shows abstentions as a calm, normal answer', () => {
    const response = { ...ANSWER, abstained: true, answer: 'x', citations: [] }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    expect(screen.getByText('Not found in your documents')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('sets Enoch’s reasoning apart from what the documents state', () => {
    const response = {
      ...ANSWER,
      answer:
        'Earth has 148.9 million km² of land [S1].\n\nReasoning:\nIf all land formed one island, it would cover about 148.9 million km², assuming none is lost [S1].',
    }
    render(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    const section = screen.getByRole('region', { name: 'Enoch’s reasoning'.replace('’', "'") })
    expect(within(section).getByText(/If all land formed one island/)).toBeInTheDocument()
    expect(within(section).getByText(/don't state this directly/)).toBeInTheDocument()
    expect(screen.getByText('Answered from your documents, with reasoning')).toBeInTheDocument()
    expect(screen.queryByText('Reasoning:')).not.toBeInTheDocument()
  })

  it('flags a partial answer up front and offers an upload for the missing part', () => {
    mockApi({ 'GET /documents': () => json({ documents: [] }) })
    const response = { ...ANSWER, partial: true, not_covered: 'US CD sales in 2026.' }
    renderWithClient(<ChatMessage turn={{ ...base, response }} onRetry={vi.fn()} />)

    const status = screen.getByRole('button', { name: /Partly answered/ })
    expect(status).toHaveTextContent('Missing: US CD sales in 2026.')
    fireEvent.click(status)
    expect(status).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(/don't cover: US CD sales in 2026/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload a document' })).toBeInTheDocument()
  })

  it('shows the real stage while waiting', () => {
    render(<ChatMessage turn={{ ...base, stage: 'generating' }} onRetry={vi.fn()} />)
    expect(screen.getByText(/Writing the answer/)).toHaveTextContent('(in progress)')
    expect(screen.getByText(/Searching your documents/)).toHaveTextContent('(done)')
  })

  it('shows the request reference with an error, and a clear title when rate limited', () => {
    const error = new ApiError(429, {
      code: 'rate_limited',
      message: 'Too many requests in a short time. Wait a moment and try again.',
      request_id: 'a1b2c3d4e5f60718',
    })
    render(<ChatMessage turn={{ ...base, error }} onRetry={vi.fn()} />)

    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Too many questions in a short time')
    expect(alert).toHaveTextContent('Reference: a1b2c3d4e5f60718')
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

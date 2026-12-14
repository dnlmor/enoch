import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../src/App'
import { ANSWER, json, mockApi, ndjson, READY_DOC, renderWithClient } from './utils'

const HEALTH = { status: 'ok', version: '0.1.0', dependencies: { database: 'ok', llm: 'ok' } }
const CONVERSATION = {
  id: 'conv-1',
  title: 'Which region grew fastest?',
  created_at: '2026-12-09T10:00:00Z',
  updated_at: '2026-12-09T10:00:00Z',
  message_count: 1,
}

function ask(question: string) {
  fireEvent.change(screen.getByLabelText('Ask a question about your documents'), {
    target: { value: question },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

describe('Conversations', () => {
  it('continues a new conversation and shows how a follow-up was understood', async () => {
    const bodies: Record<string, unknown>[] = []
    let saved = false
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'GET /conversations': () => json({ conversations: saved ? [CONVERSATION] : [] }),
      'POST /chat/stages': (_url, init) => {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>
        bodies.push(body)
        saved = true
        const followUp = bodies.length > 1
        return ndjson([
          {
            type: 'result',
            data: {
              ...ANSWER,
              conversation_id: 'conv-1',
              message_id: `m${bodies.length}`,
              standalone_question: followUp ? 'How fast did Latin America grow?' : null,
            },
          },
        ])
      },
    })
    renderWithClient(<App />)
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'report.pdf' })).toBeChecked())

    ask('Which region grew fastest?')
    await screen.findByRole('article', { name: /Which region grew fastest/ })
    // The new chat appears in the sidebar, marked as the current one.
    const chats = await screen.findByRole('list', { name: 'Your chats' })
    expect(
      await within(chats).findByRole('button', { name: /^Which region grew fastest/ }),
    ).toHaveAttribute('aria-current', 'true')

    ask('How fast?')
    const followUp = await screen.findByRole('article', { name: /How fast\?/ })
    expect(
      await within(followUp).findByText('How fast did Latin America grow?'),
    ).toBeInTheDocument()
    expect(bodies[0]).not.toHaveProperty('conversation_id')
    expect(bodies[1]).toMatchObject({ conversation_id: 'conv-1', question: 'How fast?' })
  })

  it('reopens a saved conversation with its answers and sources', async () => {
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'GET /conversations': () => json({ conversations: [CONVERSATION] }),
      'GET /conversations/conv-1': () =>
        json({
          ...CONVERSATION,
          messages: [
            {
              id: 'm1',
              position: 0,
              question: 'Which region grew fastest?',
              standalone_question: null,
              answer: ANSWER.answer,
              abstained: false,
              abstention_reason: null,
              partial: false,
              not_covered: null,
              citations: ANSWER.citations,
              document_ids: ['doc-1'],
              created_at: '2026-12-09T10:00:00Z',
            },
          ],
        }),
    })
    renderWithClient(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Which region grew fastest/ }))

    const turn = await screen.findByRole('article', { name: /Which region grew fastest/ })
    expect(within(turn).getByText(/Latin America grew fastest/)).toBeInTheDocument()
    expect(within(turn).getByRole('button', { name: /^Source 1:/ })).toBeInTheDocument()
    expect(screen.getByLabelText('Ask a question about your documents')).toHaveAttribute(
      'placeholder',
      'Ask a follow-up…',
    )
  })

  it('deletes a chat after confirmation', async () => {
    let deleted = false
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'GET /conversations': () => json({ conversations: deleted ? [] : [CONVERSATION] }),
      'DELETE /conversations/conv-1': () => {
        deleted = true
        return new Response(null, { status: 204 })
      },
    })
    renderWithClient(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /Delete chat/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))

    expect(await screen.findByText('Your conversations appear here.')).toBeInTheDocument()
  })
})

describe('Summaries', () => {
  it('writes a summary on demand and says how much of the document it covers', async () => {
    let written = false
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'GET /conversations': () => json({ conversations: [] }),
      'GET /documents/doc-1/summary': () =>
        written
          ? json({})
          : json({ error: { code: 'not_found', message: 'No summary yet.' } }, 404),
      'POST /documents/doc-1/summary': () => {
        written = true
        return json({
          document_id: 'doc-1',
          summary: '- Latin America grew fastest [S1].',
          citations: ANSWER.citations,
          model: 'qwen3:4b-instruct',
          created_at: '2026-12-09T10:00:00Z',
          passages_used: 7,
          passages_total: 71,
        })
      },
    })
    renderWithClient(<App />)

    fireEvent.click(await screen.findByRole('button', { name: 'Summary of report.pdf' }))
    const dialog = await screen.findByRole('dialog', { name: 'Summary' })
    expect(await within(dialog).findByText('No summary yet.')).toBeInTheDocument()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Write summary' }))

    expect(await within(dialog).findByText(/Latin America grew fastest/)).toBeInTheDocument()
    expect(
      within(dialog).getByText('Based on 7 of 71 passages spread through the document.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Rewrite summary' })).toBeEnabled()

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})

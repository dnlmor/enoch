import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../src/App'
import { ANSWER, json, mockApi, ndjson, READY_DOC, renderWithClient } from './utils'

const HEALTH = { status: 'ok', version: '0.1.0', dependencies: { database: 'ok', llm: 'ok' } }

describe('App', () => {
  it('lets a user ask a question over a ready document and see cited sources', async () => {
    let sent: unknown
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'POST /chat/stages': (_url, init) => {
        sent = JSON.parse(String(init?.body))
        return ndjson([
          { type: 'stage', stage: 'retrieving' },
          { type: 'result', data: ANSWER },
        ])
      },
    })
    renderWithClient(<App />)

    // Ready documents are selected automatically.
    const checkbox = await screen.findByRole('checkbox', { name: 'report.pdf' })
    await waitFor(() => expect(checkbox).toBeChecked())
    expect(screen.getByRole('status', { name: 'System status' })).toHaveTextContent(
      'Database: ready',
    )
    expect(screen.getByRole('meter', { name: 'Storage' })).toHaveAttribute(
      'aria-valuetext',
      '183 KB of 50 MB used',
    )

    fireEvent.change(screen.getByLabelText('Ask a question about your documents'), {
      target: { value: 'Which region grew fastest?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))

    const answer = await screen.findByRole('article', { name: /Which region grew fastest/ })
    await within(answer).findByText(/Latin America grew fastest/)
    expect(within(answer).getByRole('button', { name: /^Source 1:/ })).toBeInTheDocument()
    expect(sent).toEqual({ question: 'Which region grew fastest?', document_ids: ['doc-1'] })
  })

  it('adds a labelled "Beyond your documents" section only when asked', async () => {
    let sent: unknown
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
      'POST /chat/stages': (_url, init) => {
        sent = JSON.parse(String(init?.body))
        return ndjson([
          { type: 'stage', stage: 'general_knowledge' },
          {
            type: 'result',
            data: { ...ANSWER, beyond_documents: 'Growth figures change every year.' },
          },
        ])
      },
    })
    renderWithClient(<App />)
    const checkbox = await screen.findByRole('checkbox', { name: 'report.pdf' })
    await waitFor(() => expect(checkbox).toBeChecked())

    const toggle = screen.getByRole('switch', { name: 'General knowledge' })
    expect(toggle).not.toBeChecked()
    fireEvent.click(toggle)
    fireEvent.change(screen.getByLabelText('Ask a question about your documents'), {
      target: { value: 'Which region grew fastest?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))

    const answer = await screen.findByRole('article', { name: /Which region grew fastest/ })
    const beyond = await within(answer).findByRole('region', { name: 'Beyond your documents' })
    expect(beyond).toHaveTextContent('not checked against your documents')
    expect(beyond).toHaveTextContent('Growth figures change every year.')
    expect(within(beyond).queryByRole('button', { name: /^Source/ })).toBeNull()
    expect(sent).toEqual({
      question: 'Which region grew fastest?',
      document_ids: ['doc-1'],
      general_knowledge: true,
    })
  })

  it('asks the user to select a document when none is selected', async () => {
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [READY_DOC] }),
    })
    renderWithClient(<App />)

    const checkbox = await screen.findByRole('checkbox', { name: 'report.pdf' })
    await waitFor(() => expect(checkbox).toBeChecked())
    fireEvent.click(checkbox)

    expect(await screen.findByText('Select the documents to search')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
  })

  it('shows failed documents with their reason and keeps them unselectable', async () => {
    const failed = {
      ...READY_DOC,
      id: 'doc-2',
      filename: 'scan.pdf',
      status: 'failed',
      error_code: 'no_extractable_text',
      error_message:
        'No text could be extracted. Scanned or image-only PDFs are not supported yet.',
    }
    mockApi({
      'GET /health': () => json(HEALTH),
      'GET /documents': () => json({ documents: [failed] }),
    })
    renderWithClient(<App />)

    expect(await screen.findByText(/Scanned or image-only PDFs/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'scan.pdf' })).toBeDisabled()
    expect(screen.getByText('Upload a PDF to get started')).toBeInTheDocument()
  })
})

import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ChatInput } from '../src/components/chat/ChatInput'
import { DocumentUpload } from '../src/components/documents/DocumentUpload'
import { renderWithClient } from './utils'

describe('ChatInput', () => {
  it('sends on Enter and keeps Shift+Enter for new lines', () => {
    const onSubmit = vi.fn()
    render(<ChatInput disabled={false} onSubmit={onSubmit} />)
    const box = screen.getByLabelText('Ask a question about your documents')

    fireEvent.change(box, { target: { value: '  What is RAG?  ' } })
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true })
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.keyDown(box, { key: 'Enter' })
    expect(onSubmit).toHaveBeenCalledWith('What is RAG?')
  })

  it('explains why asking is disabled', () => {
    render(<ChatInput disabled disabledReason="Select at least one document" onSubmit={vi.fn()} />)
    expect(screen.getByPlaceholderText('Select at least one document')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
  })
})

describe('DocumentUpload', () => {
  it('rejects a non-PDF before contacting the server', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    renderWithClient(<DocumentUpload />)

    fireEvent.change(screen.getByLabelText('Upload PDF files'), {
      target: { files: [new File(['hello'], 'notes.txt', { type: 'text/plain' })] },
    })

    expect(screen.getByRole('alert')).toHaveTextContent('"notes.txt" is not a PDF')
    expect(fetchSpy).not.toHaveBeenCalled()
  })
})

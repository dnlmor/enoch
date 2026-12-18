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
    renderWithClient(<DocumentUpload usedBytes={0} />)

    fireEvent.change(screen.getByLabelText('Upload PDF or PowerPoint files'), {
      target: { files: [new File(['hello'], 'notes.txt', { type: 'text/plain' })] },
    })

    expect(screen.getByRole('alert')).toHaveTextContent(
      '"notes.txt" is not a PDF or PowerPoint file',
    )
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('refuses a PDF that would overfill the library, before contacting the server', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    renderWithClient(<DocumentUpload usedBytes={49.5 * 1024 * 1024} />)
    const pdf = new File([new Uint8Array(1024 * 1024)], 'slides.pdf', { type: 'application/pdf' })

    fireEvent.change(screen.getByLabelText('Upload PDF or PowerPoint files'), {
      target: { files: [pdf] },
    })

    expect(screen.getByRole('alert')).toHaveTextContent(
      '"slides.pdf" (1.0 MB) does not fit: 49.5 MB of 50 MB is used.',
    )
    expect(fetchSpy).not.toHaveBeenCalled()
  })
})

describe('file checks and labels for slides', () => {
  it('accepts .pptx and explains old .ppt files', async () => {
    const { checkFile } = await import('../src/lib/files')
    const pptx = new File(['x'], 'plan.pptx')
    expect(checkFile(pptx)).toBeNull()
    expect(checkFile(new File(['x'], 'old.ppt'))).toMatch(/Save it as .pptx/)
  })

  it('labels citations from a presentation as slides', async () => {
    const { formatPages } = await import('../src/lib/format')
    expect(formatPages([5], 'plan.pptx')).toBe('slide 5')
    expect(formatPages([5, 6], 'plan.pptx')).toBe('slides 5–6')
    expect(formatPages([2, 3], 'report.pdf')).toBe('pp. 2–3')
  })
})

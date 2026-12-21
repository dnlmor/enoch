import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ProcessingState } from '../src/components/chat/ProcessingState'

describe('ProcessingState', () => {
  it('adds the search-again step only once a corrective search starts', () => {
    const { rerender } = render(<ProcessingState stage="validating" startedAt={Date.now()} />)
    expect(screen.queryByText('Searching again and rewriting the answer')).not.toBeInTheDocument()
    rerender(<ProcessingState stage="searching_again" startedAt={Date.now()} />)
    expect(screen.getByText('Searching again and rewriting the answer')).toBeInTheDocument()
    expect(screen.getByText('Checking citations').closest('li')).toHaveTextContent('(done)')
  })
})

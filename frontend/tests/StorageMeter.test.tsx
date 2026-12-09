import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StorageMeter } from '../src/components/documents/StorageMeter'
import type { DocumentInfo } from '../src/types/api'
import { READY_DOC } from './utils'

const MB = 1024 * 1024
const doc = (id: string, size: number) => ({ ...READY_DOC, id, size_bytes: size }) as DocumentInfo

describe('StorageMeter', () => {
  it('starts at zero for an empty library', () => {
    render(<StorageMeter documents={[]} />)
    const meter = screen.getByRole('meter', { name: 'Storage' })
    expect(meter).toHaveAttribute('aria-valuenow', '0')
    expect(meter).toHaveAttribute('aria-valuetext', '0 B of 50 MB used')
  })

  it('sums every stored PDF against 50 MB', () => {
    render(<StorageMeter documents={[doc('a', 3 * MB), doc('b', 2 * MB)]} />)
    expect(screen.getByRole('meter', { name: 'Storage' })).toHaveAttribute(
      'aria-valuetext',
      '5.0 MB of 50 MB used',
    )
    expect(screen.queryByText(/Library is full/)).not.toBeInTheDocument()
  })

  it('says when the library is full', () => {
    render(<StorageMeter documents={[doc('a', 45 * MB), doc('b', 6 * MB)]} />)
    expect(screen.getByRole('meter', { name: 'Storage' })).toHaveAttribute(
      'aria-valuenow',
      String(50 * MB),
    )
    expect(screen.getByText(/Library is full/)).toBeInTheDocument()
  })
})

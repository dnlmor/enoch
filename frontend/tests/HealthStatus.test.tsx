import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { HealthStatus } from '../src/components/HealthStatus'

function mockFetch(response: Partial<Response> | Error) {
  return vi
    .spyOn(globalThis, 'fetch')
    .mockImplementation(() =>
      response instanceof Error ? Promise.reject(response) : Promise.resolve(response as Response),
    )
}

describe('HealthStatus', () => {
  it('shows each dependency when the API responds', async () => {
    mockFetch({
      ok: true,
      json: async () => ({
        status: 'degraded',
        version: '0.1.0',
        dependencies: { database: 'ok', llm: 'error' },
      }),
    })

    render(<HealthStatus />)

    expect(await screen.findByText(/API v0\.1\.0/)).toBeInTheDocument()
    expect(screen.getByText('Database').nextSibling).toHaveTextContent('Connected')
    expect(screen.getByText('Language model').nextSibling).toHaveTextContent('Unavailable')
  })

  it('shows an alert when the API cannot be reached', async () => {
    mockFetch(new TypeError('Failed to fetch'))

    render(<HealthStatus />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unreachable')
  })
})

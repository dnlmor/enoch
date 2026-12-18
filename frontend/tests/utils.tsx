import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { vi } from 'vitest'

export function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

export function ndjson(events: unknown[]): Response {
  const text = events.map((e) => JSON.stringify(e)).join('\n') + '\n'
  return new Response(text, { headers: { 'content-type': 'application/x-ndjson' } })
}

type Route = (url: string, init?: RequestInit) => Response | Promise<Response>

/** Routes fetch calls by "METHOD path" suffix, e.g. "GET /documents". */
export function mockApi(routes: Record<string, Route>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    const key = Object.keys(routes).find((k) => {
      const [m, path] = k.split(' ')
      return m === method && new URL(url).pathname.endsWith(path)
    })
    if (!key) throw new Error(`Unmocked request: ${method} ${url}`)
    return routes[key](url, init)
  })
}

export const READY_DOC = {
  id: 'doc-1',
  filename: 'report.pdf',
  status: 'ready',
  error_code: null,
  error_message: null,
  page_count: 5,
  chunk_count: 11,
  size_bytes: 187811,
  title: 'Report',
  created_at: '2026-12-09T00:00:00Z',
  updated_at: '2026-12-09T00:00:00Z',
}

export const ANSWER = {
  answer: 'Latin America grew fastest [S1].',
  abstained: false,
  abstention_reason: null,
  partial: false,
  not_covered: null,
  citations: [
    {
      source_id: 'S1',
      chunk_id: 'c1',
      document_id: 'doc-1',
      filename: 'report.pdf',
      page_numbers: [2, 3],
      excerpt: 'Latin America was the fastest-growing region at 17.1%.',
    },
  ],
  model: 'qwen3:4b-instruct',
  retrieval: {
    embedding_model: 'bge',
    candidates_considered: 11,
    chunks_retrieved: 5,
    sources_in_prompt: 5,
  },
  usage: { prompt_tokens: 2000, completion_tokens: 20 },
  timings_ms: { retrieval: 400, generation: 9000, total: 9400 },
  conversation_id: null,
  message_id: null,
  standalone_question: null,
  beyond_documents: null,
}

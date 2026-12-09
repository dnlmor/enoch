import { describe, expect, it, vi } from 'vitest'
import { ApiError, askQuestion, listDocuments } from '../src/services/api'
import { ANSWER, json, mockApi, ndjson } from './utils'

describe('askQuestion', () => {
  it('reports each stage and returns the verified result', async () => {
    mockApi({
      'POST /chat/stages': () =>
        ndjson([
          { type: 'stage', stage: 'retrieving' },
          { type: 'stage', stage: 'generating' },
          { type: 'stage', stage: 'validating' },
          { type: 'result', data: ANSWER },
        ]),
    })
    const stages: string[] = []

    const result = await askQuestion('q', ['doc-1'], (s) => stages.push(s))

    expect(stages).toEqual(['retrieving', 'generating', 'validating'])
    expect(result.answer).toBe(ANSWER.answer)
  })

  it('turns an error event into an ApiError with the backend code', async () => {
    mockApi({
      'POST /chat/stages': () =>
        ndjson([
          { type: 'stage', stage: 'retrieving' },
          { type: 'error', status: 503, error: { code: 'llm_unavailable', message: 'Down' } },
        ]),
    })
    const error = await askQuestion('q', ['doc-1'], vi.fn()).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).code).toBe('llm_unavailable')
    expect((error as ApiError).status).toBe(503)
  })

  it('reports HTTP errors with the backend error message', async () => {
    mockApi({
      'POST /chat/stages': () => json({ error: { code: 'not_found', message: 'Not found.' } }, 404),
    })
    await expect(askQuestion('q', ['x'], vi.fn())).rejects.toMatchObject({
      code: 'not_found',
      status: 404,
    })
  })
})

describe('listDocuments', () => {
  it('explains when the backend cannot be reached', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(listDocuments()).rejects.toMatchObject({ code: 'network_error' })
  })
})

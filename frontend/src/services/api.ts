import type {
  ApiErrorBody,
  ChatResponse,
  ChatStage,
  ConversationDetail,
  ConversationSummary,
  DocumentInfo,
  DocumentSummary,
  HealthResponse,
} from '../types/api'

export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

/** The original file of a document: a PDF opens at `page` in the browser's viewer, a
 * presentation is downloaded. */
export function documentFileUrl(documentId: string, page?: number): string {
  const url = `${API_BASE_URL}/documents/${encodeURIComponent(documentId)}/file`
  return page ? `${url}#page=${page}` : url
}

/** An error with the backend's stable code, safe to show to users. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: Record<string, unknown>
  /** The request's ID in the server logs, when the server sent one. */
  readonly requestId?: string

  constructor(status: number, body: ApiErrorBody, requestId?: string | null) {
    super(body.message)
    this.name = 'ApiError'
    this.status = status
    this.code = body.code
    this.details = body.details
    this.requestId = body.request_id ?? requestId ?? undefined
  }
}

const NETWORK_ERROR: ApiErrorBody = {
  code: 'network_error',
  message: 'Cannot reach the Enoch API. Is the backend running on port 8000?',
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, NETWORK_ERROR)
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { error?: ApiErrorBody } | null
    throw new ApiError(
      response.status,
      body?.error ?? { code: 'http_error', message: `Request failed (HTTP ${response.status}).` },
      response.headers.get('X-Request-ID'),
    )
  }
  return response
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return (await request('/health', { signal })).json() as Promise<HealthResponse>
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const body = (await (await request('/documents')).json()) as { documents: DocumentInfo[] }
  return body.documents
}

export async function uploadDocument(file: File): Promise<DocumentInfo> {
  const form = new FormData()
  form.append('file', file)
  return (
    await request('/documents', { method: 'POST', body: form })
  ).json() as Promise<DocumentInfo>
}

export async function deleteDocument(id: string): Promise<void> {
  await request(`/documents/${id}`, { method: 'DELETE' })
}

type StageEvent =
  | { type: 'stage'; stage: ChatStage }
  | { type: 'result'; data: ChatResponse }
  | { type: 'error'; status: number; error: ApiErrorBody }

/**
 * Asks a question and reports each backend stage as it really starts.
 * The answer only arrives after citation validation. The only unverified text is the
 * optional `beyond_documents` section, which the UI labels as unchecked.
 */
export async function askQuestion(
  question: string,
  documentIds: string[],
  onStage: (stage: ChatStage) => void,
  options: {
    conversationId?: string | null
    signal?: AbortSignal
    /** Also ask for the "Beyond your documents" section (model's general knowledge). */
    generalKnowledge?: boolean
  } = {},
): Promise<ChatResponse> {
  const body: Record<string, unknown> = { question, document_ids: documentIds }
  if (options.conversationId) body.conversation_id = options.conversationId
  if (options.generalKnowledge) body.general_knowledge = true
  const response = await request('/chat/stages', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    signal: options.signal,
  })
  if (!response.body) throw new ApiError(0, NETWORK_ERROR)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (!line.trim()) continue
      const event = JSON.parse(line) as StageEvent
      if (event.type === 'stage') onStage(event.stage)
      else if (event.type === 'result') return event.data
      else throw new ApiError(event.status, event.error, response.headers.get('X-Request-ID'))
    }
    if (done) break
  }
  throw new ApiError(0, { code: 'incomplete_response', message: 'The answer was interrupted.' })
}

export async function listConversations(): Promise<ConversationSummary[]> {
  const body = (await (await request('/conversations')).json()) as {
    conversations: ConversationSummary[]
  }
  return body.conversations
}

export async function getConversation(id: string): Promise<ConversationDetail> {
  return (await request(`/conversations/${id}`)).json() as Promise<ConversationDetail>
}

export async function deleteConversation(id: string): Promise<void> {
  await request(`/conversations/${id}`, { method: 'DELETE' })
}

/** The saved summary, or null if none has been written yet. */
export async function getSummary(documentId: string): Promise<DocumentSummary | null> {
  try {
    return (await (await request(`/documents/${documentId}/summary`)).json()) as DocumentSummary
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export async function createSummary(documentId: string): Promise<DocumentSummary> {
  return (
    await request(`/documents/${documentId}/summary`, { method: 'POST' })
  ).json() as Promise<DocumentSummary>
}

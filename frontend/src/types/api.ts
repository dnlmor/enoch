export type DependencyStatus = 'ok' | 'error'

export interface HealthResponse {
  status: 'ok' | 'degraded'
  version: string
  dependencies: { database: DependencyStatus; llm: DependencyStatus }
}

export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed'

export interface DocumentInfo {
  id: string
  filename: string
  status: DocumentStatus
  error_code: string | null
  error_message: string | null
  page_count: number | null
  chunk_count: number | null
  size_bytes: number
  title: string | null
  created_at: string
  updated_at: string
}

export interface Citation {
  source_id: string
  chunk_id: string
  document_id: string
  filename: string
  page_numbers: number[]
  excerpt: string
  /** The passage includes a picture description written by the model (9b-2). */
  from_picture?: boolean
}

export interface ChatResponse {
  answer: string
  abstained: boolean
  abstention_reason: string | null
  partial: boolean
  not_covered: string | null
  citations: Citation[]
  model: string
  retrieval: {
    embedding_model: string
    candidates_considered: number
    chunks_retrieved: number
    sources_in_prompt: number
  }
  usage: { prompt_tokens: number | null; completion_tokens: number | null }
  timings_ms: Record<string, number>
  conversation_id: string | null
  message_id: string | null
  /** How a follow-up was understood (rewritten as a standalone question), if it was. */
  standalone_question: string | null
  /** The model's general knowledge, not checked against the documents; null unless asked. */
  beyond_documents: string | null
}

/** The parts of an answer the chat shows; saved messages carry only these. */
export type AnswerView = Pick<
  ChatResponse,
  'answer' | 'abstained' | 'abstention_reason' | 'partial' | 'not_covered' | 'citations'
> & { standalone_question?: string | null; beyond_documents?: string | null }

export interface ConversationSummary {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

export interface StoredMessage {
  id: string
  position: number
  question: string
  standalone_question: string | null
  answer: string
  abstained: boolean
  abstention_reason: string | null
  partial: boolean
  not_covered: string | null
  citations: Citation[]
  document_ids: string[]
  created_at: string
  beyond_documents?: string | null
}

export interface ConversationDetail extends ConversationSummary {
  messages: StoredMessage[]
}

export interface DocumentSummary {
  document_id: string
  summary: string
  citations: Citation[]
  model: string
  created_at: string
  passages_used: number
  passages_total: number
}

export type ChatStage = 'retrieving' | 'generating' | 'validating' | 'general_knowledge'

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
  /** The ID of the request in the server logs, for reporting a problem. */
  request_id?: string | null
}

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
}

export type ChatStage = 'retrieving' | 'generating' | 'validating'

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
}

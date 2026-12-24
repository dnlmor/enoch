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

export interface TracePassage {
  chunk_id: string
  filename: string
  page_numbers: number[]
  /** 1 − cosine distance to the question (meaning search); null for a neighbour. */
  similarity: number | null
  vector_rank: number | null
  keyword_rank: number | null
  fused_score: number | null
  /** Position after the cross-encoder reranker; null if it did not re-score this one. */
  rerank_rank?: number | null
  /** The reranker's raw score (higher = more relevant). */
  rerank_score?: number | null
  selected: boolean
  reason: 'ranked' | 'fair_share' | 'named_document' | 'every_document' | 'neighbour' | null
  in_prompt: boolean
  cited: boolean
  from_picture?: boolean
}

/** A cited sentence and the share of its words its cited passages contain. */
export interface TraceClaim {
  text: string
  sources: string[]
  /** 0–1; null when the sentence was not compared. */
  score: number | null
  /** Below the threshold: the cited passages may not support it. */
  low: boolean
  skipped: 'absence' | 'calculation' | 'idea' | 'heading' | 'unknown_source' | null
}

/** "How Enoch found this answer": the steps from question to verified answer. */
export interface AnswerTrace {
  mode: string
  documents_searched: number
  hybrid: boolean
  top_k: number
  every_document: boolean
  vector_candidates: number
  keyword_candidates: number
  removed_as_redundant: number
  /** Cross-encoder model name; null when reranking is off. */
  reranker?: string | null
  reranked?: number
  rerank_truncated?: number
  rerank_ms?: number | null
  /** Chunks next to the best passages, added for context (small-to-big). */
  neighbours_added?: number
  /** A second search ran after a refusal or a partial answer; its answer kept or not. */
  corrective?: 'refusal' | 'partial' | null
  corrective_query?: string | null
  corrective_kept?: boolean
  passages: TracePassage[]
  checks: {
    outcome: 'answered' | 'partial' | 'withheld' | 'refused' | 'no_sources'
    reason: string | null
    retry: 'arithmetic' | 'self_correction' | 'verdict' | 'ideas' | null
    sentences_removed: number
    truncated: boolean
    /** Superlatives that still look wrong after the verdict retry (absent on older answers). */
    verdict_problems?: string[]
  }
  /** Word-overlap support of each cited sentence (absent on older answers). */
  claims?: TraceClaim[]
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
  /** Retrieval and checking steps; only on live answers (not stored with the chat). */
  trace?: AnswerTrace | null
}

/** The parts of an answer the chat shows; saved messages carry only these. */
export type AnswerView = Pick<
  ChatResponse,
  'answer' | 'abstained' | 'abstention_reason' | 'partial' | 'not_covered' | 'citations'
> & {
  standalone_question?: string | null
  beyond_documents?: string | null
  trace?: AnswerTrace | null
  timings_ms?: Record<string, number>
}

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

export type ChatStage =
  'retrieving' | 'generating' | 'validating' | 'searching_again' | 'general_knowledge'

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
  /** The ID of the request in the server logs, for reporting a problem. */
  request_id?: string | null
}

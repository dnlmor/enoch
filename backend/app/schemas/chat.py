from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.ingestion.pictures import PICTURE_LABEL
from app.services.chat_service import ChatResult

EXCERPT_CHARS = 280


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[UUID]
    # Continue an existing conversation; omit to start a new one.
    conversation_id: UUID | None = None
    # Add a "Beyond your documents" section from the model's general knowledge (8d).
    general_knowledge: bool = False

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question must not be blank")
        return value


class Citation(BaseModel):
    source_id: str
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_numbers: list[int]
    excerpt: str
    # The passage includes a picture description written by the model (9b-2).
    from_picture: bool = False


class TracePassage(BaseModel):
    """A passage considered for the answer, and what happened to it."""

    chunk_id: UUID
    filename: str
    page_numbers: list[int]
    # 1 - cosine distance to the question (vector search); None for a neighbour.
    similarity: float | None
    vector_rank: int | None
    keyword_rank: int | None  # None: the keyword search did not find it
    fused_score: float | None  # reciprocal rank fusion score, hybrid search only
    rerank_rank: int | None = None  # position after the reranker; None if not re-scored
    rerank_score: float | None = None  # the reranker's raw score (higher = more relevant)
    selected: bool  # returned by retrieval
    # ranked, fair_share, named_document, every_document, neighbour (small-to-big)
    reason: str | None
    in_prompt: bool  # given to the model (it fit the context budget)
    cited: bool  # cited by the verified answer
    from_picture: bool = False


class TraceClaim(BaseModel):
    """One cited sentence and how many of its words its cited passages contain."""

    text: str
    sources: list[str]  # source ids as written, e.g. ["S1", "S3"]
    score: float | None  # share of content words found; None when not checked
    low: bool  # below the threshold: the cited passages may not support it
    skipped: str | None  # absence, calculation, idea, heading, unknown_source


class TraceChecks(BaseModel):
    outcome: str  # answered, partial, withheld, refused, no_sources
    reason: str | None  # abstention reason when withheld or refused
    # "arithmetic", "self_correction", "verdict" or "ideas": the model was asked again
    retry: str | None
    # Superlatives that still look wrong after the verdict check's retry (kept, flagged).
    verdict_problems: list[str] = []
    sentences_removed: int
    truncated: bool


class Trace(BaseModel):
    """The "How Enoch found this answer" panel: every step from question to answer."""

    mode: str  # how the question was routed
    documents_searched: int
    hybrid: bool
    top_k: int
    every_document: bool  # each selected document guaranteed a passage
    vector_candidates: int
    keyword_candidates: int
    removed_as_redundant: int
    reranker: str | None = None  # cross-encoder model name; None when reranking is off
    reranked: int = 0  # candidates the reranker scored
    rerank_truncated: int = 0  # of those, cut at the model's length limit
    rerank_ms: float | None = None
    neighbours_added: int = 0  # chunks next to the best passages, added for context
    # Corrective search: "refusal" or "partial" when a second search ran, what it looked
    # for (the missing part; None for a broader search), and whether its answer was kept.
    corrective: str | None = None
    corrective_query: str | None = None
    corrective_kept: bool = False
    passages: list[TracePassage]
    checks: TraceChecks
    claims: list[TraceClaim] = []


class RetrievalInfo(BaseModel):
    embedding_model: str
    candidates_considered: int
    chunks_retrieved: int
    sources_in_prompt: int


class Usage(BaseModel):
    prompt_tokens: int | None
    completion_tokens: int | None


class ChatResponse(BaseModel):
    answer: str
    abstained: bool
    abstention_reason: str | None
    partial: bool
    not_covered: str | None
    citations: list[Citation]
    model: str
    retrieval: RetrievalInfo
    usage: Usage
    timings_ms: dict[str, float]
    conversation_id: UUID | None = None
    message_id: UUID | None = None
    # How Enoch understood a follow-up question (rewrite mode), when it was rewritten.
    standalone_question: str | None = None
    # The model's general knowledge, unchecked against the documents; null unless asked.
    beyond_documents: str | None = None
    # The retrieval and checking steps behind this answer (not stored with the chat).
    trace: Trace | None = None

    @classmethod
    def from_result(
        cls, r: ChatResult, conversation_id: UUID | None = None, message_id: UUID | None = None
    ) -> ChatResponse:
        return cls(
            conversation_id=conversation_id,
            message_id=message_id,
            standalone_question=r.standalone_question,
            beyond_documents=r.beyond_documents,
            answer=r.answer,
            abstained=r.abstained,
            abstention_reason=r.abstention_reason,
            partial=r.partial,
            not_covered=r.not_covered,
            citations=[
                Citation(
                    source_id=s.source_id,
                    chunk_id=s.hit.chunk_id,
                    document_id=s.hit.document_id,
                    filename=s.hit.filename,
                    page_numbers=s.hit.page_numbers,
                    excerpt=_excerpt(s.hit.text),
                    from_picture=PICTURE_LABEL in s.hit.text,
                )
                for s in r.citations
            ],
            model=r.model,
            retrieval=RetrievalInfo(
                embedding_model=r.retrieval.embedding_model,
                candidates_considered=r.retrieval.candidates_considered,
                chunks_retrieved=len(r.retrieval.results),
                sources_in_prompt=r.sources_in_prompt,
            ),
            usage=Usage(prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens),
            timings_ms={k: round(v, 1) for k, v in r.timings_ms.items()},
            trace=build_trace(r),
        )


def _retry_kind(r: ChatResult) -> str | None:
    if r.verdict_retried:
        return "verdict"
    if r.ideas_retried:
        return "ideas"
    if not r.repaired:
        return None
    return "self_correction" if r.self_corrected else "arithmetic"


def build_trace(r: ChatResult) -> Trace | None:
    t = r.retrieval.trace
    if t is None:
        return None
    in_prompt = set(r.prompt_chunk_ids)
    cited = {s.hit.chunk_id for s in r.citations}
    if r.abstention_reason == "no_relevant_sources":
        outcome = "no_sources"
    elif r.abstention_reason == "model_abstained":
        outcome = "refused"
    elif r.abstained:
        outcome = "withheld"
    else:
        outcome = "partial" if r.partial else "answered"
    return Trace(
        mode=r.mode,
        documents_searched=t.documents_searched,
        hybrid=t.hybrid,
        top_k=t.top_k,
        every_document=t.every_document,
        vector_candidates=t.vector_candidates,
        keyword_candidates=t.keyword_candidates,
        removed_as_redundant=r.retrieval.removed_as_redundant,
        reranker=t.reranker,
        reranked=t.reranked,
        rerank_truncated=t.rerank_truncated,
        rerank_ms=None if t.rerank_ms is None else round(t.rerank_ms, 1),
        neighbours_added=len(r.neighbour_chunk_ids),
        corrective=r.corrective,
        corrective_query=r.corrective_query,
        corrective_kept=r.corrective_kept,
        passages=[
            TracePassage(
                chunk_id=c.hit.chunk_id,
                filename=c.hit.filename,
                page_numbers=c.hit.page_numbers,
                similarity=round(1 - c.hit.distance, 4),
                vector_rank=c.vector_rank,
                keyword_rank=c.keyword_rank,
                fused_score=None if c.fused_score is None else round(c.fused_score, 5),
                rerank_rank=c.rerank_rank,
                rerank_score=None if c.rerank_score is None else round(c.rerank_score, 4),
                selected=c.selected,
                reason=c.reason,
                in_prompt=c.hit.chunk_id in in_prompt,
                cited=c.hit.chunk_id in cited,
                from_picture=PICTURE_LABEL in c.hit.text,
            )
            for c in t.candidates
        ]
        + [
            TracePassage(
                chunk_id=h.chunk_id,
                filename=h.filename,
                page_numbers=h.page_numbers,
                similarity=None,
                vector_rank=None,
                keyword_rank=None,
                fused_score=None,
                selected=True,
                reason="neighbour",
                in_prompt=True,
                cited=h.chunk_id in cited,
                from_picture=PICTURE_LABEL in h.text,
            )
            for h in r.prompt_passages
            if h.chunk_id in r.neighbour_chunk_ids
        ],
        claims=[
            TraceClaim(
                text=c.text,
                sources=list(c.source_ids),
                score=None if c.score is None else round(c.score, 3),
                low=c.low,
                skipped=c.skipped,
            )
            for c in r.claim_support
        ],
        checks=TraceChecks(
            outcome=outcome,
            reason=r.abstention_reason if r.abstained else None,
            retry=_retry_kind(r),
            verdict_problems=list(r.verdict_problems),
            sentences_removed=r.dropped_sentences,
            truncated=r.truncated,
        ),
    )


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= EXCERPT_CHARS:
        return text
    cut = text[:EXCERPT_CHARS].rsplit(" ", 1)[0]
    return cut + "…"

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
        )


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= EXCERPT_CHARS:
        return text
    cut = text[:EXCERPT_CHARS].rsplit(" ", 1)[0]
    return cut + "…"

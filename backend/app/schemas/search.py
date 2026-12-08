from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.retrieval.retriever import RetrievalResult


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # May be empty in the schema so the service can answer with a clear,
    # specific error instead of a generic validation message.
    document_ids: list[UUID]
    top_k: int | None = Field(default=None, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question must not be blank")
        return value


class SearchHit(BaseModel):
    rank: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_numbers: list[int]
    content: str
    distance: float = Field(description="Cosine distance: lower is a better match")
    similarity: float = Field(description="1 - distance")


class SearchResponse(BaseModel):
    query: str
    embedding_model: str
    top_k: int
    candidates_considered: int
    removed_as_redundant: int
    removed_by_distance: int
    returned: int
    duration_ms: float
    timings_ms: dict[str, float]
    results: list[SearchHit]

    @classmethod
    def from_result(cls, query: str, top_k: int, r: RetrievalResult) -> SearchResponse:
        return cls(
            query=query,
            embedding_model=r.embedding_model,
            top_k=top_k,
            candidates_considered=r.candidates_considered,
            removed_as_redundant=r.removed_as_redundant,
            removed_by_distance=r.removed_by_distance,
            returned=len(r.results),
            duration_ms=round(r.duration_ms, 1),
            timings_ms={k: round(v, 1) for k, v in r.timings_ms.items()},
            results=[
                SearchHit(
                    rank=x.rank,
                    chunk_id=x.hit.chunk_id,
                    document_id=x.hit.document_id,
                    filename=x.hit.filename,
                    chunk_index=x.hit.chunk_index,
                    page_numbers=x.hit.page_numbers,
                    content=x.hit.text,
                    distance=round(x.hit.distance, 4),
                    similarity=round(x.similarity, 4),
                )
                for x in r.results
            ],
        )

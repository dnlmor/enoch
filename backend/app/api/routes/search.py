"""POST /search — retrieval only, no LLM. A development tool for inspecting
which chunks a question retrieves (and why) before generation exists."""

from fastapi import APIRouter

from app.api.dependencies import AppSettings, EmbedderDep, OwnerId, Repository, RerankerDep
from app.retrieval.retriever import retrieve
from app.schemas.search import SearchRequest, SearchResponse

router = APIRouter(tags=["debug"])


@router.post("/search", response_model=SearchResponse)
def search(
    body: SearchRequest,
    owner_id: OwnerId,
    repository: Repository,
    embedder: EmbedderDep,
    reranker: RerankerDep,
    settings: AppSettings,
) -> SearchResponse:
    result = retrieve(
        repository=repository,
        embedder=embedder,
        owner_id=owner_id,  # from the backend identity, never from the request
        document_ids=body.document_ids,
        question=body.question,
        settings=settings.retrieval,
        top_k=body.top_k,
        reranker=reranker,
    )
    return SearchResponse.from_result(body.question, body.top_k or settings.retrieval_top_k, result)

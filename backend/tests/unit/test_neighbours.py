"""Small-to-big context (Milestone 10, step 3): neighbouring passages."""

from uuid import uuid4

from app.core.config import Settings
from app.db.documents import ChunkHit
from app.retrieval.neighbours import add_neighbours, trim_after, trim_before
from app.retrieval.settings import RetrievalSettings
from app.services.chat_service import answer_question
from tests.fakes import FakeLLM, InMemoryDocumentRepository, KeywordEmbedder
from tests.unit.test_retrieval import ready_document

DOC = uuid4()


def hit(index: int, text: str, distance: float = 0.1) -> ChunkHit:
    return ChunkHit(uuid4(), DOC, "results.pdf", index, [index + 1], text, distance)


def test_shared_text_is_cut_from_the_neighbour():
    anchor = "Heats were swum in the morning. The 100 m final started at six in the evening."
    following = "The 100 m final started at six in the evening. Varga won in 49.10."
    assert trim_after(anchor, following) == "Varga won in 49.10."
    preceding = "Day one opened with relays. Heats were swum in the morning."
    assert trim_before(preceding, anchor) == "Day one opened with relays."
    assert trim_after("one two", "three four five six seven") == "three four five six seven"


def test_neighbours_sit_next_to_their_passage_and_only_use_the_spare_budget():
    chunks = {i: hit(i, f"chunk {i} " + "word " * 10) for i in range(6)}
    top, second, third = chunks[2], chunks[4], chunks[0]
    asked = []

    def fetch(positions):
        asked.extend(positions)
        return [chunks[i] for _, i in positions if i in chunks]

    expanded = add_neighbours(
        [top, second, third], fetch, lambda h: 10, budget=50, width=1, passages=2
    )
    order = [h.chunk_index for h in expanded.hits]
    # 3 passages cost 30; 2 neighbours fit: chunk 1 before the top passage, chunk 3
    # after it (chunk 3 is also before chunk 4, which then gets nothing more: budget).
    assert order == [1, 2, 3, 4, 0]
    assert len(expanded.neighbours) == 2
    assert {i for _, i in asked} == {1, 3, 5}  # only the first 2 passages get neighbours


def test_retrieved_passages_are_never_pushed_out():
    a, b = hit(0, "alpha " * 5), hit(1, "beta " * 5)
    expanded = add_neighbours([a], lambda p: [b], lambda h: 10, budget=10)
    assert [h.chunk_index for h in expanded.hits] == [0] and not expanded.neighbours
    off = add_neighbours([a], lambda p: [b], lambda h: 1, budget=99, width=0)
    assert off.hits == [a]


def test_answers_see_the_neighbouring_passage_and_the_trace_says_so():
    repo, embedder = InMemoryDocumentRepository(), KeywordEmbedder()
    owner = uuid4()
    passages = [
        "Women's 50 m freestyle final results are listed below.",
        "First place went to Elena Ruiz of Harbour Swim.",
        "Second place went to Hana Sato of Riverside.",
    ]
    doc = ready_document(repo, owner, passages, filename="results.pdf")
    llm = FakeLLM("Elena Ruiz won the women's 50 m freestyle final [S2].")
    settings = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")

    result = answer_question(
        repository=repo,
        embedder=embedder,
        llm=llm,
        owner_id=owner,
        document_ids=[doc.id],
        question="Who won the women's 50 m freestyle final?",
        retrieval_settings=RetrievalSettings(top_k=1, neighbours=1, neighbour_passages=1),
        options=settings.generation,
        followup="context",
    )

    assert len(result.neighbour_chunk_ids) >= 1
    prompt = llm.calls[0][-1]["content"]
    assert "Elena Ruiz" in prompt and "freestyle final results" in prompt
    assert [h.chunk_id for h in result.prompt_passages] == list(result.prompt_chunk_ids)
    from app.schemas.chat import build_trace  # noqa: PLC0415

    trace = build_trace(result)
    assert trace.neighbours_added == len(result.neighbour_chunk_ids)
    assert any(p.reason == "neighbour" and p.similarity is None for p in trace.passages)

"""The eval records the prompt's sources with their text (Milestone 10, step 2), so that
claim-level support can be scored offline. Runs _run_item with in-memory fakes."""

from app.core.config import Settings
from app.evaluation.dataset import Evidence, Item
from app.evaluation.run_eval import EVAL_OWNER_ID, _run_item
from tests.fakes import FakeLLM, InMemoryDocumentRepository, KeywordEmbedder
from tests.unit.test_retrieval import ready_document

PASSAGES = [
    "Photosynthesis converts sunlight into chemical energy inside plant leaves.",
    "Roots absorb water and minerals from the surrounding soil.",
]


def test_run_item_records_each_prompt_source_with_its_text(monkeypatch):
    repo = InMemoryDocumentRepository()
    doc = ready_document(repo, EVAL_OWNER_ID, PASSAGES, filename="plants.pdf")
    item = Item(
        id="pl-01",
        question="How do plants use sunlight?",
        documents=("plants",),
        type="lookup",
        expect="answer",
        evidence=(Evidence("plants", (1,)),),
        facts=(("chemical energy",),),
        status="reviewed",
    )
    settings = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")
    llm = FakeLLM("Plants turn sunlight into chemical energy [S1].")
    page_texts = {"plants": {i + 1: t for i, t in enumerate(PASSAGES)}}

    result = _run_item(
        item, {"plants": doc.id}, page_texts, repo, KeywordEmbedder(), llm, settings, "context"
    )

    assert result.error is None and result.outcome == "answer"
    assert result.sources, "the prompt's passages are recorded"
    first = result.sources[0]
    assert first["id"] == "S1" and first["document"] == "plants"
    assert "sunlight" in first["text"] and first["pages"]
    assert result.search_ms is not None
    assert result.claims_checked == 1 and result.low_support == []

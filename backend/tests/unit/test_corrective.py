"""Corrective search (Milestone 10, step 4): one more search and answer after a refusal
or a partial answer, kept only when it answers more."""

from uuid import uuid4

from app.core.config import Settings
from app.generation.prompts import ABSTENTION_MESSAGE, NOT_COVERED_PREFIX
from app.retrieval.settings import RetrievalSettings
from app.services.chat_service import answer_question
from tests.fakes import FakeLLM, InMemoryDocumentRepository, KeywordEmbedder
from tests.unit.test_retrieval import ready_document

PASSAGES = [
    "The Student Pass gives students a 20 percent discount during exam periods.",
    "Cafes open at seven in the morning on weekdays.",
]
SETTINGS = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")


def ask(replies, corrective="all", question="What discount does the Student Pass give?"):
    repo, embedder = InMemoryDocumentRepository(), KeywordEmbedder()
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES, filename="report.pdf")
    llm = FakeLLM(lambda messages: replies[min(len(llm.calls), len(replies)) - 1])  # noqa: B023
    stages = []
    result = answer_question(
        repository=repo,
        embedder=embedder,
        llm=llm,
        owner_id=owner,
        document_ids=[doc.id],
        question=question,
        retrieval_settings=RetrievalSettings(top_k=1, corrective=corrective),
        options=SETTINGS.generation,
        followup="context",
        on_stage=stages.append,
    )
    return result, llm, stages


ANSWER = "The Student Pass gives a 20 percent discount [S1]."


def test_a_refusal_is_searched_again_and_the_answer_kept():
    result, llm, stages = ask([ABSTENTION_MESSAGE, ANSWER])
    assert len(llm.calls) == 2 and "searching_again" in stages
    assert not result.abstained and result.corrective == "refusal" and result.corrective_kept
    assert result.timings_ms["corrective"] >= 0


def test_a_partial_answer_searches_for_the_missing_part():
    partial = (
        f"The Student Pass gives a 20 percent discount [S1].\n\n{NOT_COVERED_PREFIX} opening hours"
    )
    result, llm, _ = ask([partial, ANSWER])
    assert result.corrective == "partial" and result.corrective_query == "opening hours"
    assert result.corrective_kept and not result.partial


def test_the_first_answer_stays_when_the_second_answers_no_more():
    result, llm, _ = ask([ABSTENTION_MESSAGE, ABSTENTION_MESSAGE])
    assert len(llm.calls) == 2
    assert result.abstained and result.corrective == "refusal" and not result.corrective_kept


def test_no_second_search_when_off_or_when_answered():
    _, llm, stages = ask([ABSTENTION_MESSAGE], corrective="off")
    assert len(llm.calls) == 1 and "searching_again" not in stages
    result, llm, _ = ask([ANSWER])
    assert len(llm.calls) == 1 and result.corrective is None


def test_partial_mode_retries_partial_answers_but_not_refusals():
    partial = f"The Student Pass gives a 20 percent discount [S1].\n\n{NOT_COVERED_PREFIX} hours"
    result, llm, _ = ask([partial, ANSWER], corrective="partial")
    assert result.corrective == "partial" and result.corrective_kept
    refused, llm, _ = ask([ABSTENTION_MESSAGE, ANSWER], corrective="partial")
    assert len(llm.calls) == 1 and refused.abstained and refused.corrective is None


def test_the_setting_defaults_to_partial_and_reads_booleans():
    base = {"database_url": "postgresql://u:p@127.0.0.1:5432/x"}
    assert Settings(**base).retrieval.corrective == "partial"
    assert Settings(**base, corrective_search="true").retrieval.corrective == "all"
    assert Settings(**base, corrective_search=False).retrieval.corrective == "off"

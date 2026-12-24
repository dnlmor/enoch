"""Idea cards (Milestone 10): brainstorm answers split into facts from the documents,
Enoch's reasoning, assumptions and what to check."""

from app.core.config import Settings
from app.generation.ideas import parse_idea_cards
from app.generation.prompts import BRAINSTORM_HINT, IDEA_CARDS_HINT, build_messages, mode_hint
from app.generation.support import check_claims

CARDS = """Northwind could use the Bean Club to fill its new cafes quickly.

Idea: Early access for members in Spain
From the documents: Six of the eight new cafes in 2026 will be in Spain [S2]. Bean Club \
members account for about 46 percent of cafe transactions [S1].
Why: Members already visit often, so inviting them first gives new cafes a busy start.
Assumes: Many members live near the new cafes.
To check: Where members live.

**Idea:** Double stamps on the decaf range
**From the documents:** Northwind launches a decaffeinated range in 2026 [S2].
**Why:** A bonus makes members try the new product.
- **Assumes:** Members want decaf.
- **To check:** How much a bonus stamp costs.
"""

PASSAGES = {
    "S1": "Bean Club members account for about 46 percent of cafe transactions.",
    "S2": "Six of the eight new cafes in 2026 will be in Spain. Northwind launches a "
    "decaffeinated range in 2026.",
}


def test_cards_are_parsed_field_by_field():
    parsed = parse_idea_cards(CARDS)
    assert parsed is not None and parsed.intro.startswith("Northwind could use")
    first, second = parsed.cards
    assert first.kind == "idea" and first.title == "Early access for members in Spain"
    assert "46 percent" in first.evidence and "[S1]" in first.evidence  # wrapped line joined
    assert first.why.startswith("Members already") and first.check == "Where members live."
    assert second.title == "Double stamps on the decaf range"  # bold markers removed
    assert second.assumes == "Members want decaf." and second.check.startswith("How much")


def test_for_and_against_cards():
    text = (
        "For: Less dependence on one site\nFrom the documents: The board lists dependence "
        "on a single roastery as a risk [S1].\n\nAgainst: No decision yet\n"
        "From the documents: No decision has been taken yet [S1]."
    )
    parsed = parse_idea_cards(text)
    assert parsed and [c.kind for c in parsed.cards] == ["for", "against"]


def test_answers_not_written_as_cards_stay_plain_text():
    assert parse_idea_cards("Northwind could offer members early access [S1].") is None
    one = "Idea: Early access\nFrom the documents: Six cafes in Spain [S2]."
    assert parse_idea_cards(one) is None  # a single card is not a set of ideas
    uncited = one + "\n\nIdea: Decaf stamps\nFrom the documents: A decaf range is planned."
    assert parse_idea_cards(uncited) is None  # at least two cards must cite their facts


def test_an_argument_without_document_support_stays_a_card():
    text = (
        "For: Spring dates\nFrom the documents: Dates: 14 to 21 April 2027 [S1].\n\n"
        "Against: Nothing in the documents\nFrom the documents: None\n"
        "Why: The plan names no downside.\n\n"
        "For: Small squad\nFrom the documents: Squad: 24 swimmers [S1]."
    )
    parsed = parse_idea_cards(text)
    assert parsed and len(parsed.cards) == 3 and parsed.cards[1].evidence == ""


def test_the_hint_is_used_only_for_brainstorm_questions_when_on():
    assert mode_hint("brainstorm") == BRAINSTORM_HINT
    assert mode_hint("brainstorm", idea_cards=True) == IDEA_CARDS_HINT
    assert mode_hint("lookup", idea_cards=True) is None
    (_, user) = build_messages("Suggest ways to grow", [], mode="brainstorm", idea_cards=True)
    assert "From the documents:" in user["content"]


def test_card_facts_are_support_checked_and_the_rest_is_skipped():
    claims = check_claims(CARDS, PASSAGES, "brainstorm")
    checked = [c for c in claims if c.score is not None]
    assert checked and all("Why" not in c.text for c in checked)
    assert any("46 percent" in c.text for c in checked)
    assert all(c.skipped == "idea" for c in claims if c.score is None)


def test_defaults_verdict_check_and_idea_cards_on():
    settings = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")
    assert settings.generation.verdict_check and settings.generation.idea_cards


def test_a_citation_in_a_title_is_left_to_the_facts():
    text = (
        "Idea: Offer easy returns [S2].\nFrom the documents: Easy returns reassure [S2].\n\n"
        "Idea: Follow-up emails\nFrom the documents: Follow-up emails reassure [S2]."
    )
    assert parse_idea_cards(text).cards[0].title == "Offer easy returns"


def _brainstorm(replies):
    from uuid import uuid4

    from app.retrieval.settings import RetrievalSettings
    from app.services.chat_service import answer_question
    from tests.fakes import FakeLLM, InMemoryDocumentRepository, KeywordEmbedder
    from tests.unit.test_retrieval import ready_document

    repo, embedder, owner = InMemoryDocumentRepository(), KeywordEmbedder(), uuid4()
    doc = ready_document(repo, owner, ["Membership: 412 members, target 480 members."])
    llm = FakeLLM(lambda messages: replies[min(len(llm.calls), len(replies)) - 1])
    settings = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")
    result = answer_question(
        repository=repo,
        embedder=embedder,
        llm=llm,
        owner_id=owner,
        document_ids=[doc.id],
        question="Suggest ways to reach the membership target.",
        retrieval_settings=RetrievalSettings(top_k=1, corrective="off"),
        options=settings.generation,
        followup="context",
    )
    return result, llm


def test_a_refused_brainstorm_is_asked_once_more_and_the_ideas_kept():
    from app.generation.prompts import ABSTENTION_MESSAGE

    ideas = "Run a member-get-member drive: the club has 412 members and aims for 480 [S1]."
    result, llm = _brainstorm([ABSTENTION_MESSAGE, ideas])
    assert len(llm.calls) == 2 and "build them yourself" in llm.calls[1][-1]["content"]
    assert not result.abstained and result.ideas_retried


def test_a_second_refusal_stays_a_refusal():
    from app.generation.prompts import ABSTENTION_MESSAGE

    result, llm = _brainstorm([ABSTENTION_MESSAGE, ABSTENTION_MESSAGE])
    assert len(llm.calls) == 2 and result.abstained and result.ideas_retried

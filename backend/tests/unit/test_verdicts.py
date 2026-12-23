"""Verdict check (Milestone 10): superlative claims against their cited numbers."""

from app.generation.verdicts import check_verdicts

LECTURE = (
    "Course information\n- Final exam: 14 January 2027, 9:00, room B204.\n"
    "- Assessment: group project 40 percent, midterm quiz 25 percent, final exam 35\n"
    "percent.\n- Group project deadline: 5 December 2026."
)
SWIMS = (
    "Pool attendance\nChart: Swims per month, first half of 2026\n"
    "Swims per month: January = 1240; February = 1310; March = 1580; April = 1455; "
    "May = 1720; June = 1905"
)
MEDALS = (
    "Medal table by club (gold, silver, bronze, total):\nHarbour Swim: 4 gold, 4 silver, "
    "0 bronze, 8 medals\nRiverside SC: 3 gold, 3 silver, 1 bronze, 7 medals\n"
    "Lakeside Swimming: 2 gold, 0 silver, 4 bronze, 6 medals"
)
RESULTS = (
    "Men's finals 50 m freestyle: 1. Mateo Varga (Riverside SC) 22.41; 2. Jonas Brekke "
    "(Northgate Aquatics) 22.58; 3. Liam Osei 22.90. 100 m freestyle: 1. Mateo Varga "
    "49.10; 2. Ravi Menon 49.80. 200 m individual medley: 1. Ravi Menon 2:03.45."
)


def test_a_maximum_that_a_cited_figure_beats_is_found():
    (problem,) = check_verdicts(
        "The final exam counts the most, contributing 35 percent [S1].", {"S1": LECTURE}
    )
    assert problem.claimed == "35" and problem.better == "40"
    assert "group project 40 percent" in problem.context


def test_a_list_maximum_is_checked_by_its_sign():
    (problem,) = check_verdicts("May had the most swims with 1720 [S1].", {"S1": SWIMS})
    assert problem.better == "1905" and "June" in problem.context


def test_correct_verdicts_pass():
    assert check_verdicts("June had the most swims, 1905 [S1].", {"S1": SWIMS}) == []
    assert check_verdicts("Harbour Swim won the most, 4 gold medals [S1].", {"S1": MEDALS}) == []
    assert check_verdicts("Lakeside won the fewest, 2 gold [S1].", {"S1": MEDALS}) == []
    assert check_verdicts("The fastest was Varga in 22.41 [S1].", {"S1": RESULTS}) == []


def test_times_compare_lower_as_faster():
    (problem,) = check_verdicts("The fastest was Brekke with 22.58 [S1].", {"S1": RESULTS})
    assert problem.better == "22.41"
    assert check_verdicts("The slowest time was 2:03.45 [S1].", {"S1": RESULTS}) == []


def test_what_is_not_checked():
    # No number, no citation, a year, the reasoning section, or no comparable numbers.
    assert check_verdicts("France is the most important market [S1].", {"S1": LECTURE}) == []
    assert check_verdicts("The final exam counts the most, 35 percent.", {"S1": LECTURE}) == []
    assert check_verdicts("Most swims were in 2026 [S1].", {"S1": SWIMS}) == []
    assert (
        check_verdicts(
            "June, 1905 [S1].\n\nReasoning:\n- May had the most, 1720 [S1].", {"S1": SWIMS}
        )
        == []
    )
    assert check_verdicts("The deadline is the latest, 5 December [S1].", {"S1": LECTURE}) == []


REPORT = (
    "Financial highlights\nRevenue grew by 8.4 percent in 2025, from 64.4 million euros in "
    "2024 to 69.8 million\neuros in 2025. Operating margin improved.\n"
    "Revenue by country, 2025 (million euros):\nFrance: 41.2\nBelgium: 12.7\nGermany: 9.8\n"
)


def test_totals_and_years_are_not_rivals():
    claim = "France is the biggest market, with 41.2 million euros in 2025 [S1]."
    assert check_verdicts(claim, {"S1": REPORT}) == []
    assert check_verdicts("Belgium is the biggest, 12.7 [S1].", {"S1": REPORT})[0].better == "41.2"
    total = "Sales by region: North 30 units, South 20 units, total 50 units."
    assert check_verdicts("North sold the most, 30 units [S1].", {"S1": total}) == []


def test_a_value_that_looks_like_a_year_is_still_checked():
    claim = "June had the most swims with 1905, which was 665 more than January's 1240 [S1]."
    assert check_verdicts(claim, {"S1": SWIMS}) == []


def test_the_same_label_in_another_period_is_not_a_rival():
    two_years = "Revenue 2024: France: 39.0 Belgium: 11.9 Revenue 2025: France: 41.2 Belgium: 12.7"
    claim = "France had the highest revenue in 2024, 39.0 million euros [S1]."
    assert check_verdicts(claim, {"S1": two_years}) == []
    wrong = "Belgium had the highest revenue in 2024, 11.9 million euros [S1]."
    assert check_verdicts(wrong, {"S1": two_years})  # a different country is a rival


# The check inside the answer flow: one retry, then the answer is kept either way.
def _ask(replies, verdict_check=True):
    from dataclasses import replace
    from uuid import uuid4

    from app.core.config import Settings
    from app.retrieval.settings import RetrievalSettings
    from app.schemas.chat import build_trace
    from app.services.chat_service import answer_question
    from tests.fakes import FakeLLM, InMemoryDocumentRepository, KeywordEmbedder
    from tests.unit.test_retrieval import ready_document

    repo, embedder, owner = InMemoryDocumentRepository(), KeywordEmbedder(), uuid4()
    doc = ready_document(repo, owner, [SWIMS], filename="pool.pdf")
    llm = FakeLLM(lambda messages: replies[min(len(llm.calls), len(replies)) - 1])
    settings = Settings(database_url="postgresql://u:p@127.0.0.1:5432/x")
    result = answer_question(
        repository=repo,
        embedder=embedder,
        llm=llm,
        owner_id=owner,
        document_ids=[doc.id],
        question="Which month had the most swims?",
        retrieval_settings=RetrievalSettings(top_k=1, corrective="off"),
        options=replace(settings.generation, verdict_check=verdict_check),
        followup="context",
    )
    return result, llm, build_trace(result)


WRONG = "May had the most swims, with 1720 [S1]."
RIGHT = "June had the most swims, with 1905 [S1]."


def test_a_wrong_verdict_is_retried_once_and_the_fix_kept():
    result, llm, trace = _ask([WRONG, RIGHT])
    assert len(llm.calls) == 2 and "1905" in llm.calls[1][-1]["content"]
    assert result.answer.startswith("June") and result.verdict_retried
    assert result.verdict_problems == ()
    assert trace is None or trace.checks.retry == "verdict"


def test_a_verdict_still_wrong_is_kept_and_flagged():
    result, llm, trace = _ask([WRONG, WRONG])
    assert len(llm.calls) == 2 and not result.abstained
    assert result.verdict_problems and "1905" in result.verdict_problems[0]
    assert trace is None or trace.checks.verdict_problems


def test_no_retry_when_off_or_right():
    result, llm, _ = _ask([WRONG], verdict_check=False)
    assert len(llm.calls) == 1 and not result.verdict_retried
    result, llm, _ = _ask([RIGHT])
    assert len(llm.calls) == 1 and not result.verdict_retried

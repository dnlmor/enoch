from uuid import uuid4

import pytest

from app.db.documents import ChunkHit
from app.generation.citations import validate_answer
from app.generation.prompts import ABSTENTION_MESSAGE, Source

FIGURES = "0.95, 0.78, 2.2, 5 December 2026, 18 June 2026"


def sources(n=3):
    return [
        # The figures that answers in these tests quote, so the number check passes.
        Source(
            f"S{i}",
            ChunkHit(uuid4(), uuid4(), "doc.pdf", i, [i], f"text {i}: {FIGURES}", 0.2),
        )
        for i in range(1, n + 1)
    ]


def test_valid_citations_are_kept_in_order_of_first_use():
    result = validate_answer("Plants use light [S2]. Animals do not [S1][S2].", sources())
    assert not result.abstained
    assert [s.source_id for s in result.cited] == ["S2", "S1"]
    assert result.text == "Plants use light [S2]. Animals do not [S1][S2]."


def test_grouped_and_lowercase_markers_are_normalised():
    result = validate_answer("Both agree [s1, S3].", sources())
    assert result.text == "Both agree [S1][S3]."
    assert [s.source_id for s in result.cited] == ["S1", "S3"]


def test_invented_source_id_withholds_the_whole_answer():
    result = validate_answer("True fact [S1]. Invented fact [S9].", sources())
    assert result.abstained and result.reason == "invalid_citation"
    assert result.text == ABSTENTION_MESSAGE and result.cited == []


def test_answer_without_any_citation_is_withheld():
    result = validate_answer("A fluent answer with no sources at all.", sources())
    assert (result.abstained, result.reason) == (True, "uncited_answer")


@pytest.mark.parametrize(
    "reply",
    [
        ABSTENTION_MESSAGE,
        "I couldn’t find this in the selected documents.",
        "i couldn't find this in the selected documents",
    ],
)
def test_model_abstention_is_recognised(reply):
    result = validate_answer(reply, sources())
    assert (result.abstained, result.reason) == (True, "model_abstained")


def test_empty_output_is_an_abstention():
    assert validate_answer("   ", sources()).reason == "empty_answer"


def test_requested_partial_format_is_split_into_answer_and_not_covered():
    raw = "Latin America grew fastest [S1].\nNot covered by the documents: US CD sales in 2026."
    result = validate_answer(raw, sources())
    assert not result.abstained and result.partial
    assert result.text == "Latin America grew fastest [S1]."
    assert result.not_covered == "US CD sales in 2026."


def test_inline_abstention_sentence_becomes_a_partial_answer():
    raw = (
        "Part one is X [S1].\n\n"
        "I couldn't find this in the selected documents.\n\n"
        "Part three is Z [S2]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.partial
    assert "couldn't find" not in result.text
    assert result.text == "Part one is X [S1].\n\nPart three is Z [S2]."


def test_partial_text_without_any_citation_collapses_to_full_abstention():
    raw = "I couldn't find X.\nNot covered by the documents: X and Y."
    result = validate_answer(raw, sources())
    assert result.abstained and not result.partial
    assert result.text == ABSTENTION_MESSAGE


def test_citation_only_inside_the_not_covered_line_does_not_count():
    raw = "Some claim.\nNot covered by the documents: details in [S2]."
    result = validate_answer(raw, sources())
    assert result.abstained


def test_invalid_citation_in_the_not_covered_line_still_withholds():
    raw = "Valid claim [S1].\nNot covered by the documents: see [S9]."
    assert validate_answer(raw, sources()).reason == "invalid_citation"


def test_full_answer_is_not_partial():
    result = validate_answer("Complete answer [S1].", sources())
    assert (result.partial, result.not_covered) == (False, None)


def test_not_covered_note_in_the_middle_of_a_line_is_recognised():
    # lec-10 in the 7b benchmark run.
    raw = (
        "The group project deadline is 5 December 2026 [S1]. The number of students in "
        "each group is not specified in the provided sources. Not covered by the "
        "documents: how many students are in each group."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.partial
    assert result.text == "The group project deadline is 5 December 2026 [S1]."
    assert result.not_covered == "how many students are in each group."


@pytest.mark.parametrize("note", ["", "None", "none.", "N/A", "Nothing", "All parts are covered."])
def test_an_empty_not_covered_note_is_not_partial(note):
    # rg-02 in the 7b benchmark run: a complete answer flagged "partly answered".
    answer = "Faithfulness: 0.95 [S1]; answer relevance: 0.78 [S1]."
    raw = f"{answer}\nNot covered by the documents: {note}"
    result = validate_answer(raw, sources())
    assert not result.partial and result.not_covered is None
    assert result.text == answer


@pytest.mark.parametrize(
    "gap",
    [
        "The chair of the board is not mentioned in the sources.",
        "The sources do not specify how long the experiments took.",
        "The run time was not reported in the documents.",
    ],
)
def test_uncited_gap_sentence_marks_a_partial_answer(gap):
    result = validate_answer(f"The AGM is on 18 June 2026 [S1]. {gap}", sources())
    assert result.partial
    assert result.text == "The AGM is on 18 June 2026 [S1]."
    assert result.not_covered == gap


def test_cited_sentence_mentioning_what_sources_do_not_say_is_kept():
    raw = "The report does not give a date, but the AGM is held in Lyon [S1]."
    result = validate_answer(raw, sources())
    assert not result.partial and result.text == raw


def test_gap_sentence_with_decimals_is_removed_whole():
    raw = "GOVERN 2.2 covers training [S1]. GOVERN 2.4 is not described in the sources."
    result = validate_answer(raw, sources())
    assert result.text == "GOVERN 2.2 covers training [S1]."
    assert result.not_covered == "GOVERN 2.4 is not described in the sources."


def numbered_sources():
    texts = ["Revenue by country, 2025: France 41.2, Belgium 12.7.", "Total revenue 69.8."]
    return [
        Source(f"S{i}", ChunkHit(uuid4(), uuid4(), "report.pdf", i, [i], t, 0.2))
        for i, t in enumerate(texts, start=1)
    ]


def test_reasoning_section_is_kept_with_a_standard_heading():
    raw = (
        "France earned 41.2 million euros [S1].\n\n**Reasoning:**\n"
        "France made up {{calc: 41.2 / 69.8 * 100}} percent of revenue [S1][S2]."
    )
    result = validate_answer(raw, numbered_sources())
    assert not result.abstained and result.reasoning and result.calculations == 1
    assert result.text == (
        "France earned 41.2 million euros [S1].\n\nReasoning:\n"
        "France made up 41.2 / 69.8 × 100 = 59.03 percent of revenue [S1][S2]."
    )


def test_uncited_reasoning_is_removed_but_the_cited_answer_stays():
    raw = "France earned 41.2 million euros [S1].\nReasoning:\nCoffee is popular in France."
    result = validate_answer(raw, numbered_sources())
    assert not result.abstained and result.dropped_reasoning and not result.reasoning
    assert result.text == "France earned 41.2 million euros [S1]."


def test_reasoning_keeps_the_not_covered_note_last():
    raw = (
        "Revenue was 69.8 million euros [S2].\nReasoning:\nFrance led it [S1].\n"
        "Not covered by the documents: the exchange rate to US dollars."
    )
    result = validate_answer(raw, numbered_sources())
    assert result.partial and result.reasoning
    assert result.not_covered == "the exchange rate to US dollars."
    assert result.text.endswith("Reasoning:\nFrance led it [S1].")


def test_a_calculation_with_an_outside_number_withholds_the_answer():
    raw = "In dollars: {{calc: 69.8 * 1.17}} million [S2]."
    result = validate_answer(raw, numbered_sources())
    assert (result.abstained, result.reason) == (True, "ungrounded_number")


def test_numbers_from_the_question_may_be_used():
    raw = "With 8 percent growth: {{calc: 69.8 * 1.08}} million euros [S2]."
    result = validate_answer(raw, numbered_sources(), question="If it grows by 8 percent?")
    assert result.text == "With 8 percent growth: 69.8 × 1.08 = 75.38 million euros [S2]."


def test_wrong_hand_written_arithmetic_withholds_the_answer():
    raw = "Together they earned 41.2 + 12.7 = 55.9 million euros [S1]."
    result = validate_answer(raw, numbered_sources())
    assert (result.abstained, result.reason) == (True, "wrong_calculation")


def test_reasoning_heading_followed_by_text_on_the_same_line():
    raw = "Reasoning: France led with 41.2 million euros [S1]."
    result = validate_answer(raw, numbered_sources())
    assert result.reasoning
    assert result.text == "Reasoning:\nFrance led with 41.2 million euros [S1]."


def test_a_note_about_things_the_question_never_asked_is_ignored():
    raw = (
        "Revenue was 69.8 million euros [S2].\n"
        "Not covered by the documents: The question does not ask for revenue in other "
        "currencies, and the documents do not discuss the shape of the company."
    )
    result = validate_answer(raw, numbered_sources())
    assert not result.partial and result.not_covered is None
    assert result.text == "Revenue was 69.8 million euros [S2]."


def test_a_failed_check_names_the_problem():
    result = validate_answer("Sum: 41.2 + 12.7 = 55.9 [S1].", numbered_sources())
    assert result.detail == "the calculation '41.2 + 12.7 = 55.9' is wrong"


@pytest.mark.parametrize(
    "note",
    [
        "None. The question is fully answered by the provided sources.",
        "None of the parts of the question were left unanswered.",
        "None of the parts of the question are missing. All requested information is present.",
        "N/A - everything asked is covered.",
        "The breakdown per country is not provided. However, the question only asks for the "
        "total, which is covered.",
    ],
)
def test_notes_saying_nothing_is_missing_do_not_make_a_full_answer_partial(note):
    raw = f"Revenue was 69.8 million euros [S2].\nNot covered by the documents: {note}"
    result = validate_answer(raw, numbered_sources())
    assert not result.partial and result.not_covered is None


@pytest.mark.parametrize(
    "note",
    [
        "None of the sources give the exchange rate to US dollars.",
        "The exchange rate is not covered.",
        "Nothing about net profit.",
    ],
)
def test_real_gaps_stay_partial(note):
    raw = f"Revenue was 69.8 million euros [S2].\nNot covered by the documents: {note}"
    assert validate_answer(raw, numbered_sources()).partial


def test_a_number_from_nowhere_withholds_the_answer():
    # rs-11 in the 2026-12-14 run: the working said 28.6, the answer said 28.5.
    raw = "Without France it was 28.5 million euros [S1]. 69.8 - 41.2 = 28.6 [S1][S2]."
    result = validate_answer(raw, numbered_sources())
    assert (result.abstained, result.reason) == (True, "ungrounded_number")
    assert "28.5" in result.detail


def test_numbers_from_sources_question_and_shown_calculations_pass():
    raw = (
        "France made up 41.2 / 69.8 = 0.59 of revenue, about 59 percent [S1][S2]. "
        "With 10 percent growth it would earn 69.8 × 1.1 = 76.78 million [S2]."
    )
    result = validate_answer(raw, numbered_sources(), question="And with 10 percent growth?")
    assert not result.abstained, result.detail


@pytest.mark.parametrize("verb", ["can", "must", "needs to"])
def test_a_note_saying_the_figure_can_be_calculated_is_not_a_gap(verb):
    raw = (
        "France made up 41.2 / 69.8 = 0.59 of revenue [S1][S2].\n"
        f"Not covered by the documents: The exact share is not stated; it {verb} be "
        "calculated from the figures."
    )
    assert not validate_answer(raw, numbered_sources()).partial


def test_last_attempt_drops_only_sentences_with_unsupported_numbers():
    # rs-11: the headline said 28.5, the working (kept) says 28.6.
    raw = (
        "Without France it would have been 28.5 million euros [S1].\n\n"
        "Reasoning:\n- Total revenue was 69.8 and France 41.2 million euros [S1][S2].\n"
        "- 69.8 - 41.2 = 28.6 million euros [S1][S2]."
    )
    assert validate_answer(raw, numbered_sources()).abstained
    result = validate_answer(raw, numbered_sources(), drop_unsupported=True)
    assert not result.abstained and result.dropped_sentences == 1
    assert "28.5" not in result.text and "69.8 - 41.2 = 28.6" in result.text


def test_last_attempt_drops_a_wrong_equation():
    raw = "France earned 41.2 million [S1]. Together: 41.2 + 12.7 = 55.9 million [S1]."
    result = validate_answer(raw, numbered_sources(), drop_unsupported=True)
    assert not result.abstained and result.dropped_sentences == 1
    assert result.text == "France earned 41.2 million [S1]."


def test_last_attempt_withholds_when_nothing_cited_remains():
    raw = "It would have been 28.5 million euros [S1]."
    result = validate_answer(raw, numbered_sources(), drop_unsupported=True)
    assert (result.abstained, result.reason) == (True, "ungrounded_number")


def test_a_not_covered_heading_with_a_list_below_takes_the_list():
    # rs-07: the missing items were written as bullets under the heading.
    raw = (
        "Revenue was 69.8 million euros [S2].\n\n"
        "Not covered by the documents:\n- the exchange rate\n- the 2026 forecast"
    )
    result = validate_answer(raw, numbered_sources())
    assert result.partial and result.not_covered == "the exchange rate; the 2026 forecast"
    assert result.text == "Revenue was 69.8 million euros [S2]."


def test_last_attempt_drops_a_sentence_with_a_copied_calc_placeholder():
    # rs-11 (8a): after the retry note, the model copied "{{calc: ...}}" literally.
    raw = (
        "Without France it would have been {{calc: ...}} million euros [S1].\n\n"
        "Reasoning:\n- 69.8 - 41.2 = 28.6 million euros [S1][S2]."
    )
    first = validate_answer(raw, numbered_sources())
    assert (first.abstained, first.reason) == (True, "invalid_calculation")
    result = validate_answer(raw, numbered_sources(), drop_unsupported=True)
    assert not result.abstained and result.dropped_sentences == 1
    assert "calc" not in result.text and "69.8 - 41.2 = 28.6" in result.text


def test_last_attempt_still_withholds_when_only_a_bad_calculation_is_cited():
    raw = "It would have been {{calc: ...}} million euros [S1]."
    result = validate_answer(raw, numbered_sources(), drop_unsupported=True)
    assert (result.abstained, result.reason) == (True, "invalid_calculation")


def test_a_cited_sentence_saying_only_what_the_documents_lack_is_a_refusal():
    # fu-08 with qwen3.5:9b: a correct refusal, worded with citations.
    raw = (
        "The provided documents do not state whether the MKT-512 final exam is open book "
        "or closed book [S1][S2]."
    )
    result = validate_answer(raw, sources())
    assert (result.abstained, result.reason) == (True, "model_abstained")


@pytest.mark.parametrize(
    "raw",
    [
        # what the documents do say comes with the gap: an answer, not a refusal
        "The documents do not name the organisations, but they mention three workshops [S2].",
        "The report only states that there were three workshops [S2]. The documents do not "
        "name the organisations [S2].",
        "The final exam is a written exam [S1]. The documents do not state whether it is "
        "open book [S1].",
    ],
)
def test_a_gap_next_to_a_real_fact_is_still_an_answer(raw):
    assert not validate_answer(raw, sources()).abstained


# jd-10 (2026-12-21): the model refused inside a reasoning section, with no direct answer.
JD10 = (
    "Reasoning:\n"
    "- The provided sources list individual swimmer results, medal counts by club, and "
    "meet records [S1][S2][S3].\n"
    "- No source mentions coaches, coaching staff, or any performance metrics attributed "
    "to a coach.\n"
    '- Therefore, there is no factual basis in the documents to determine who the "best '
    'coach" was.'
)


def test_reasoning_only_that_concludes_no_basis_is_a_refusal():
    result = validate_answer(JD10, sources())
    assert result.abstained and result.reason == "model_abstained"
    assert "no basis" in result.detail


def test_a_reasoning_only_refusal_with_a_gap_sentence_last_is_a_refusal_too():
    raw = (
        "Reasoning:\n- The sources list the meet results [S1].\n"
        "- The sources do not mention any coach."
    )
    assert validate_answer(raw, sources()).abstained


def test_reasoning_only_that_builds_an_answer_is_kept_and_recorded():
    # The edge case: no direct answer, but the reasoning answers from the passages.
    raw = (
        "Reasoning:\n- Ruiz won two events and Sato one [S1].\n"
        "- So Ruiz won more events than anyone else [S1]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.no_direct_answer


def test_a_last_point_that_contrasts_is_not_a_refusal():
    raw = (
        "Reasoning:\n- Ruiz won two events [S1].\n"
        "- No source mentions coaches, but the medal table ranks the clubs [S2]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.no_direct_answer


def test_an_answer_with_a_direct_part_is_unchanged():
    raw = (
        "Nobody can be named from these results [S1].\n\nReasoning:\n"
        "- There is no factual basis in the documents to rank coaches [S1]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and not result.no_direct_answer


def test_the_refusal_line_before_a_no_basis_reasoning_is_a_refusal():
    # jd-10 in run refusal-fix: the refusal line, then reasoning concluding no basis.
    raw = "I couldn't find this in the selected documents.\n\n" + JD10
    result = validate_answer(raw, sources())
    assert result.abstained and result.reason == "model_abstained"


def test_the_refusal_line_before_reasoning_that_answers_is_not_a_refusal():
    raw = (
        "I couldn't find this in the selected documents.\n\nReasoning:\n"
        "- Ruiz won two events and Sato one [S1].\n- So Ruiz won the most events [S1]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.no_direct_answer


def test_a_cited_sentence_saying_a_part_is_not_stated_marks_the_answer_partial():
    # ni-18 (2026-12-24): the gap was said inline, with a citation for what was found.
    raw = (
        "The four Core functions are GOVERN, MAP, MEASURE and MANAGE [S1]. The documents "
        "do not state how many organisations contributed; they only mention workshops [S2]."
    )
    result = validate_answer(raw, sources())
    assert not result.abstained and result.partial
    assert result.not_covered == "The documents do not state how many organisations contributed"
    assert "they only mention workshops [S2]" in result.text  # the cited part stays


def test_a_gap_in_the_reasoning_section_does_not_mark_the_answer_partial():
    raw = (
        "Harbour Swim won the most gold medals [S1].\n\nReasoning:\n"
        "- The documents do not state an MVP, so medals are used [S2]."
    )
    assert not validate_answer(raw, sources()).partial

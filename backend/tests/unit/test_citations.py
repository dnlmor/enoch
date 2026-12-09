from uuid import uuid4

import pytest

from app.db.documents import ChunkHit
from app.generation.citations import validate_answer
from app.generation.prompts import ABSTENTION_MESSAGE, Source


def sources(n=3):
    return [
        Source(f"S{i}", ChunkHit(uuid4(), uuid4(), "doc.pdf", i, [i], f"text {i}", 0.2))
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

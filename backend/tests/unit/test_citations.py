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

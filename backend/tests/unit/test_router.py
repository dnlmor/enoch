"""Question routing: lookup, judgement or brainstorm. A misrouted question gets the
wrong instruction, so the router is measured on its own labelled set."""

import json
from pathlib import Path

import pytest

from app.evaluation.dataset import load_benchmark
from app.generation.prompts import (
    BRAINSTORM_HINT,
    JUDGEMENT_HINT,
    build_messages,
    route_question,
)

BENCHMARK = Path(__file__).resolve().parents[3] / "data" / "evaluation" / "benchmark.json"

# Questions outside the benchmark: Daniel's own tests and phrasings that are easy to
# misroute (a judgement word used in another sense, ideas asked without "suggest").
EXTRA = [
    ("Who is the fastest swimmer in the world?", "judgement"),
    ("Who was the MVP during the Paris Olympics?", "judgement"),
    ("Which country won the most gold medals?", "lookup"),
    ("What is the most common cause of injury listed?", "lookup"),
    ("Which method works best according to the study?", "judgement"),
    ("What are the pros and cons of a second roastery?", "brainstorm"),
    ("Give me ideas for the next marketing campaign.", "brainstorm"),
    ("What are some ways the club could attract new swimmers?", "brainstorm"),
    ("Recommend how Northwind should enter Portugal.", "brainstorm"),
    ("Suggest the best ways to improve my 100 m time.", "brainstorm"),
    ("What are the strengths and weaknesses of the Ragas approach?", "brainstorm"),
    ("Give arguments against raising prices.", "brainstorm"),
    ("Which function do most users start with?", "lookup"),
    ("What does the lecture say about most consumers?", "lookup"),
    ("How many medals did Harbour Swim win?", "lookup"),
    ("What is the highest revenue country?", "judgement"),
    ("When is the final exam?", "lookup"),
    ("What is the test of interest in the report?", "lookup"),
]


def _benchmark_cases() -> list[tuple[str, str, int, str]]:
    return [
        (i.id, i.question, len(i.documents), i.expected_mode)
        for i in load_benchmark(BENCHMARK).items
    ]


@pytest.mark.parametrize(("item_id", "question", "documents", "expected"), _benchmark_cases())
def test_benchmark_questions_are_routed_as_labelled(item_id, question, documents, expected):
    assert route_question(question, documents) == expected, item_id


@pytest.mark.parametrize(("question", "expected"), EXTRA)
def test_extra_questions_are_routed_as_labelled(question, expected):
    assert route_question(question) == expected


# Questions about several selected documents as a set (two or more selected), and
# questions asking for every item. With one document, "compare" words are not a set.
MULTI = [
    ("What do these documents say about the Bean Club?", 2, "compare"),
    ("Compare the two reports on revenue.", 2, "compare"),
    ("How do both papers define faithfulness?", 2, "compare"),
    ("What does each document say about pricing?", 3, "compare"),
    ("What do my files have in common?", 2, "compare"),
    ("How do these two documents approach evaluation?", 2, "compare"),
    ("Which of the selected documents mentions Lyon?", 3, "compare"),
    ("What does the report say about both markets?", 1, "lookup"),
    ("When is the final exam?", 2, "lookup"),
    ("List all the risks the board identifies.", 1, "broad"),
    ("For each characteristic, give one point.", 1, "broad"),
    ("Name every campaign Northwind ran.", 1, "broad"),
    ("What are all the stages of the decision process?", 1, "broad"),
    ("Which club was the most successful in every event?", 1, "judgement"),
]


@pytest.mark.parametrize(("question", "documents", "expected"), MULTI)
def test_multi_document_and_broad_questions_are_routed(question, documents, expected):
    assert route_question(question, documents) == expected


def test_each_mode_gets_only_its_own_instruction():
    lookup = build_messages("When is the final exam?", [])[1]["content"]
    assert JUDGEMENT_HINT not in lookup and BRAINSTORM_HINT not in lookup
    judge = build_messages("Who is the fastest swimmer?", [])[1]["content"]
    assert JUDGEMENT_HINT in judge and BRAINSTORM_HINT not in judge
    ideas = build_messages("Suggest ways to grow the Bean Club.", [])[1]["content"]
    assert BRAINSTORM_HINT in ideas and JUDGEMENT_HINT not in ideas


def test_benchmark_labels_are_valid():
    raw = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    for entry in raw["items"]:
        modes = (None, "lookup", "judgement", "brainstorm", "compare", "broad")
        assert entry.get("mode") in modes, entry["id"]

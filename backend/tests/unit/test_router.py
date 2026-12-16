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


def _benchmark_cases() -> list[tuple[str, str, str]]:
    return [(i.id, i.question, i.expected_mode) for i in load_benchmark(BENCHMARK).items]


@pytest.mark.parametrize(("item_id", "question", "expected"), _benchmark_cases())
def test_benchmark_questions_are_routed_as_labelled(item_id, question, expected):
    assert route_question(question) == expected, item_id


@pytest.mark.parametrize(("question", "expected"), EXTRA)
def test_extra_questions_are_routed_as_labelled(question, expected):
    assert route_question(question) == expected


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
        assert entry.get("mode") in (None, "lookup", "judgement", "brainstorm"), entry["id"]

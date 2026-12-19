"""Loads and validates the benchmark file (data/evaluation/benchmark.json).

Page numbers are physical PDF pages, counted from 1 like Enoch's citations, not the
numbers printed in the document (front matter often uses roman numerals).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from app.evaluation.metrics import Evidence
from app.generation.followup import Turn

Expect = Literal["answer", "partial", "abstain"]

ITEM_TYPES = {
    "lookup",  # one fact on one page
    "numeric",  # a figure, possibly from a table
    "definition",
    "list",  # every item of a list must be named
    "multi_part",  # several facts, usually from different places
    "cross_page",  # evidence spans a page break
    "temporal_trap",  # a similar figure for another year must not be used
    "cross_document",  # needs more than one document
    "multi_document",  # about several selected documents as a set, none named (8c)
    "broad",  # asks for every item or an overview; more passages than usual (8c)
    "unanswerable",  # not in the documents: must abstain
    "partial",  # part answerable, part not
    "follow_up",  # a vague question that only makes sense after earlier turns
    "reasoning",  # needs a calculation, comparison, hypothetical or argument from facts
    "judgement",  # "best", "fastest", "most important": pick a measure from the facts
}


class BenchmarkError(ValueError):
    pass


@dataclass(frozen=True)
class DocumentSpec:
    key: str
    file: str
    title: str
    source: str
    licence: str


@dataclass(frozen=True)
class Item:
    id: str
    question: str
    documents: tuple[str, ...]
    type: str
    expect: Expect
    evidence: tuple[Evidence, ...] = ()
    facts: tuple[tuple[str, ...], ...] = ()
    forbidden: tuple[str, ...] = ()
    notes: str = ""
    status: str = "draft"  # "draft" until Daniel has reviewed it, then "reviewed"
    history: tuple[Turn, ...] = ()  # earlier turns, oldest first (follow_up items)
    # Other outcomes that also count as correct, e.g. a reasoned partial answer where a
    # refusal is expected (net profit can't be given, operating profit can be estimated).
    also_accept: tuple[Expect, ...] = ()
    # How the router should classify the question (lookup, judgement, brainstorm); when
    # absent, judgement items expect "judgement" and every other item "lookup".
    mode: str | None = None
    # Ask for the "Beyond your documents" section too (8d); the grounded part is scored
    # as usual, the section is recorded and checked for source markers.
    general_knowledge: bool = False
    # The answer is only in a slide picture: it exists only after the model describes it
    # at ingestion (9b-2), so the answer-key check on parsed text skips it.
    from_picture: bool = False

    @property
    def accepted(self) -> tuple[str, ...]:
        return (self.expect, *self.also_accept)

    @property
    def expected_mode(self) -> str:
        defaults = {"judgement": "judgement", "multi_document": "compare", "broad": "broad"}
        return self.mode or defaults.get(self.type, "lookup")


@dataclass(frozen=True)
class Benchmark:
    version: int
    documents: dict[str, DocumentSpec]
    items: list[Item] = field(default_factory=list)


def load_benchmark(path: Path) -> Benchmark:
    raw = json.loads(path.read_text(encoding="utf-8"))
    documents = {
        key: DocumentSpec(key=key, **spec) for key, spec in raw.get("documents", {}).items()
    }
    items = [_item(entry) for entry in raw.get("items", [])]
    benchmark = Benchmark(version=raw.get("version", 1), documents=documents, items=items)
    validate(benchmark)
    return benchmark


def _item(entry: dict) -> Item:
    try:
        return Item(
            id=entry["id"],
            question=entry["question"],
            documents=tuple(entry["documents"]),
            type=entry["type"],
            expect=entry["expect"],
            evidence=tuple(
                Evidence(document=e["document"], pages=tuple(e["pages"]))
                for e in entry.get("evidence", [])
            ),
            facts=tuple(tuple(f) if isinstance(f, list) else (f,) for f in entry.get("facts", [])),
            forbidden=tuple(entry.get("forbidden", [])),
            notes=entry.get("notes", ""),
            status=entry.get("status", "draft"),
            history=tuple(Turn(h["question"], h["answer"]) for h in entry.get("history", [])),
            also_accept=tuple(entry.get("also_accept", [])),
            mode=entry.get("mode"),
            general_knowledge=bool(entry.get("general_knowledge", False)),
            from_picture=bool(entry.get("from_picture", False)),
        )
    except KeyError as exc:
        raise BenchmarkError(f"Item {entry.get('id', '?')} is missing field {exc}") from exc


def validate(benchmark: Benchmark) -> None:
    seen: set[str] = set()
    for item in benchmark.items:
        where = f"Item {item.id}"
        if item.id in seen:
            raise BenchmarkError(f"{where}: duplicate id")
        seen.add(item.id)
        if item.type not in ITEM_TYPES:
            raise BenchmarkError(f"{where}: unknown type {item.type!r}")
        if item.expect not in ("answer", "partial", "abstain"):
            raise BenchmarkError(f"{where}: expect must be answer, partial or abstain")
        if any(o not in ("answer", "partial", "abstain") for o in item.also_accept):
            raise BenchmarkError(f"{where}: also_accept takes answer, partial or abstain")
        if not item.documents:
            raise BenchmarkError(f"{where}: no documents selected")
        unknown = [d for d in item.documents if d not in benchmark.documents]
        unknown += [e.document for e in item.evidence if e.document not in item.documents]
        if unknown:
            raise BenchmarkError(f"{where}: unknown or unselected document(s) {unknown}")
        if item.expect == "abstain":
            if item.evidence or item.facts:
                raise BenchmarkError(f"{where}: an abstention item has no evidence or facts")
        elif not item.evidence or not item.facts:
            raise BenchmarkError(f"{where}: answerable items need evidence and facts")
        if any(not e.pages or min(e.pages) < 1 for e in item.evidence):
            raise BenchmarkError(f"{where}: pages are physical PDF pages, counted from 1")
        if (item.type == "follow_up") != bool(item.history):
            raise BenchmarkError(f"{where}: follow_up items (and only they) have a history")
        if item.status not in ("draft", "reviewed"):
            raise BenchmarkError(f"{where}: status must be draft or reviewed")

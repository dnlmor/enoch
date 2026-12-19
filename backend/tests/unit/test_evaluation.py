"""Benchmark metrics, the benchmark file, and the synthetic documents' answer key."""

import json
import re
from pathlib import Path

import pytest

from app.evaluation.dataset import BenchmarkError, load_benchmark
from app.evaluation.metrics import (
    Evidence,
    Passage,
    anchor_evidence,
    citation_precision,
    contains,
    evidence_recall,
    fact_recall,
    forbidden_hits,
    normalise,
    percentile,
    reciprocal_rank,
)
from app.evaluation.synthetic import SYNTHETIC_DOCUMENTS
from app.ingestion.cleaner import clean_text
from app.ingestion.pdf_parser import parse_pdf
from app.ingestion.pptx_parser import parse_pptx

BENCHMARK = Path(__file__).resolve().parents[3] / "data" / "evaluation" / "benchmark.json"


# --- metrics -------------------------------------------------------------------------


def test_normalise_handles_case_thousands_separators_and_percent():
    assert normalise("Revenue: 214,000 members (8.4%)") == "revenue 214000 members 8.4 percent"


@pytest.mark.parametrize(
    ("text", "needle", "expected"),
    [
        ("margin was 7.3 percent", "7.3", True),
        ("margin was 7.3 percent", "7", False),  # no match inside a decimal
        ("Germany: 9.8.", "9.8", True),  # sentence-final full stop is fine
        ("a 20% discount", "20 percent", True),
        ("Post-Purchase Behaviour", "post-purchase behaviour", True),
        ("rents rise", "rent", False),  # whole words only
    ],
)
def test_contains_matches_whole_normalised_words(text, needle, expected):
    assert contains(text, needle) is expected


A = Evidence("doc", (3,))
B = Evidence("doc", (4,))


def test_evidence_recall_counts_each_group_once():
    passages = [Passage("doc", (3,)), Passage("doc", (2, 3)), Passage("other", (4,))]
    assert evidence_recall(passages, [A, B]) == 0.5
    assert evidence_recall(passages + [Passage("doc", (4, 5))], [A, B]) == 1.0
    assert evidence_recall([], [A]) == 0.0


def test_reciprocal_rank_uses_first_relevant_passage():
    ranked = [Passage("doc", (1,)), Passage("doc", (4,)), Passage("doc", (3,))]
    assert reciprocal_rank(ranked, [A, B]) == 0.5
    assert reciprocal_rank(ranked[:1], [A]) == 0.0


def test_strict_evidence_needs_the_fact_in_the_passage():
    pages = {3: "Ragas uses gpt-3.5-turbo-16k for all prompts."}
    strict = anchor_evidence(Evidence("doc", (3,)), [["gpt-3.5-turbo-16k"], ["absent"]], pages)
    assert strict.anchors == (("gpt-3.5-turbo-16k",),)  # only facts found on the page
    other_part_of_page = Passage("doc", (2, 3), "Faithfulness is defined as ...")
    with_answer = Passage("doc", (3,), "... evaluated using the gpt-3.5-turbo-16k model")
    assert evidence_recall([other_part_of_page], [strict]) == 0.0
    assert evidence_recall([other_part_of_page], [Evidence("doc", (3,))]) == 1.0
    assert evidence_recall([with_answer], [strict]) == 1.0


def test_line_end_hyphen_marker_is_joined_for_matching():
    assert contains("the mem\ufffe\nbership inference attack", "membership inference")


def test_citation_precision():
    assert citation_precision([], [A]) is None
    assert citation_precision([Passage("doc", (3,)), Passage("doc", (9,))], [A]) == 0.5


def test_fact_recall_accepts_any_spelling_and_forbidden_hits():
    answer = "It had 214,000 members and nine sold-out cafes."
    assert fact_recall(answer, [["214000"], ["9", "nine"], ["Bean Club"]]) == pytest.approx(2 / 3)
    assert forbidden_hits("Germany made 9.8 million", ["8.6", "9.8"]) == ["9.8"]


def test_percentile_nearest_rank():
    assert percentile([], 0.5) is None
    assert percentile([5, 1, 3], 0.5) == 3
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9) == 9


# --- benchmark file --------------------------------------------------------------------


def test_benchmark_file_is_valid():
    benchmark = load_benchmark(BENCHMARK)
    assert len(benchmark.items) >= 25
    assert any(i.expect == "abstain" for i in benchmark.items)
    assert any(i.expect == "partial" for i in benchmark.items)


def test_benchmark_validation_rejects_bad_items(tmp_path):
    raw = json.loads(BENCHMARK.read_text())
    first = raw["items"][0]
    raw["items"] = [dict(first, evidence=[{"document": "nope", "pages": [1]}])]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(raw))
    with pytest.raises(BenchmarkError, match="unknown or unselected"):
        load_benchmark(path)

    raw["items"] = [{**first, "expect": "abstain"}]
    path.write_text(json.dumps(raw))
    with pytest.raises(BenchmarkError, match="abstention item"):
        load_benchmark(path)


def test_synthetic_answer_key_matches_the_generated_pdfs():
    """Every expected fact must appear on the evidence pages the key claims."""
    benchmark = load_benchmark(BENCHMARK)
    pages = {}
    for key, spec in benchmark.documents.items():
        if spec.file in SYNTHETIC_DOCUMENTS:
            data = SYNTHETIC_DOCUMENTS[spec.file]()
            parsed = parse_pptx(data) if spec.file.endswith(".pptx") else parse_pdf(data)
            pages[key] = {p.page_number: clean_text(p.text) for p in parsed.pages}

    checked = 0
    for item in benchmark.items:
        if not item.evidence or any(e.document not in pages for e in item.evidence):
            continue
        evidence_text = " ".join(pages[e.document][n] for e in item.evidence for n in e.pages)
        if item.type == "reasoning" or item.from_picture:
            # Worked out (sums, shares), or only in a picture the model describes later.
            continue
        for fact in item.facts:
            assert any(contains(evidence_text, alt) for alt in fact), (item.id, fact)
        checked += 1
    assert checked >= 20


def test_real_document_answer_key_when_pdfs_are_present():
    """Same check for the public PDFs. Skipped when they are not downloaded (e.g. in CI)."""
    benchmark = load_benchmark(BENCHMARK)
    documents_dir = BENCHMARK.parent / "documents"
    real = {
        k: s
        for k, s in benchmark.documents.items()
        if s.file not in SYNTHETIC_DOCUMENTS and (documents_dir / s.file).exists()
    }
    if not real:
        pytest.skip("Public benchmark PDFs not downloaded (scripts/fetch_eval_docs.sh)")

    pages = {}
    for key, spec in real.items():
        parsed = parse_pdf((documents_dir / spec.file).read_bytes())
        # PDFium marks a word hyphenated at a line end with U+FFFE; join it for this check.
        pages[key] = {p.page_number: re.sub("￾\\s*", "", clean_text(p.text)) for p in parsed.pages}

    for item in benchmark.items:
        if not item.evidence or any(e.document not in pages for e in item.evidence):
            continue
        text = " ".join(pages[e.document][n] for e in item.evidence for n in e.pages)
        for fact in item.facts:
            assert any(contains(text, alt) for alt in fact), (item.id, fact)

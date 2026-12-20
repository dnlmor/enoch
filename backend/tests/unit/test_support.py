"""Claim-level support (Milestone 10, step 2): claim splitting and scorers, no model."""

import numpy as np

from app.generation.support import (
    Claim,
    NLIScorer,
    OverlapScorer,
    extract_claims,
    passage_sentences,
)


def test_claims_are_cited_sentences_without_markers():
    answer = (
        "Revenue was 12.7 million euros in Belgium [S1]. Germany added 9.8 million [S2][S1]. "
        "This is context without a marker."
    )
    assert extract_claims(answer) == [
        Claim("Revenue was 12.7 million euros in Belgium.", ("S1",)),
        Claim("Germany added 9.8 million.", ("S2", "S1")),
    ]


def test_list_lines_inherit_their_lead_in_and_grouped_markers_are_split():
    answer = (
        "According to the framework, the characteristics include:\n\n"
        "1. Valid and reliable [S1, S2]\n"
        "- **Safe**, secure and resilient [s3]\n"
    )
    assert extract_claims(answer) == [
        Claim(
            "According to the framework, the characteristics include: Valid and reliable",
            ("S1", "S2"),
        ),
        Claim(
            "According to the framework, the characteristics include: Safe, secure and resilient",
            ("S3",),
        ),
    ]


def test_the_reasoning_section_is_not_checked():
    answer = "The total is 22.5 million [S1].\n\nReasoning:\n- 12.7 + 9.8 = 22.5 [S1]."
    assert [c.text for c in extract_claims(answer)] == ["The total is 22.5 million."]


def test_overlap_counts_content_words_and_numbers():
    scorer = OverlapScorer()
    passage = "Belgium revenue reached 12.7 million euros in 2025."
    assert scorer.score("Belgium revenue was 12.7 million euros.", [passage]) == 1.0
    assert scorer.score("Germany revenue was 9.8 million euros.", [passage]) == 0.6
    assert scorer.score("Nothing.", []) == 0.0


def test_passage_sentences_skip_fragments():
    assert passage_sentences("Header\nThe first point is here. Second one follows too.") == [
        "The first point is here.",
        "Second one follows too.",
    ]


class FakeNLI:
    """Entailment logit = 5 if the premise contains the claim's last word, else -5."""

    def __init__(self):
        self.calls = []

    def predict(self, pairs, **_kwargs):
        self.calls.append(pairs)
        rows = []
        for premise, claim in pairs:
            entail = 5.0 if claim.split()[-1].strip(".") in premise else -5.0
            rows.append([0.0, entail, 0.0])
        return np.array(rows)


def scorer(premise="passage", combine="each"):
    s = NLIScorer("org/fake-nli", premise=premise, combine=combine)
    s._model, s._entail = FakeNLI(), 1  # skip loading a real model
    return s


def test_nli_takes_the_best_cited_passage_or_the_joined_passages():
    passages = ["Belgium grew fast this year.", "Germany grew slowly this year."]
    each = scorer()
    assert each.score("Germany grew slowly", passages) > 0.98
    assert len(each._model.calls[0]) == 2  # one pair per passage
    joined = scorer(combine="joined")
    joined.score("Germany grew slowly", passages)
    assert len(joined._model.calls[0]) == 1  # one pair, passages joined
    assert scorer().score("France shrank", passages) < 0.02
    assert scorer().score("anything", []) == 0.0


def test_nli_sentence_premises_score_each_sentence():
    s = scorer(premise="sentence")
    s.score("It shut down", ["The system can shut down. Operators monitor it closely."])
    assert len(s._model.calls[0]) == 2
    assert s.name == "nli:fake-nli:sentence:each"

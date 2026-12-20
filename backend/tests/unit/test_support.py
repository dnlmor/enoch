"""Claim-level support (Milestone 10, step 2): claim splitting and scorers, no model."""

import numpy as np

from app.generation.support import (
    Claim,
    MeanScorer,
    NLIScorer,
    OverlapScorer,
    check_claims,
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
    lead = "According to the framework, the characteristics include:"
    assert extract_claims(answer) == [
        Claim(f"{lead} Valid and reliable", ("S1", "S2"), lead),
        Claim(f"{lead} Safe, secure and resilient", ("S3",), lead),
    ]
    assert extract_claims(answer)[0].own_text == "Valid and reliable"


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
    assert passage_sentences("Header:\nThe first point is here. Second one follows too.") == [
        "The first point is here.",
        "Second one follows too.",
    ]


def test_passage_sentences_join_wrapped_lines_and_keep_decimals():
    passage = (
        "Meet results\nAbout 46 percent of cafe transactions in 2025 were made by\n"
        "Bean Club members. Ruiz swam 25.30 in the final.\n- Cup Return: launched in Lyon.\n"
        "- Student Pass: a 20 percent discount."
    )
    assert passage_sentences(passage) == [
        "Meet results About 46 percent of cafe transactions in 2025 were made by"
        " Bean Club members.",
        "Ruiz swam 25.30 in the final.",
        "- Cup Return: launched in Lyon.",
        "- Student Pass: a 20 percent discount.",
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


def test_sentence_premises_are_shortlisted_by_shared_words():
    s = scorer(premise="sentence")
    s._max_sentences = 2
    passage = "Cats sleep a lot. Revenue grew in Spain. Dogs bark loudly. Spain revenue rose fast."
    s.score("Spain revenue grew", [passage])
    premises = [premise for premise, _ in s._model.calls[0]]
    assert premises == ["Revenue grew in Spain.", "Spain revenue rose fast."]


def test_window_premise_joins_the_first_and_best_sentences_in_order():
    s = scorer(premise="window")
    s._max_sentences = 1
    passage = "Northwind annual report. Cats sleep a lot. The pass gives 20 percent off. Dogs bark."
    s.score("Northwind's pass gives 20 percent off", [passage])
    ((premise, _claim),) = s._model.calls[0]
    assert premise == "Northwind annual report. The pass gives 20 percent off."


def test_mean_scorer_averages_its_parts():
    combo = MeanScorer(OverlapScorer(), scorer(premise="window"))
    passage = "Northwind annual report. The pass gives 20 percent off."
    value = combo.score("The pass gives 20 percent off", [passage])
    assert 0.98 < value <= 1.0
    assert combo.name == "mean(overlap, nli:fake-nli:window:each)"


PASSAGES = {
    "S1": "Northwind annual report. The Student Pass gives a 20 percent discount to students.",
    "S2": "Riverside results. Elena Ruiz won the 50 m freestyle in 25.30 seconds.",
}


def test_check_claims_scores_sentences_and_marks_low_support():
    answer = (
        "The Student Pass gives students a 20 percent discount [S1]. "
        "Elena Ruiz won the 50 m freestyle [S1]."
    )
    first, second = check_claims(answer, PASSAGES, "lookup")
    assert first.score == 1.0 and not first.low
    assert second.low  # cited to the wrong passage
    assert second.skipped is None


def test_check_claims_skips_what_overlap_cannot_judge():
    answer = (
        "The race list:\n"
        "- Elena Ruiz won the 50 m freestyle [S2]\n"
        "The report does not mention a student discount for staff [S1]. "
        "She was 0.22 seconds faster than second place [S2]."
    )
    claims = check_claims(answer, PASSAGES, "lookup")
    assert [c.skipped for c in claims] == [None, "absence", "calculation"]
    assert claims[0].score == 1.0  # the list line is scored without its lead-in
    ideas = check_claims("Offer a bonus stamp for decaf [S1].", PASSAGES, "brainstorm")
    assert ideas[0].skipped == "idea" and ideas[0].score is None
    unknown = check_claims("Something [S9].", PASSAGES, "lookup")
    assert unknown[0].skipped == "unknown_source"


def test_a_lead_in_line_with_a_marker_is_a_heading():
    (claim,) = check_claims("The plan lists these risks: [S1]\n", PASSAGES, "lookup")
    assert claim.skipped == "heading"

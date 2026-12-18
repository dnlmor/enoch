"""The "Beyond your documents" section (8d): separate, unchecked, never cited, never
part of the grounded answer or of the history."""

from app.generation.general_knowledge import (
    GENERAL_SYSTEM_PROMPT,
    build_general_messages,
    clean_general,
)
from app.generation.prompts import ABSTENTION_MESSAGE


def test_source_markers_and_source_lines_are_removed():
    text, markers = clean_general(
        "The world record is 20.91 [S1]. It was set in 2009 [s2, S3].\nSources: Wikipedia"
    )
    assert markers == 2
    assert "[" not in text and "Sources" not in text
    assert text.startswith("The world record is 20.91.")


def test_an_empty_or_abstention_reply_gives_no_section():
    assert clean_general("   ")[0] is None
    assert clean_general(ABSTENTION_MESSAGE)[0] is None


def test_prompt_shows_the_documents_answer_and_only_the_earlier_question():
    messages = build_general_messages(
        "Is it open book?", "The slides do not say.", False, earlier_question="When is the exam?"
    )
    assert messages[0]["content"] == GENERAL_SYSTEM_PROMPT
    user = messages[1]["content"]
    assert "Earlier question in this conversation: When is the exam?" in user
    assert "The slides do not say." in user
    refused = build_general_messages("Q?", ABSTENTION_MESSAGE, True)[1]["content"]
    assert "do not answer this question" in refused and ABSTENTION_MESSAGE not in refused


def test_system_prompt_forbids_citations_and_claims_of_being_current():
    assert "[S1]" in GENERAL_SYSTEM_PROMPT and "out of date" in GENERAL_SYSTEM_PROMPT

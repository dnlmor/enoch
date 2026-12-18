"""Judgement questions in two steps: facts listed as JSON, checked against their
passage, then judged from the checked facts only."""

import json
from uuid import uuid4

import pytest

from app.db.documents import ChunkHit
from app.generation.judgement import (
    EXTRACT_SCHEMA,
    build_extract_messages,
    build_judge_messages,
    parse_facts,
    render_facts,
)
from app.generation.llm_client import GenerationOptions, OllamaClient
from app.generation.prompts import Source

MEET = [
    "Women's 50 m freestyle final: 1. Elena Ruiz (Riverside SC) 25.30; 2. Hana Sato 25.52.",
    "Women's 200 m IM final: 1. Elena Ruiz 2:15.60, meet record. "
    "Men's 50 m freestyle final: 1. Mateo Varga 22.41.",
]


def meet_sources():
    return [
        Source(f"S{i}", ChunkHit(uuid4(), uuid4(), "meet.pdf", i, [i], t, 0.2))
        for i, t in enumerate(MEET, start=1)
    ]


def reply(rows):
    return json.dumps({"facts": rows})


def test_supported_rows_are_kept_and_grouped_by_candidate():
    raw = reply(
        [
            {"candidate": "Elena Ruiz", "fact": "won the 50 m freestyle in 25.30", "source": "S1"},
            {"candidate": "Elena Ruiz", "fact": "won the 200 m IM in 2:15.60", "source": "[S2]"},
            {"candidate": "Mateo Varga", "fact": "won the 50 m freestyle in 22.41", "source": "S2"},
        ]
    )
    extracted = parse_facts(raw, meet_sources())
    assert extracted.parsed and extracted.dropped == 0 and len(extracted.facts) == 3
    table = render_facts(extracted.facts)
    assert table.startswith("Elena Ruiz (2):")
    assert "- won the 200 m IM in 2:15.60 [S2]" in table
    assert "Mateo Varga (1):" in table


def test_rows_their_passage_does_not_support_are_dropped():
    raw = reply(
        [
            # number not in the cited passage
            {"candidate": "Elena Ruiz", "fact": "won in 24.90", "source": "S1"},
            # candidate not named in the cited passage
            {"candidate": "Mateo Varga", "fact": "won the 50 m freestyle", "source": "S1"},
            # unknown source
            {"candidate": "Elena Ruiz", "fact": "won", "source": "S9"},
            # missing field
            {"candidate": "", "fact": "won", "source": "S1"},
            {"candidate": "Hana Sato", "fact": "second in 25.52", "source": "S1"},
        ]
    )
    extracted = parse_facts(raw, meet_sources())
    assert extracted.dropped == 4
    assert [f.candidate for f in extracted.facts] == ["Hana Sato"]


def test_unreadable_reply_gives_no_facts():
    extracted = parse_facts("Elena Ruiz is the MVP.", meet_sources())
    assert not extracted.parsed and extracted.facts == []


def test_json_inside_text_is_read_and_duplicates_removed():
    row = {"candidate": "Mateo Varga", "fact": "22.41 in the 50 m freestyle", "source": "S2"}
    extracted = parse_facts("Here you go: " + reply([row, row]) + " Done.", meet_sources())
    assert len(extracted.facts) == 1


def test_extract_and_judge_prompts():
    extract = build_extract_messages("Who was the MVP?", meet_sources())
    assert "You do not answer the question" in extract[0]["content"]
    assert "Elena Ruiz" in extract[1]["content"]
    facts = parse_facts(
        reply([{"candidate": "Elena Ruiz", "fact": "25.30", "source": "S1"}]), meet_sources()
    ).facts
    judge = build_judge_messages("Who was the MVP?", facts, history="Q: earlier")
    user = judge[1]["content"]
    assert "<facts>" in user and "<source" not in user
    assert user.startswith("Earlier in this conversation")


def test_ollama_receives_the_json_schema_as_format():
    import httpx2

    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx2.Response(200, json={"message": {"content": "{}"}})

    client = OllamaClient("http://ollama", "m", transport=httpx2.MockTransport(handler))
    client.chat([], GenerationOptions(response_format=EXTRACT_SCHEMA))
    assert seen["format"] == EXTRACT_SCHEMA
    seen.clear()
    client.chat([], GenerationOptions())
    assert "format" not in seen


def test_rows_before_a_token_limit_cut_are_kept():
    cut = (
        '{"facts": [{"candidate": "Mateo Varga", "fact": "won in 22.41", "source": "S2"}, '
        '{"candidate": "Elena Ruiz", "fact": "won in 25.30", "source": "S1"}, '
        '{"candidate": "Hana Sato", "fact": "second in 25'
    )
    extracted = parse_facts(cut, meet_sources())
    assert extracted.parsed
    assert [f.candidate for f in extracted.facts] == ["Mateo Varga", "Elena Ruiz"]


def test_judge_is_told_the_answer_is_not_stated_and_when_to_refuse():
    facts = parse_facts(
        reply([{"candidate": "Elena Ruiz", "fact": "25.30", "source": "S1"}]), meet_sources()
    ).facts
    user = build_judge_messages("Who was the MVP?", facts)[1]["content"]
    assert "do not state the answer" in user
    assert "none of the facts is about the kind of person or thing" in user


def test_think_is_sent_at_the_top_level_only_when_set():
    import httpx2

    seen = {}

    def handler(request):
        seen.clear()
        seen.update(json.loads(request.content))
        return httpx2.Response(200, json={"message": {"content": "ok"}})

    client = OllamaClient("http://ollama", "m", transport=httpx2.MockTransport(handler))
    client.chat([], GenerationOptions(think=False))
    assert seen["think"] is False and "think" not in seen["options"]
    client.chat([], GenerationOptions())
    assert "think" not in seen


@pytest.mark.parametrize(
    ("value", "expected"), [("false", False), ("true", True), ("null", None), ("", None)]
)
def test_ollama_think_setting(value, expected):
    from app.core.config import Settings

    settings = Settings(_env_file=None, database_url="postgresql://x/y", ollama_think=value)
    assert settings.generation.think is expected
    assert settings.generation.judgement_two_step is False

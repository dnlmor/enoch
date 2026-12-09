"""Follow-up questions and saved conversations through the API."""

from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.generation.followup import (
    REWRITE_SYSTEM_PROMPT,
    Turn,
    context_search_query,
    render_history,
    sanitize_rewrite,
)
from app.generation.llm_client import LLMUnavailableError
from app.main import app
from app.services.conversation_service import title_from
from tests.unit.test_chat_api import PAGES, ctx, upload  # noqa: F401  (fixture)

STANDALONE = "How do plant roots absorb water?"


def scripted(answer="Roots absorb water from the soil [S1]."):
    """Answers the rewrite prompt with STANDALONE and the answer prompt with `answer`."""

    def reply(messages):
        if messages[0]["content"] == REWRITE_SYSTEM_PROMPT:
            return STANDALONE
        return answer

    return reply


def chat(client, question, docs, conversation_id=None):
    body = {"question": question, "document_ids": docs}
    if conversation_id:
        body["conversation_id"] = conversation_id
    return client.post("/api/v1/chat", json=body)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("How do roots absorb water?", "How do roots absorb water?"),
        (
            'Rewritten question: "How do roots absorb water?"\nExtra line',
            "How do roots absorb water?",
        ),
        ("", "original?"),
        ("x" * 600, "original?"),
    ],
)
def test_sanitize_rewrite(raw, expected):
    assert sanitize_rewrite(raw, "original?") == expected


def test_history_is_context_without_old_citation_markers():
    history = [Turn("What do roots do?", "They absorb water [S1][S2].")]
    assert render_history(history) == "User: What do roots do?\nEnoch: They absorb water."
    assert context_search_query(history, "And leaves?") == "What do roots do? And leaves?"
    assert context_search_query([], "And leaves?") == "And leaves?"


def test_title_is_the_first_question_shortened():
    assert title_from("  What  do roots do? ") == "What do roots do?"
    long = "word " * 40
    assert title_from(long).endswith("…") and len(title_from(long)) <= 81


def test_first_question_creates_a_conversation_and_follow_up_is_rewritten(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.reply = scripted()
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"followup_mode": "rewrite"}
    )
    try:
        first = chat(client, "What do plants do with sunlight?", [doc]).json()
        follow = chat(client, "And what about the roots?", [doc], first["conversation_id"]).json()
    finally:
        del app.dependency_overrides[get_settings]
    conversation_id = first["conversation_id"]
    assert conversation_id and first["standalone_question"] is None
    assert follow["conversation_id"] == conversation_id
    assert follow["standalone_question"] == STANDALONE
    assert len(llm.calls) == 3  # first answer, then rewrite + answer
    rewrite_prompt = llm.calls[1][1]["content"]
    assert "What do plants do with sunlight?" in rewrite_prompt  # history was given
    answer_prompt = llm.calls[2][1]["content"]
    assert STANDALONE in answer_prompt and "Earlier in this conversation" not in answer_prompt

    detail = client.get(f"/api/v1/conversations/{conversation_id}").json()
    assert [m["question"] for m in detail["messages"]] == [
        "What do plants do with sunlight?",
        "And what about the roots?",
    ]
    assert detail["messages"][1]["standalone_question"] == STANDALONE
    assert detail["messages"][1]["citations"][0]["filename"] == "plants.pdf"
    assert detail["messages"][1]["document_ids"] == [doc]


def test_context_mode_is_the_default_shows_history_and_makes_no_extra_call(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.reply = scripted()
    first = chat(client, "What do plants do with sunlight?", [doc]).json()
    follow = chat(client, "And the roots?", [doc], first["conversation_id"]).json()

    assert follow["standalone_question"] is None
    assert len(llm.calls) == 2
    prompt = llm.calls[1][1]["content"]
    assert prompt.startswith("Earlier in this conversation")
    assert "User: What do plants do with sunlight?" in prompt
    assert "[S1]" not in prompt.split("<sources>")[0]  # old markers removed from history


def test_conversations_are_listed_and_deleted(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.reply = scripted()
    conversation_id = chat(client, "What do plants do with sunlight?", [doc]).json()[
        "conversation_id"
    ]

    listed = client.get("/api/v1/conversations").json()["conversations"]
    assert [(c["id"], c["title"], c["message_count"]) for c in listed] == [
        (conversation_id, "What do plants do with sunlight?", 1)
    ]
    assert client.delete(f"/api/v1/conversations/{conversation_id}").status_code == 204
    assert client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
    assert client.delete(f"/api/v1/conversations/{conversation_id}").status_code == 404


def test_unknown_conversation_is_not_found_and_nothing_is_saved(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.reply = scripted()
    response = chat(client, "Roots?", [doc], str(uuid4()))
    assert response.status_code == 404
    assert llm.calls == []
    assert client.get("/api/v1/conversations").json()["conversations"] == []


def test_failed_answer_creates_no_conversation(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.error = LLMUnavailableError("Ollama is not running")
    assert chat(client, "What do plants do with sunlight?", [doc]).status_code == 503
    assert client.get("/api/v1/conversations").json()["conversations"] == []

"""Conversations, messages and summaries against a real Postgres."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app.db.conversations import NewMessage, PostgresConversationRepository
from app.db.documents import PostgresDocumentRepository
from app.ingestion.pdf_parser import PageText

pytestmark = pytest.mark.integration


@pytest.fixture
def convs(pool):
    return PostgresConversationRepository(pool)


@pytest.fixture
def docs(pool):
    return PostgresDocumentRepository(pool)


def turn(question="Q?", answer="A [S1].", doc_ids=None, **extra):
    return NewMessage(
        question=question,
        standalone_question=extra.get("standalone"),
        answer=answer,
        abstained=extra.get("abstained", False),
        abstention_reason=None,
        partial=False,
        not_covered=None,
        citations=extra.get("citations", [{"source_id": "S1", "page_numbers": [2]}]),
        document_ids=doc_ids or [uuid4()],
    )


def test_messages_are_ordered_and_owner_scoped(convs):
    owner, other = uuid4(), uuid4()
    conv = convs.create(owner, "First question")
    first = convs.add_message(owner, conv.id, turn("One?"))
    second = convs.add_message(owner, conv.id, turn("Two?", standalone="Standalone two?"))

    assert (first.position, second.position) == (0, 1)
    assert [m.question for m in convs.messages(owner, conv.id)] == ["One?", "Two?"]
    assert convs.messages(owner, conv.id)[1].standalone_question == "Standalone two?"
    assert convs.messages(owner, conv.id)[0].citations == [{"source_id": "S1", "page_numbers": [2]}]

    assert convs.get(other, conv.id) is None
    assert convs.messages(other, conv.id) == []
    assert convs.delete(other, conv.id) is False
    listed = convs.list(owner)
    assert [c.id for c in listed] == [conv.id] and listed[0].message_count == 2
    assert convs.list(other) == []


def test_list_is_most_recently_used_first(convs):
    owner = uuid4()
    older = convs.create(owner, "Older")
    newer = convs.create(owner, "Newer")
    convs.add_message(owner, older.id, turn())  # activity moves it to the top
    assert [c.title for c in convs.list(owner)] == ["Older", "Newer"]
    assert newer.id in {c.id for c in convs.list(owner)}


def test_simultaneous_turns_get_distinct_positions(convs):
    owner = uuid4()
    conv = convs.create(owner, "Busy")
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda i: convs.add_message(owner, conv.id, turn(f"Q{i}?")), range(10)))
    assert sorted(m.position for m in convs.messages(owner, conv.id)) == list(range(10))


def test_deleting_a_conversation_deletes_its_messages(convs, pool):
    owner = uuid4()
    conv = convs.create(owner, "To delete")
    convs.add_message(owner, conv.id, turn())
    assert convs.delete(owner, conv.id) is True
    with pool.connection() as conn:
        left = conn.execute(
            "select count(*) as n from messages where conversation_id = %s", (conv.id,)
        ).fetchone()
    assert left["n"] == 0


def test_summaries_are_saved_replaced_and_removed_with_the_document(convs, docs):
    owner = uuid4()
    doc = docs.create(
        owner_id=owner,
        filename="a.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="c" * 64,
        size_bytes=10,
        page_count=1,
    )
    docs.mark_ready(
        owner,
        doc.id,
        pages=[PageText(1, "text")],
        chunks=[],
        embeddings=[],
        embedding_model="m",
        title=None,
        author=None,
    )
    assert convs.get_summary(owner, doc.id) is None
    convs.save_summary(owner, doc.id, "First [S1].", [{"source_id": "S1"}], "model-a", 1, 1)
    convs.save_summary(owner, doc.id, "Second [S1].", [], "model-b", 7, 71)
    saved = convs.get_summary(owner, doc.id)
    assert (saved.summary, saved.model) == ("Second [S1].", "model-b")
    assert (saved.passages_used, saved.passages_total) == (7, 71)
    assert convs.get_summary(uuid4(), doc.id) is None  # other owners see nothing

    docs.delete(owner, doc.id)
    assert convs.get_summary(owner, doc.id) is None

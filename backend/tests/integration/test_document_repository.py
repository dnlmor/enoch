"""Runs against a real Postgres with the project's migrations applied.

Set TEST_DATABASE_URL to a disposable database (never enoch-dev!), e.g. the
pgvector service container in CI. Skipped when the variable is not set.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest

from app.core.errors import LibraryFullError
from app.db.documents import PostgresDocumentRepository
from app.ingestion.chunker import Chunk
from app.ingestion.pdf_parser import PageText
from tests.fakes import FakeEmbedder

pytestmark = pytest.mark.integration


@pytest.fixture
def repo(pool):
    return PostgresDocumentRepository(pool)


EMBEDDER = FakeEmbedder()


def ready(repo, owner, doc_id, pages, chunks=None, title=None):
    chunks = chunks if chunks is not None else [Chunk(0, pages[0].text, [1], 1)]
    repo.mark_ready(
        owner,
        doc_id,
        pages=pages,
        chunks=chunks,
        embeddings=EMBEDDER.embed_documents([c.text for c in chunks]),
        embedding_model=EMBEDDER.model_name,
        title=title,
        author=None,
    )


def new_doc(repo, owner, sha="a" * 64):
    return repo.create(
        owner_id=owner,
        filename="r.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256=sha,
        size_bytes=100,
        page_count=2,
    )


def test_create_get_and_list_are_scoped_to_owner(repo):
    owner, other = uuid4(), uuid4()
    doc = new_doc(repo, owner)

    assert repo.get(owner, doc.id).filename == "r.pdf"
    assert repo.get(other, doc.id) is None
    assert [d.id for d in repo.list(owner)] == [doc.id]
    assert repo.list(other) == []


def test_same_file_twice_for_one_owner_is_refused_by_the_database(repo):
    owner = uuid4()
    new_doc(repo, owner, sha="b" * 64)
    with pytest.raises(psycopg.errors.UniqueViolation):
        new_doc(repo, owner, sha="b" * 64)
    new_doc(repo, uuid4(), sha="b" * 64)  # a different owner may upload the same file


def test_status_lifecycle_and_pages(repo):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="c" * 64)

    assert repo.mark_processing(owner, doc.id) is True
    assert repo.mark_processing(owner, doc.id) is False  # cannot be claimed twice
    chunks = [Chunk(0, "one", [1], 1), Chunk(1, "one two", [1, 2], 2)]
    ready(repo, owner, doc.id, [PageText(1, "one"), PageText(2, "two")], chunks, title="T")

    ready_doc = repo.get(owner, doc.id)
    assert (ready_doc.status, ready_doc.title, ready_doc.chunk_count) == ("ready", "T", 2)
    assert [c.page_numbers for c in repo.get_chunks(owner, doc.id)] == [[1], [1, 2]]
    assert repo.get_chunks(uuid4(), doc.id) == []
    assert [p.text for p in repo.get_pages(owner, doc.id)] == ["one", "two"]
    assert repo.get_pages(uuid4(), doc.id) == []


def test_delete_cascades_to_pages_and_chunks(repo, pool):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="d" * 64)
    ready(repo, owner, doc.id, [PageText(1, "x")])

    assert repo.delete(uuid4(), doc.id) is False  # not the owner
    assert repo.delete(owner, doc.id) is True

    with pool.connection() as conn:
        pages = conn.execute(
            "select count(*) as n from document_pages where document_id = %s", (doc.id,)
        ).fetchone()
        chunks = conn.execute(
            "select count(*) as n from chunks where document_id = %s", (doc.id,)
        ).fetchone()
    assert pages["n"] == chunks["n"] == 0


def test_nul_free_text_and_unicode_roundtrip(repo):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="e" * 64)
    text = "Résumé — €12 (≈ 3%) 漢字"
    ready(repo, owner, doc.id, [PageText(1, text)])
    assert repo.get_pages(owner, doc.id)[0].text == text


def test_startup_recovery_fails_stuck_documents(repo):
    owner = uuid4()
    stuck = new_doc(repo, owner, sha="f" * 64)
    repo.mark_processing(owner, stuck.id)

    assert repo.fail_interrupted() >= 1
    assert repo.get(owner, stuck.id).error_code == "processing_interrupted"


def test_row_level_security_is_enabled(pool):
    with pool.connection() as conn:
        rows = conn.execute(
            """select relname, relrowsecurity from pg_class
               where relname in ('documents', 'document_pages', 'chunks')"""
        ).fetchall()
    assert {r["relname"]: r["relrowsecurity"] for r in rows} == {
        "documents": True,
        "document_pages": True,
        "chunks": True,
    }


def test_chunk_owner_must_match_its_document(repo, pool):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="9" * 64)
    vector = "[" + ",".join(["0"] * 383 + ["1"]) + "]"
    with pytest.raises(psycopg.errors.ForeignKeyViolation), pool.connection() as conn:
        conn.execute(
            """insert into chunks (document_id, owner_id, chunk_index, page_numbers, text,
                                   token_count, embedding, embedding_model)
               values (%s, %s, 0, '{1}', 'x', 1, %s::extensions.vector, 'm')""",
            (doc.id, uuid4(), vector),
        )


def test_stored_vectors_support_cosine_search(repo, pool):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="8" * 64)
    chunks = [Chunk(0, "alpha", [1], 1), Chunk(1, "beta", [1], 1)]
    ready(repo, owner, doc.id, [PageText(1, "alpha beta")], chunks)
    query = "[" + ",".join(repr(v) for v in EMBEDDER.embed_query("beta")) + "]"

    with pool.connection() as conn:
        top = conn.execute(
            """select text, embedding <=> %s::extensions.vector as distance
               from chunks where owner_id = %s order by distance limit 1""",
            (query, owner),
        ).fetchone()
    assert top["text"] == "beta"
    assert top["distance"] < 1e-6


def test_search_filters_by_owner_selection_and_readiness(repo, pool):
    owner, other = uuid4(), uuid4()
    a = new_doc(repo, owner, sha="7" * 64)
    b = new_doc(repo, owner, sha="6" * 64)
    foreign = new_doc(repo, other, sha="5" * 64)
    pending = new_doc(repo, owner, sha="4" * 64)
    ready(repo, owner, a.id, [PageText(1, "alpha")], [Chunk(0, "alpha", [1], 1)])
    ready(repo, owner, b.id, [PageText(1, "beta")], [Chunk(0, "beta", [1], 1)])
    ready(repo, other, foreign.id, [PageText(1, "beta")], [Chunk(0, "beta", [1], 1)])
    q = EMBEDDER.embed_query("beta")

    only_a = repo.search_chunks(owner, [a.id], q, limit=10)
    both = repo.search_chunks(owner, [a.id, b.id], q, limit=10)
    stolen = repo.search_chunks(owner, [foreign.id], q, limit=10)

    assert [h.text for h in only_a] == ["alpha"]
    assert [h.text for h in both] == ["beta", "alpha"]  # closest first
    assert both[0].distance <= both[1].distance and both[0].filename == "r.pdf"
    assert stolen == []
    assert repo.search_chunks(owner, [], q, limit=10) == []
    assert repo.search_chunks(owner, [pending.id], q, limit=10) == []
    assert repo.statuses(owner, [a.id, foreign.id, pending.id]) == {
        a.id: "ready",
        pending.id: "uploaded",
    }


def test_library_limit_counts_only_the_owners_documents(repo):
    owner, other = uuid4(), uuid4()
    repo.create(
        owner_id=other,
        filename="o.pdf",
        storage_key=f"{other}/{uuid4()}.pdf",
        sha256="b" * 64,
        size_bytes=900,
        page_count=1,
    )
    kwargs = {"filename": "r.pdf", "page_count": 1, "max_library_bytes": 1000}

    repo.create(
        owner_id=owner,
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="c" * 64,
        size_bytes=600,
        **kwargs,
    )
    repo.create(
        owner_id=owner,
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="d" * 64,
        size_bytes=400,
        **kwargs,
    )  # exactly at the limit: allowed
    assert repo.library_size(owner) == 1000

    with pytest.raises(LibraryFullError):
        repo.create(
            owner_id=owner,
            storage_key=f"{owner}/{uuid4()}.pdf",
            sha256="e" * 64,
            size_bytes=1,
            **kwargs,
        )
    assert repo.library_size(owner) == 1000


def test_simultaneous_uploads_cannot_overfill_the_library(repo):
    owner = uuid4()

    def attempt(i: int) -> bool:
        try:
            repo.create(
                owner_id=owner,
                filename=f"{i}.pdf",
                storage_key=f"{owner}/{uuid4()}.pdf",
                sha256=f"{i:064x}",
                size_bytes=300,
                page_count=1,
                max_library_bytes=1000,
            )
            return True
        except LibraryFullError:
            return False

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(attempt, range(10)))

    # Without the per-owner lock, several threads read the same total and all insert.
    assert sum(results) == 3
    assert repo.library_size(owner) == 900


def test_keyword_search_weights_rare_terms_and_respects_scope(repo):
    owner, other = uuid4(), uuid4()
    texts = [
        "Risk management for AI systems: risk is measured and risk is managed.",
        "GOVERN 2.3: Executive leadership takes responsibility for AI risk decisions.",
        "Risk tolerance and risk prioritisation are described for AI risk.",
    ]
    doc = new_doc(repo, owner, sha="f" * 64)
    ready(
        repo,
        owner,
        doc.id,
        [PageText(i + 1, t) for i, t in enumerate(texts)],
        chunks=[Chunk(i, t, [i + 1], 12) for i, t in enumerate(texts)],
    )
    foreign = new_doc(repo, other, sha="e" * 64)
    ready(repo, other, foreign.id, [PageText(1, "GOVERN 2.3 executive leadership")])
    query = EMBEDDER.embed_query("x")

    hits = repo.keyword_search_chunks(
        owner, [doc.id], "What does GOVERN 2.3 say about risk?", query, 3
    )
    assert hits[0].page_numbers == [2]  # rare "2.3" and "govern" outweigh common "risk"
    assert {h.document_id for h in hits} == {doc.id}
    assert all(0 <= h.distance <= 2 for h in hits)

    assert repo.keyword_search_chunks(owner, [doc.id], "the of and", query, 3) == []
    assert repo.keyword_search_chunks(owner, [], "risk", query, 3) == []
    assert repo.keyword_search_chunks(other, [doc.id], "risk", query, 3) == []


def test_chunks_at_returns_owned_ready_chunks_at_the_given_positions(repo):
    # Small-to-big (Milestone 10, step 3): neighbours are fetched by position.
    owner, other = uuid4(), uuid4()
    doc = new_doc(repo, owner, sha="3" * 64)
    foreign = new_doc(repo, other, sha="2" * 64)
    pending = new_doc(repo, owner, sha="1" * 64)
    pages = [PageText(1, "one"), PageText(2, "two"), PageText(3, "three")]
    chunks = [Chunk(i, p.text, [i + 1], 1) for i, p in enumerate(pages)]
    ready(repo, owner, doc.id, pages, chunks)
    ready(repo, other, foreign.id, pages, chunks)

    found = repo.chunks_at(owner, [(doc.id, 0), (doc.id, 2), (doc.id, 9)])
    assert sorted((h.chunk_index, h.text, h.page_numbers) for h in found) == [
        (0, "one", [1]),
        (2, "three", [3]),
    ]
    assert repo.chunks_at(owner, [(foreign.id, 0)]) == []  # another owner's document
    assert repo.chunks_at(owner, [(pending.id, 0)]) == []  # not ready
    assert repo.chunks_at(owner, []) == []


def test_vector_search_finds_every_passage_of_the_selected_document(repo):
    # With pgvector's default of 40 HNSW candidates, filtering by document afterwards
    # returned fewer passages than asked for and could miss the closest ones.
    owner, other = uuid4(), uuid4()
    doc = new_doc(repo, owner, sha="7" * 64)
    noise = new_doc(repo, other, sha="8" * 64)
    mine = [Chunk(i, f"alpha topic {i}", [i + 1], 1) for i in range(60)]
    theirs = [Chunk(i, f"alpha noise {i}", [i + 1], 1) for i in range(300)]
    ready(repo, owner, doc.id, [PageText(i + 1, c.text) for i, c in enumerate(mine)], mine)
    ready(repo, other, noise.id, [PageText(i + 1, c.text) for i, c in enumerate(theirs)], theirs)
    q = EMBEDDER.embed_query("alpha topic 7")

    hits = repo.search_chunks(owner, [doc.id], q, limit=50)

    assert len(hits) == 50 and {h.document_id for h in hits} == {doc.id}
    assert [h.distance for h in hits] == sorted(h.distance for h in hits)

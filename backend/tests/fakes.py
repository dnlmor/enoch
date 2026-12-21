"""In-memory stand-ins for the repository and storage, used by unit tests."""

import hashlib
import math
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

from app.core.errors import LibraryFullError
from app.db.documents import ChunkHit, DocumentRecord
from app.ingestion.pdf_parser import PageText
from app.storage.base import StorageObjectNotFoundError, validate_storage_key


def _chunk_id(document_id: UUID, chunk_index: int) -> UUID:
    return uuid5(document_id, str(chunk_index))  # stable, like a database row id


def _words(text: str) -> set[str]:
    return {w.strip(".,;:!?()\"'").lower() for w in text.split()}


class InMemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def save(self, key: str, data: bytes) -> None:
        self.files[validate_storage_key(key)] = data

    def read(self, key: str) -> bytes:
        try:
            return self.files[validate_storage_key(key)]
        except KeyError as exc:
            raise StorageObjectNotFoundError(key) from exc

    def delete(self, key: str) -> None:
        self.files.pop(validate_storage_key(key), None)

    def exists(self, key: str) -> bool:
        return validate_storage_key(key) in self.files


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self.docs: dict[UUID, DocumentRecord] = {}
        self.pages: dict[UUID, list[PageText]] = {}
        self.chunks: dict[UUID, list] = {}
        self.embeddings: dict[UUID, list[list[float]]] = {}

    def _owned(self, owner_id: UUID, document_id: UUID) -> DocumentRecord | None:
        doc = self.docs.get(document_id)
        return doc if doc and doc.owner_id == owner_id else None

    def library_size(self, owner_id):
        return sum(d.size_bytes for d in self.docs.values() if d.owner_id == owner_id)

    def create(
        self,
        *,
        owner_id,
        filename,
        storage_key,
        sha256,
        size_bytes,
        page_count,
        max_library_bytes=None,
    ):
        if max_library_bytes is not None:
            used = self.library_size(owner_id)
            if used + size_bytes > max_library_bytes:
                raise LibraryFullError(
                    used_bytes=used, file_bytes=size_bytes, limit_bytes=max_library_bytes
                )
        now = datetime.now(UTC)
        doc = DocumentRecord(
            id=uuid4(),
            owner_id=owner_id,
            filename=filename,
            storage_key=storage_key,
            content_sha256=sha256,
            size_bytes=size_bytes,
            page_count=page_count,
            status="uploaded",
            error_code=None,
            chunk_count=None,
            title=None,
            author=None,
            created_at=now,
            updated_at=now,
        )
        self.docs[doc.id] = doc
        return doc

    def get(self, owner_id, document_id):
        return self._owned(owner_id, document_id)

    def get_by_hash(self, owner_id, sha256):
        return next(
            (
                d
                for d in self.docs.values()
                if d.owner_id == owner_id and d.content_sha256 == sha256
            ),
            None,
        )

    def list(self, owner_id):
        return [d for d in self.docs.values() if d.owner_id == owner_id]

    def mark_processing(self, owner_id, document_id):
        doc = self._owned(owner_id, document_id)
        if not doc or doc.status != "uploaded":
            return False
        self.docs[document_id] = replace(doc, status="processing")
        return True

    def mark_ready(
        self, owner_id, document_id, *, pages, chunks, embeddings, embedding_model, title, author
    ):
        doc = self._owned(owner_id, document_id)
        assert len(chunks) == len(embeddings)
        self.pages[document_id] = list(pages)
        self.chunks[document_id] = list(chunks)
        self.embeddings[document_id] = list(embeddings)
        self.docs[document_id] = replace(
            doc,
            status="ready",
            error_code=None,
            chunk_count=len(chunks),
            title=title,
            author=author,
        )

    def mark_failed(self, owner_id, document_id, error_code):
        doc = self._owned(owner_id, document_id)
        self.docs[document_id] = replace(doc, status="failed", error_code=error_code)

    def get_pages(self, owner_id, document_id):
        return self.pages.get(document_id, []) if self._owned(owner_id, document_id) else []

    def get_chunks(self, owner_id, document_id):
        return self.chunks.get(document_id, []) if self._owned(owner_id, document_id) else []

    def statuses(self, owner_id, document_ids):
        return {d: self.docs[d].status for d in document_ids if self._owned(owner_id, d)}

    def chunks_at(self, owner_id, positions):
        wanted = set(positions)
        found = []
        for doc_id in {d for d, _ in positions}:
            doc = self._owned(owner_id, doc_id)
            if doc and doc.status == "ready":
                found += [
                    h
                    for h in self.document_chunks(owner_id, doc_id)
                    if (doc_id, h.chunk_index) in wanted
                ]
        return found

    def document_chunks(self, owner_id, document_id):
        doc = self._owned(owner_id, document_id)
        if doc is None:
            return []
        return [
            ChunkHit(
                chunk_id=_chunk_id(document_id, c.chunk_index),
                document_id=document_id,
                filename=doc.filename,
                chunk_index=c.chunk_index,
                page_numbers=c.page_numbers,
                text=c.text,
                distance=0.0,
            )
            for c in self.chunks.get(document_id, [])
        ]

    def filenames(self, owner_id, document_ids):
        return {d: self.docs[d].filename for d in document_ids if self._owned(owner_id, d)}

    def search_chunks(self, owner_id, document_ids, query_embedding, limit):
        if not document_ids:
            return []
        hits = []
        for doc_id in document_ids:
            doc = self._owned(owner_id, doc_id)
            if not doc or doc.status != "ready":
                continue
            for chunk, vector in zip(self.chunks[doc_id], self.embeddings[doc_id], strict=True):
                distance = 1.0 - sum(a * b for a, b in zip(query_embedding, vector, strict=True))
                hits.append(
                    ChunkHit(
                        chunk_id=_chunk_id(doc_id, chunk.chunk_index),
                        document_id=doc_id,
                        filename=doc.filename,
                        chunk_index=chunk.chunk_index,
                        page_numbers=chunk.page_numbers,
                        text=chunk.text,
                        distance=distance,
                    )
                )
        return sorted(hits, key=lambda h: h.distance)[:limit]

    def keyword_search_chunks(self, owner_id, document_ids, query_text, query_embedding, limit):
        """Same idea as the SQL version: sum of ln((N + 1) / (df + 0.5)) over shared words."""
        pool = []
        for doc_id in document_ids:
            doc = self._owned(owner_id, doc_id)
            if doc and doc.status == "ready":
                pool += [
                    (doc, c, v)
                    for c, v in zip(self.chunks[doc_id], self.embeddings[doc_id], strict=True)
                ]
        words = {w for w in _words(query_text) if len(w) > 2}
        df = {w: sum(1 for _, c, _ in pool if w in _words(c.text)) for w in words}
        scored = []
        for doc, chunk, vector in pool:
            present = words & _words(chunk.text)
            if present:
                score = sum(math.log((len(pool) + 1) / (df[w] + 0.5)) for w in present)
                distance = 1.0 - sum(a * b for a, b in zip(query_embedding, vector, strict=True))
                hit = ChunkHit(
                    chunk_id=_chunk_id(doc.id, chunk.chunk_index),
                    document_id=doc.id,
                    filename=doc.filename,
                    chunk_index=chunk.chunk_index,
                    page_numbers=chunk.page_numbers,
                    text=chunk.text,
                    distance=distance,
                )
                scored.append((score, hit))
        scored.sort(key=lambda pair: (-pair[0], pair[1].distance))
        return [hit for _, hit in scored[:limit]]

    def delete(self, owner_id, document_id):
        if not self._owned(owner_id, document_id):
            return False
        del self.docs[document_id]
        # Mirrors ON DELETE CASCADE in the real schema.
        self.pages.pop(document_id, None)
        self.chunks.pop(document_id, None)
        self.embeddings.pop(document_id, None)
        return True

    def fail_interrupted(self):
        return 0


def word_count(text: str) -> int:
    return len(text.split())


class FakeEmbedder:
    """Deterministic, model-free embedder: 1 token per word, hash-based unit vectors."""

    model_name = "fake-embedder"
    dimension = 384

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def count_tokens(self, text: str) -> int:
        return word_count(text)

    def _vector(self, text: str) -> list[float]:
        seed = hashlib.sha256(text.encode()).digest()
        raw = [((seed[i % 32] + i) % 17) - 8.0 for i in range(self.dimension)]
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return [v / norm for v in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("embedding backend unavailable")
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class KeywordEmbedder(FakeEmbedder):
    """Bag-of-words vectors: texts sharing words are close. Gives meaningful,
    deterministic rankings in unit tests without loading a model."""

    model_name = "keyword-embedder"

    def _vector(self, text: str) -> list[float]:
        raw = [0.0] * self.dimension
        for word in text.lower().split():
            word = word.strip(".,;:!?()\"'")
            if len(word) > 3:  # ignore short function words
                raw[int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.dimension] += 1.0
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return [v / norm for v in raw]


class FailingDeleteStorage(InMemoryStorage):
    def __init__(self) -> None:
        super().__init__()
        self.fail_deletes = True

    def delete(self, key: str) -> None:
        if self.fail_deletes:
            raise OSError("disk unavailable")
        super().delete(key)


class FakeLLM:
    """Scripted chat model. `reply` is a string or a function of the messages."""

    model_name = "fake-llm"

    def __init__(self, reply="", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages, options):
        from app.generation.llm_client import LLMResponse  # noqa: PLC0415

        self.calls.append(messages)
        if self.error:
            raise self.error
        text = self.reply(messages) if callable(self.reply) else self.reply
        return LLMResponse(text=text, prompt_tokens=100, completion_tokens=20, duration_ms=5.0)


class InMemoryConversationRepository:
    """Conversations, messages and summaries in memory, owner-scoped like Postgres."""

    def __init__(self) -> None:
        self.conversations: dict = {}
        self.messages_by_conv: dict = {}
        self.summaries: dict = {}

    def create(self, owner_id, title):
        from app.db.conversations import ConversationRecord  # noqa: PLC0415

        now = datetime.now(UTC)
        record = ConversationRecord(uuid4(), owner_id, title, now, now)
        self.conversations[record.id] = record
        self.messages_by_conv[record.id] = []
        return record

    def list(self, owner_id):
        from dataclasses import replace  # noqa: PLC0415

        mine = [c for c in self.conversations.values() if c.owner_id == owner_id]
        mine.sort(key=lambda c: c.updated_at, reverse=True)
        return [replace(c, message_count=len(self.messages_by_conv[c.id])) for c in mine]

    def get(self, owner_id, conversation_id):
        c = self.conversations.get(conversation_id)
        return c if c and c.owner_id == owner_id else None

    def messages(self, owner_id, conversation_id):
        if self.get(owner_id, conversation_id) is None:
            return []
        return list(self.messages_by_conv[conversation_id])

    def add_message(self, owner_id, conversation_id, message):
        from dataclasses import replace  # noqa: PLC0415

        from app.db.conversations import MessageRecord  # noqa: PLC0415

        conv = self.get(owner_id, conversation_id)
        assert conv is not None
        stored = MessageRecord(
            id=uuid4(),
            conversation_id=conversation_id,
            position=len(self.messages_by_conv[conversation_id]),
            question=message.question,
            standalone_question=message.standalone_question,
            answer=message.answer,
            abstained=message.abstained,
            abstention_reason=message.abstention_reason,
            partial=message.partial,
            not_covered=message.not_covered,
            citations=message.citations,
            document_ids=message.document_ids,
            created_at=datetime.now(UTC),
            beyond_documents=message.beyond_documents,
        )
        self.messages_by_conv[conversation_id].append(stored)
        self.conversations[conversation_id] = replace(conv, updated_at=datetime.now(UTC))
        return stored

    def delete(self, owner_id, conversation_id):
        if self.get(owner_id, conversation_id) is None:
            return False
        del self.conversations[conversation_id]
        del self.messages_by_conv[conversation_id]
        return True

    def get_summary(self, owner_id, document_id):
        s = self.summaries.get(document_id)
        return s[1] if s and s[0] == owner_id else None

    def save_summary(
        self, owner_id, document_id, summary, citations, model, passages_used, passages_total
    ):
        from app.db.conversations import SummaryRecord  # noqa: PLC0415

        record = SummaryRecord(
            document_id,
            summary,
            citations,
            model,
            datetime.now(UTC),
            passages_used,
            passages_total,
        )
        self.summaries[document_id] = (owner_id, record)
        return record


class FakeReranker:
    """Scores a passage by how many of the `preferred` words it contains (ties: 0)."""

    model_name = "fake-reranker"

    def __init__(self, preferred: tuple[str, ...] = (), truncated: int = 0) -> None:
        self.preferred = tuple(w.lower() for w in preferred)
        self.truncated = truncated
        self.calls: list[tuple[str, list[str]]] = []

    def score(self, question, passages):
        from app.retrieval.reranker import RerankScores  # noqa: PLC0415

        self.calls.append((question, list(passages)))
        scores = [float(sum(w in p.lower() for w in self.preferred)) for p in passages]
        return RerankScores(scores, self.truncated)

    def warm_up(self) -> None:
        pass

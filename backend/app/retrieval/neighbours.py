"""Small-to-big context (Milestone 10, step 3): add the chunks next to the best passages.

Retrieval picks passages of about 350 tokens; the answer to a question can continue just
past a passage's edge (a results list split between two chunks, a definition whose
example follows). After the passages are chosen and fitted into the prompt, the chunks
just before and after the best few are added, in reading order, using only the budget
left over: a retrieved passage is never pushed out by a neighbour.

Consecutive chunks share about 60 tokens (the chunker's overlap); that shared text is
cut from the neighbour so the prompt does not repeat it.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from uuid import UUID

from app.db.documents import ChunkHit

_TOKEN = re.compile(r"\S+")
MAX_OVERLAP_WORDS = 150  # longer than the chunker's 60-token overlap


@dataclass(frozen=True)
class Expanded:
    hits: list[ChunkHit]  # in prompt order: each neighbour next to its passage
    neighbours: frozenset[UUID]  # chunk ids that were added as neighbours


def _shared_words(before: str, after: str) -> int:
    """Characters at the start of `after` that repeat the end of `before` (0 if none)."""
    first = list(_TOKEN.finditer(after))[:MAX_OVERLAP_WORDS]
    last = [m.group(0) for m in _TOKEN.finditer(before)][-MAX_OVERLAP_WORDS:]
    for k in range(min(len(first), len(last)), 4, -1):
        if [m.group(0) for m in first[:k]] == last[-k:]:
            return first[k - 1].end()
    return 0


def trim_after(anchor: str, following: str) -> str:
    """`following` without the text it repeats from the end of `anchor`."""
    return following[_shared_words(anchor, following) :].lstrip()


def trim_before(preceding: str, anchor: str) -> str:
    """`preceding` without the text that `anchor` repeats at its start."""
    cut = _shared_words(preceding, anchor)
    if not cut:
        return preceding
    repeated = len(_TOKEN.findall(anchor[:cut]))
    words = list(_TOKEN.finditer(preceding))
    return preceding[: words[-repeated].start()].rstrip() if repeated < len(words) else ""


def add_neighbours(
    hits: list[ChunkHit],
    fetch: Callable[[list[tuple[UUID, int]]], list[ChunkHit]],
    cost: Callable[[ChunkHit], int],
    budget: int,
    *,
    width: int = 1,
    passages: int = 2,
) -> Expanded:
    """`hits` already fit the budget (in rank order); `cost` is a passage's prompt cost.
    Neighbours of the first `passages` hits are added while the total stays within
    `budget`; a neighbour already in `hits` (or added for another passage) is skipped."""
    if width <= 0 or not hits:
        return Expanded(list(hits), frozenset())
    anchors = hits[:passages]
    wanted = [
        (h.document_id, h.chunk_index + offset)
        for h in anchors
        for offset in [*range(-width, 0), *range(1, width + 1)]
        if h.chunk_index + offset >= 0
    ]
    available = {(c.document_id, c.chunk_index): c for c in fetch(wanted)}
    present = {(h.document_id, h.chunk_index) for h in hits}
    used = sum(cost(h) for h in hits)
    before: dict[UUID, list[ChunkHit]] = {}
    after: dict[UUID, list[ChunkHit]] = {}
    added: set[UUID] = set()
    for anchor in anchors:
        for offset in [*range(-1, -width - 1, -1), *range(1, width + 1)]:
            key = (anchor.document_id, anchor.chunk_index + offset)
            neighbour = available.get(key)
            if neighbour is None or key in present:
                continue
            if offset < 0:
                text = trim_before(neighbour.text, anchor.text)
            else:
                text = trim_after(anchor.text, neighbour.text)
            if not text:
                continue
            neighbour = replace(neighbour, text=text, distance=anchor.distance)
            price = cost(neighbour)
            if used + price > budget:
                continue
            used += price
            present.add(key)
            added.add(neighbour.chunk_id)
            side = before if offset < 0 else after
            side.setdefault(anchor.chunk_id, []).append(neighbour)
    ordered: list[ChunkHit] = []
    for hit in hits:
        preceding = sorted(before.get(hit.chunk_id, []), key=lambda c: c.chunk_index)
        following = sorted(after.get(hit.chunk_id, []), key=lambda c: c.chunk_index)
        ordered += [*preceding, hit, *following]
    return Expanded(ordered, frozenset(added))

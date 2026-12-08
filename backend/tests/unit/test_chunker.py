import pytest

from app.ingestion.chunker import ChunkingConfig, chunk_pages
from app.ingestion.pdf_parser import PageText
from tests.fakes import word_count

CONFIG = ChunkingConfig(target_tokens=50, overlap_tokens=10, max_tokens=60, min_tokens=5)


def sentences(n: int, prefix: str = "S") -> str:
    return " ".join(f"{prefix}{i} has exactly five words." for i in range(n))


def test_empty_document_gives_no_chunks():
    assert chunk_pages([PageText(1, ""), PageText(2, "  ")], word_count, CONFIG) == []


def test_short_document_is_one_chunk_on_its_page():
    (chunk,) = chunk_pages([PageText(3, "A short page.")], word_count, CONFIG)
    assert (chunk.chunk_index, chunk.text, chunk.page_numbers) == (0, "A short page.", [3])
    assert chunk.token_count == 3


def test_every_chunk_respects_the_hard_limit():
    pages = [PageText(i, sentences(40, f"P{i}-")) for i in range(1, 4)]
    chunks = chunk_pages(pages, word_count, CONFIG)
    assert len(chunks) > 5
    assert all(c.token_count <= CONFIG.max_tokens for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_no_text_is_lost():
    text = sentences(60)
    chunks = chunk_pages([PageText(1, text)], word_count, CONFIG)
    covered = " ".join(c.text for c in chunks)
    for i in range(60):
        assert f"S{i} has exactly five words." in covered


def test_consecutive_chunks_overlap_by_whole_sentences():
    chunks = chunk_pages([PageText(1, sentences(40))], word_count, CONFIG)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        first_sentence = current.text.split(". ")[0] + "."
        assert first_sentence in previous.text  # the new chunk repeats the previous tail


def test_chunk_crossing_a_page_break_keeps_both_page_numbers():
    pages = [PageText(1, "End of page one."), PageText(2, "Start of page two.")]
    (chunk,) = chunk_pages(pages, word_count, CONFIG)
    assert chunk.page_numbers == [1, 2]


def test_page_numbers_follow_the_text():
    pages = [PageText(1, sentences(30, "A")), PageText(2, sentences(30, "B"))]
    for chunk in chunk_pages(pages, word_count, CONFIG):
        if "A" in chunk.text and "B" not in chunk.text:
            assert chunk.page_numbers == [1]
        if "B" in chunk.text and "A" not in chunk.text:
            assert chunk.page_numbers == [2]


def test_prefers_paragraph_boundaries():
    para = sentences(8)  # 40 words: reaches 75% of target, so a new paragraph starts a chunk
    text = f"{para}\n\nSecond paragraph starts here. {sentences(2)}"
    chunks = chunk_pages([PageText(1, text)], word_count, CONFIG)
    assert chunks[1].text.startswith("Second paragraph") or "Second paragraph" in chunks[1].text
    assert "Second paragraph" not in chunks[0].text


def test_overlong_sentence_is_split_at_word_boundaries():
    long_sentence = " ".join(f"word{i}" for i in range(150)) + "."
    chunks = chunk_pages([PageText(1, long_sentence)], word_count, CONFIG)
    assert all(c.token_count <= CONFIG.max_tokens for c in chunks)
    assert "word149." in chunks[-1].text


def test_single_huge_token_is_cut_by_characters():
    def char_count(text: str) -> int:
        return len(text)

    config = ChunkingConfig(target_tokens=40, overlap_tokens=0, max_tokens=50, min_tokens=1)
    chunks = chunk_pages([PageText(1, "x" * 120)], char_count, config)
    assert "".join(c.text for c in chunks) == "x" * 120
    assert all(c.token_count <= 50 for c in chunks)


def test_tiny_final_chunk_is_merged_into_previous():
    text = sentences(10) + " Tail."
    chunks = chunk_pages([PageText(1, text)], word_count, CONFIG)
    assert chunks[-1].text.endswith("Tail.")
    assert chunks[-1].token_count > CONFIG.min_tokens


@pytest.mark.parametrize(
    ("target", "overlap", "maximum"),
    [(50, 50, 60), (70, 10, 60), (50, -1, 60)],
)
def test_inconsistent_config_is_rejected(target, overlap, maximum):
    with pytest.raises(ValueError):
        ChunkingConfig(target_tokens=target, overlap_tokens=overlap, max_tokens=maximum)

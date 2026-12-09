# Evaluating Enoch

Enoch is judged on a fixed benchmark, not on how fluent its answers sound. Every
change to retrieval or generation in Milestone 7 is compared against the baseline below.

## Benchmark

`data/evaluation/benchmark.json` holds 59 questions over four English PDFs (sources and
licences in `data/evaluation/SOURCES.md`):

| Document | Pages | Chunks | Why it is there |
|---|---|---|---|
| NIST AI RMF 1.0 | 48 | 71 | Long real document: tables split across pages, exact codes ("GOVERN 2.3"), printed page numbers that differ from PDF pages |
| Ragas paper (arXiv 2309.15217v2) | 8 | 26 | Two-column academic paper with a results table and formulas |
| Northwind annual report (synthetic) | 6 | 3 | Planted traps: 2024 vs 2025 figures side by side, a list split across a page break, missing facts |
| MKT-512 lecture slides (synthetic) | 8 | 2 | Slide-style pages like course material exported to PDF |

Each item records the question, the documents searched, the **evidence** (document and
physical PDF pages, counted from 1 as in Enoch's citations), the **facts** an answer must
contain (each with accepted spellings), optional **forbidden** facts (e.g. the 2024
figure when 2025 was asked), and the expected outcome: `answer`, `partial` or `abstain`.

| Type | n | Tests |
|---|---|---|
| lookup, numeric, definition | 24 | Single facts, figures from tables, definitions |
| list | 11 | Every item of a list must be named |
| multi_part, cross_page | 7 | Facts from several places; a list across a page break |
| temporal_trap | 2 | A similar figure for another year must not be used |
| cross_document | 3 | Needs two documents |
| partial | 5 | Part answerable, part not: must be flagged "partly answered" |
| unanswerable | 7 | Not in the documents: must abstain |

A unit test checks that every expected fact really appears on the evidence pages of the
generated synthetic PDFs, and of the public PDFs when they are downloaded.

## Metrics

| Metric | Meaning |
|---|---|
| Evidence recall@k | Share of evidence groups (document + pages) found in the top k passages |
| MRR | 1 / rank of the first passage from the evidence |
| Fact recall | Share of expected facts present in the answer (lexical, so a lower bound) |
| Citation precision | Share of cited sources that come from the evidence |
| Citation evidence recall | Share of evidence groups that are cited |
| Correct / false abstentions | Abstained when it should / when it should not have |
| 'Partly answered' on full answers | The over-eager partial flag seen in Milestone 6 |
| Forbidden facts | Answers that used the wrong year's figure, etc. |
| Latency p50 / p90 | Retrieval, model prompt reading (prefill), model writing (decode), total |

Known limits: fact matching is lexical (a correct paraphrase can be missed, and short
facts like "how" are weak), citation precision is page-level (it cannot tell whether a
cited passage supports its sentence), and the answer key was drafted by the developer
and is being reviewed by hand (`status` in the file).

## Running it

```bash
make eval LABEL=baseline                         # full run (Docker + Ollama)
make eval LABEL=retrieval EVAL_ARGS=--retrieval-only
make eval LABEL=library EVAL_ARGS=--all-documents   # search all 4 PDFs for every question
```

Results go to `data/evaluation/results/` (not committed): a JSON file with every
retrieved passage, answer and timing, and a Markdown summary.

## Baseline (Milestone 7a)

Configuration: `bge-small-en-v1.5`, chunks 350/60/510 tokens, vector search top 5,
`qwen3:4b-instruct`, temperature 0.1, seed 42.

### Retrieval (2026-12-09)

| | Question's own documents | Whole library (4 PDFs) |
|---|---|---|
| Evidence recall@5 | 95% | 93% |
| Evidence recall@10 | 99% | 97% |
| MRR | 83% | 81% |

Misses at top 5: `rg-03` (exact model name "gpt-3.5-turbo-16k"), `rg-04` (faithfulness
formula, page-3 chunk ranked 6th), `x-04` (Ragas half of a cross-document question), and,
with the whole library searched, `lec-06` (grading weights). Exact terms and formulas are
where vector-only search is weakest, so they are the first test for hybrid search.

Ingestion finding: PDFium marks words hyphenated at a line end with U+FFFE, which the
cleaner keeps ("mem￾bership"). This splits 209 words in the NIST PDF and 114 in the
Ragas paper, hurting keyword search and the model's reading. To be fixed in 7b and
measured against this baseline.

### Answers (2026-12-09, M1 Pro, `make eval LABEL=baseline`)

| Metric | Baseline |
|---|---|
| Fact recall | 82% |
| Citation precision | 96% |
| Citation evidence recall | 96% |
| Correct abstentions (7 unanswerable) | 100% |
| False abstentions (52 answerable) | 13% (7) |
| 'Partly answered' on full answers | 6% |
| Partial questions flagged partial | 60% (3 of 5) |
| Answers using a forbidden fact | 0% |

| Time | p50 | p90 |
|---|---|---|
| Retrieval | 23 ms | 33 ms |
| Model reading the prompt (prefill) | 4.3 s | 6.7 s |
| Model writing the answer (decode) | 1.0 s | 2.7 s |
| Total | 5.9 s | 8.8 s |

Prompts are about 2,100 tokens (p50), and reading them takes about four times as long as
writing the answer. Shorter or fewer passages are the main speed lever.

What the misses show:

- **Retrieved but not used (5 false abstentions):** the right passage was in the top 5
  but the model said it couldn't find the answer (`ni-04`, `ni-12`, `rg-06`) or answered
  without a citation, so the answer was withheld (`ni-03`). `ni-12`'s passage contains
  "mem\uFFFEbership inference": the hyphenation bug may be part of the cause.
- **Not retrieved:** `rg-03` and `rg-07` abstained correctly given what they were shown.
  `rg-07` scored recall@5 100% because a chunk covering pages 2-3 counted as page 3,
  without the sentence holding the answer. Page-level evidence overstates recall.
- **Confidently wrong (`rg-04`):** with the right page missing, the model described the
  GPT Score *baseline* prompt (page 5) as Ragas' faithfulness method, with a valid
  citation. The citation check cannot catch this: a source can exist and still not
  support the claim.
- **Table numbers ignored (`rg-02`):** the Table 1 values were retrieved, but the answer
  paraphrased the discussion instead of giving the figures.
- **Cross-document (`x-04`):** all top 5 passages came from Ragas, so the NIST half was
  never seen. The model said so correctly.
- **Partial answers:** `rg-10` abstained fully although half was answerable (the Sahara
  case again). `lec-10` is a bug: the model wrote "Not covered by the documents: ..." in
  the middle of a line, and Enoch only recognises it at the start of a line, so the
  answer was shown as complete with the note left in the text.

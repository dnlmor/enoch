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
| Strict recall@k | Same, but the passage must also contain one of the expected facts (added in 7b: a chunk that only touches the right page no longer counts) |
| MRR | 1 / rank of the first passage from the evidence |
| Fact recall | Share of expected facts present in the answer (lexical, so a lower bound) |
| Citation precision | Share of cited sources that come from the evidence |
| Citation evidence recall | Share of evidence groups that are cited |
| Correct / false abstentions | Abstained when it should / when it should not have |
| 'Partly answered' on full answers | The over-eager partial flag seen in Milestone 6 |
| Forbidden facts | Answers that used the wrong year's figure, etc. |
| Latency p50 / p90 | Retrieval, model prompt reading (prefill), model writing (decode), total |

Known limits: retrieval scores vary by about 2 points between identical runs, because the
approximate vector index is rebuilt each run; fact matching is lexical (a correct paraphrase can be missed, and short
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

## Milestone 7b: retrieval

Three changes, each measured with retrieval-only runs (no model needed):

1. **Stricter metric.** Page-level recall@5 was 95%, but the passage actually holding the
   answer was in the top 5 for only 86% of the evidence. This corrects a 7a reading:
   `ni-04`, `rg-06` and `rg-10` were not the model ignoring a good passage. The
   retrieved chunk was from the right page but not the right part of it.
2. **Line-end hyphens rejoined** in the cleaner ("recommenda-/tion" becomes
   "recommendation"; "high- or low-" and compounds written with a hyphen elsewhere on the
   page keep it). Small effect on vector search (strict MRR 78% to 79%, strict recall@10
   97% to 99%); it matters for keyword search and for the text the model reads.
3. **Hybrid search** (on by default, `RETRIEVAL_HYBRID`). A keyword search over the
   stored English full-text index, scored by the rarity of each matching word (an IDF
   sum computed in SQL, since Postgres' own ranking ignores rarity), merged with the
   vector ranking by reciprocal rank fusion (k = 60). It adds 1 to 9 ms.

| Strict metric | 7a baseline | + hyphen fix | + hybrid |
|---|---|---|---|
| Recall@5, own documents | 86% | 86% | **99%** |
| Recall@5, whole library | not measured | 84% | **95%** |
| MRR, own documents | 78% | 79% | **88%** |
| MRR, whole library | not measured | 77% | **87%** |

Strict recall by number of passages with hybrid search (two runs agreed within 2 points):

| k | 1 | 2 | 3 | 4 | 5 | 6 | 7+ |
|---|---|---|---|---|---|---|---|
| Own documents | 77% | 86% | 90% | 95% | 99% | 99% | 100% |
| Whole library | 75% | 88% | 91% | 93% | 95% | 100% | 100% |

Rejected: smaller chunks (250/50 and 200/40 tokens) scored 93-95% strict recall@5
against 99% at 350/60, so the chunk size stays. `top_k` stays 5: 4 passages would lose
4 points of recall, and 6 only helps whole-library searches at the cost of a longer
prompt (the model's prompt reading is already 4.3 s at p50). That trade-off is measured
with the model in 7c.

Remaining misses: `x-04` (all top passages come from one of the two documents) and, in
whole-library mode, `rg-04` and `rg-06`. A per-document balance for multi-document
questions would fix `x-04` but add noise to single-document questions when the whole
library is selected; it is left for 7d, where conversations decide the scope.

Note: documents uploaded before 7b keep the old, unjoined text until they are uploaded
again.

### Answers with 7b (2026-12-09, M1 Pro, run in two parts: `7b-part1`, `7b-part2`)

| Metric | 7a baseline | 7b |
|---|---|---|
| Correct outcome (all 59) | 81% | **90%** |
| Fact recall | 82% | **93%** |
| Citation precision | 96% | 98% |
| Citation evidence recall | 96% | 98% |
| Correct abstentions | 100% | 100% |
| False abstentions | 13% | **6%** |
| 'Partly answered' on full answers | 6% | 4% |
| Partial questions flagged partial | 60% | **80%** |
| Answers using a forbidden fact | 0% | 0% |
| Total time p50 | 5.9 s | 4.9 s |
| Model reading the prompt p50 | 4.3 s | 3.3 s |
| Prompt tokens p50 | 2,122 | 2,109 |

The run was split in two with a cool-down between the parts, so part of the speed gain
may come from a cooler (less throttled) chip; prompt length is unchanged.

Fixed by better retrieval: `ni-03`, `ni-04`, `ni-12`, `rg-03`, `rg-07` (now answered),
`rg-04` (the confidently wrong answer is gone), `rg-10` (now a correct partial answer).

Still wrong, all with the answer passage retrieved (strict recall@5 = 100%), so these are
for 7c:

- `ni-10`, `ni-14` (regressions) and `rg-06`: the passage holding the answer was in the
  top 5 (for `ni-10` and `ni-14` at rank 1), but the model said it couldn't find it.
  Different passages around it change the model's behaviour.
- `rg-02`: a correct, complete answer with all three figures, flagged "partly answered"
  (over-eager partial detection).
- `lec-10`: the mid-line "Not covered by the documents:" bug.
- `x-04`: one document dominates the top 5 (retrieval, deferred to 7d).

## Milestone 7c: answer quality

Targets: every item still wrong after 7b.

| Item | Problem | Change |
|---|---|---|
| `lec-10` | "Not covered by the documents:" written mid-line was not recognised, so the answer showed as complete with the note in its text | The note is recognised anywhere; uncited sentences such as "X is not specified in the sources" also mark a partial answer and move to the "not covered" note |
| `rg-02` | Complete answer flagged "partly answered" (an empty "Not covered" note) | Notes that name nothing ("none", "N/A", empty) are ignored |
| `ni-10`, `ni-14`, `rg-06` | Answer passage given to the model, which still said it couldn't find it | Prompt rewritten: refuse *only if no source answers any part* (the old rule could be read as "refuse if any part is missing"); read every source, including the last, tables and broken lines; the question now comes before and after the sources |
| `x-04` | One document filled the top 5; the other half of the question was never seen | When the question names a selected document (a distinctive word of its filename, e.g. "Ragas", "NIST"), the best passage for the part of the question naming it is searched in that document and swapped in for the lowest-ranked passage of a document with more than one |

New metric: **strict recall of the passages given to the model** (exactly the top 5
after every retrieval rule). Retrieval-only results with the 7c rules:

| | 7b | 7c |
|---|---|---|
| Passages given to the model, own documents | 99% (`x-04` half missing) | **100%** |
| Passages given to the model, whole library | 95% | 96% |

Still missing in whole-library mode: `rg-04`, `rg-06` (the best Ragas passage for
these questions is not the one holding the answer; requiring it for single-part
questions was tried and measured no gain, so it was reverted).

### Answers with 7c (2026-12-09, M1 Pro, runs `7c3-part1` and `7c3-part2`)

| Metric | 7a baseline | 7b | 7c |
|---|---|---|---|
| Correct outcome (all 59) | 81% | 90% | **97%** |
| Fact recall | 82% | 93% | **100%** |
| Citation precision | 96% | 98% | 96% |
| Correct abstentions | 100% | 100% | 100% |
| False abstentions | 13% | 6% | **0%** |
| 'Partly answered' on full answers | 6% | 4% | 4% |
| Partial questions flagged partial | 60% | 80% | **100%** |
| Answers using a forbidden fact | 0% | 0% | 0% |
| Total time p50 (part 1 / part 2) | – | 6.3 s / 3.1 s | 7.6 s / 4.9 s |

How the prompt changes were settled (each a separate run):

1. **Question before and after the sources** fixed the false abstentions: with the
   question only after the sources (`--question-first off`), `ni-10` and `ni-14` were
   refused again (false abstentions 0% vs 11% on the same 22 items). Its cost is small:
   prompt reading p50 6.2 s vs 5.9 s on those items (about 5%). The slowdown since 7b
   was mostly machine state (heat), not the layout.
2. That layout made the model add notes about details the question did not ask for
   (`ni-15`, `x-02`). A rule phrased as a prohibition did not help; a rule phrased as an
   instruction ("if the sources answer every part of the question, end your answer
   there") fixed `ni-15` without losing any genuine partial answer.

Remaining (2 of 59), both the model's judgement rather than Enoch's code:

- `x-02`: complete, correct answer plus a note that the documents do not detail "the
  content or structure" of the task.
- `rg-06`: a reading error. The paper gives one figure for two dimensions ("for
  faithfulness and context relevance ... around 95%"); the model reports the two other
  figures correctly but says the context-relevance figure is missing.

Not done on purpose: no prompt rule written for these two items. With 59 questions,
rules aimed at single items would raise the score without making Enoch better on new
documents. A larger model is the general remedy for reading errors.

## Milestone 7d: follow-up questions

8 `follow_up` items: a vague question ("How is the first one computed?", "And the year
before?", "Is it open book?") after one earlier turn, including one the documents cannot
answer. Two ways of using the conversation were compared (2026-12-09, M1 Pro):

- **rewrite**: one extra model call rewrites the follow-up as a standalone question,
  which is used for search and for the answer prompt;
- **context**: no extra call; the previous question is added to the search query and the
  earlier turns are shown to the model (citation markers removed).

| | rewrite | context | rewrite, whole library | context, whole library |
|---|---|---|---|---|
| Correct outcome (8) | 4 | **8** | 6 | **8** |
| Answer passage given to the model | 100% | 100% | 86% | **100%** |
| Correct abstention (`fu-08`) | no | **yes** | no | **yes** |
| False abstentions | 0% | 0% | 14% | **0%** |
| Total time p50 | 6.3 s | **4.6 s** | 8.0 s | **5.9 s** |

**Context mode is the default** (`FOLLOWUP_MODE=context`). Rewriting failed in two ways:
it copied facts from the earlier answer into the new question (`fu-08`: "Is the exam on
14 January 2027 at 9:00 in room B204 open book?"), so the model restated them and
reported a partial answer instead of refusing; and the answers to rewritten questions
picked up unnecessary "not covered" notes. It also costs about 1 s per follow-up.

Retrieval only, with the whole library searched: ignoring the conversation gives the
model the answer passage for 57% of follow-ups; adding the previous question to the
search gives 100%.

Answer-key fix: `fu-02` and `rg-04` now accept "inferred" as well as "supported"
(the Ragas paper uses both for the same step); context mode's `fu-02` answer was correct.

## Reasoning gate (before 7e): reasoning from the documents

Enoch may now reason with what the documents say: calculate, compare, answer "what if"
questions, give arguments and ideas. Facts still come only from the documents. Reasoning
goes in a separate "Reasoning:" section and each point cites the facts it builds on.

Checks added in `app/generation/calc.py` and `citations.py`:

- calculations written as `{{calc: ...}}` are computed by the backend (no `eval`), and
  only numbers from the passages or the question may be used;
- arithmetic the model writes by hand is checked to the precision it is written with;
- **every number in an answer** must come from the passages, the question, earlier
  turns, or a calculation shown in the answer (percentages, thousand/million scaling and
  rounding allowed);
- a failed check gets one retry with the problem named; if it fails again, only the
  sentences with the bad number or sum are removed, and the answer is withheld only if
  nothing cited remains.

12 `reasoning` items were added (sums, differences, shares, a growth comparison,
hypotheticals with numbers given in the question, arguments, ideas, a weighted grade);
79 items in total. `nw-13` (net profit) may also be a reasoned partial answer, but no
figure may be called net profit.

### Answers (2026-12-14/15, M1 Pro, run in two halves: `--only ni- rg- x-` and `--only nw- lec- fu- rs-`)

| | 7c/7d | reasoning gate |
|---|---|---|
| Correct outcome, all items | 97% (65/67) | **95% (75/79)** |
| Correct outcome, the 67 earlier items | 65/67 | 64/67 |
| Correct outcome, reasoning items | – | **11/12** |
| Fact recall | 100% | 100% |
| False abstentions | 0% | 0% |
| Answers using a forbidden fact | 0% | 0% |
| Answers retried after a failed check | – | 2 of 79 (`rs-07`, `rs-11`) |

Misses: `ni-15`, `x-01` (notes about details the question did not ask for), `rg-06`
(the known misreading from 7c), and `rs-11`, whose first answer said 28.5 million where
its own working gave 28.6. The number check caught it; after the retry the wrong
sentences were removed and the remaining answer (69.8 − 41.2 = 28.6) is correct, but a
leftover note made it partial. `rs-07` (ideas) also had one sentence removed: an exact
"25%" where the report says Spain grew by "roughly a quarter".

What went wrong on the way, for the record: the first version of the rules made the model
end almost every answer with "Not covered by the documents: None. The question is fully
answered…", which counted as partial (52% correct outcome). Notes that say nothing is
missing, or that a figure "can be calculated", are now ignored, and the prompt shows a
plain-lookup example without reasoning.

Limitation: the 4B model still prefers doing arithmetic by hand to writing
`{{calc: ...}}`; the checks above make that safe, not the model.

## Milestone 7f: judgement questions

Questions such as "who is the fastest swimmer?" or "which club was the most successful?"
ask for a judgement the documents never state. Enoch should pick a measure the documents
give facts for (a time, a medal count, revenue), name it, and answer by it; with no such
facts (the "best coach" trap) it must still refuse.

Benchmark: a fictional swim-meet results document (`riverside-invitational-2026-results.pdf`,
4 pages; no "fastest swimmer" or "MVP" stated) and 10 `judgement` items, `jd-01`…`jd-10`
(89 items in total). Times written as m:ss.xx now count as one value in the number and
arithmetic checks (2:03.45 → 123.45 s), so time gaps can be calculated and verified.

**What did not work:** a general prompt rule for judgement questions, plus an example,
added to the system prompt for every question. On the 4B model, older items regressed
(`nw/lec/fu/rs` 1 → 13 misses, `ni/rg/x` 3 → 5): unasked "not covered" notes came
back, and the model copied the new rule's wording into one answer. Judgement items still
refused. The system prompt was restored to the committed version.

**What is kept:** a short judgement instruction placed next to the question, **only when
the question contains a judgement word** (fastest, best, MVP, "most successful",
"counts the most"…), matched by a pattern in `prompts.py` (`is_judgement_question`).
Every other question gets exactly the prompt behind the reasoning-gate results.

**Scoring change:** for judgement items, key facts must appear in the direct answer
(before "Reasoning:"). Otherwise a reasoning list naming every option (40%, 35%, 25%)
rescued a wrong verdict (`jd-08`).

### Answers (2026-12-16, M1 Pro, two halves: `--only ni- rg- x-` and `--only nw- lec- fu- rs- jd-`)

| | reasoning gate | 7f |
|---|---|---|
| Correct outcome, the 67 earlier items | 64/67 | 64/67 |
| Correct outcome, reasoning items | 11/12 | 9/12 |
| Correct outcome and facts, judgement items | – | 6/10 |
| Evidence recall@5 | 100% | 100% |
| Answers using a forbidden fact | 0% | 0% |

Judgement items answered: fastest swimmer (Varga, 22.41, compared against every event),
most successful club (by total medals), three time gaps (0.65, 0.22, 0.71 s), and the
"best coach" trap refused.

**Known limits of Version 1 (accepted by Daniel, 2026-12-16):**

- `jd-02` MVP: refused. Judging it means adding up wins across two pages (Ruiz three
  finals, Varga two); the 4B model does not attempt it.
- `jd-09` most successful campaign: refused. The two candidates have measures that do
  not compare directly (310,000 cups avoided vs 9 of 12 workshops sold out).
- `jd-07` most important market: France is correct, but a "However…" note made it partial.
- `jd-08` heaviest assessment: answered "final exam, 35%" (wrong: group project, 40%).
- `rs-06`, `rs-07` (arguments, ideas): good answers marked partial by "no cost data"
  notes. Their prompt is unchanged from the reasoning gate; rs-07 also failed in earlier
  runs, so this is most likely run-to-run variation (not measured).
- `rs-11`: withheld after a failed calculation check (the known miss from the reasoning gate).

Planned in Milestone 8: route each question to its own prompt (lookup, judgement,
brainstorm) and answer judgement questions in two steps (extract a checked table of
candidates and facts, then judge from the table).

## Milestone 8a: question routing

Each question is routed before generation (`route_question` in `prompts.py`, keyword
patterns, no extra model call) and gets its own short instruction next to the question:

- **lookup**: no instruction (exactly the prompt behind the earlier results);
- **judgement** (fastest, best, MVP, "most successful", "counts the most"…): the 7f hint;
- **brainstorm** (suggest, ideas, arguments for/against, pros and cons, "ways … could"):
  build each idea on cited facts, no notes about data the question did not ask for. A
  brainstorm answer is not marked partial because of such a note (the note is kept).

The router has its own labelled set (`tests/unit/test_router.py`): all 89 benchmark
questions (`mode` field, default lookup / judgement by item type) and 18 extra
questions (Daniel's two real questions, phrasings easy to misroute). It caught two
errors, both fixed: `nw-06` ("which risks does the board *consider* the most
significant") had been given the judgement hint in 7f, and "ways the club could…" was
not recognised. 107/107 now; the set was written and used to fix the router by the
same person, so this shows consistency, not independent accuracy. New eval metric:
questions routed to the expected mode.

Also fixed: after a failed check, the retry note said "write every calculation inside
{{calc: ...}}" and the model copied the `...` literally (`rs-11` withheld as
`invalid_calculation`). The note now describes the format in words, and on the last
attempt a calculation that cannot be computed removes only its sentence.

### Answers (2026-12-16, M1 Pro: `--only rs- jd- nw-06`, then `--only rs-`)

| | 7f | 8a |
|---|---|---|
| Reasoning items | 9/12 | 11/12 |
| `rs-06`, `rs-07` (brainstorm) | partial | answer |
| Judgement items | 6/10 | 6/10 |
| Questions routed as expected | – | 100% |
| Answers using a forbidden fact | 0% | 0% |

The brainstorm hint alone did not stop the notes; the backend rule is what made
`rs-06`/`rs-07` full answers. `rs-11` is no longer withheld and its answer is correct
(28.6 million), but after the retry the model repeats the sum and adds a note about the
rejected 28.5, which counts as partial. Accepted as a known miss rather than adding a
rule for one item. Lookup prompts are unchanged, so the earlier 67 items were not rerun;
a full run follows at the end of Milestone 8.

## Milestone 8b: judgement in two steps, and a model change

**Two-step judgement (built, now off by default).** Step A asks the model for the
relevant facts as JSON (Ollama `format` with a schema, temperature 0, thinking off); each
row is checked against the passage it cites (the candidate's name and every number must be
there; failing rows are dropped); step B judges from the checked facts only, grouped by
candidate. With no usable facts, the single-step prompt is used. On qwen3:4b-instruct it
did not fix the judgement limits: the 4B still refused the MVP question with 15–18
checked facts in hand, and a firmer "judge it yourself" instruction made it refuse more.

**Model comparison** (same code; `--only jd- rs-`, 22 items, then the rest):

| | qwen3:4b-instruct | qwen3.5:9b (thinking off) | gemma4:12b (thinking off) |
|---|---|---|---|
| Judgement + reasoning (22) | 18/22 | 22/22 | 21/22 |
| "Best coach" trap refused | yes | yes | **no**: named a club as the best coach |
| Total, median (jd/rs) | 15.6 s | 20.1 s | 22.2 s |
| Reading the prompt, median | 4.2 s | 10.7 s | 15.4 s |
| Download | 2.9 GB | 6.6 GB | 7.7 GB |

Gemma was stopped there: a confident wrong answer on the trap rules it out.

**Decision (Daniel, 2026-12-17): qwen3.5:9b with thinking off** (`OLLAMA_MODEL=qwen3.5:9b`,
`OLLAMA_THINK=false`; `null` sends nothing, for models without thinking). Memory pressure
during `make dev`: mostly green, sometimes yellow, never red.

Two changes made after reviewing the 9B's answers (general, not 9B-only):

- An answer whose every sentence only says the documents lack something, cited or not,
  is a refusal (`fu-08`: "The provided documents do not state whether the exam is open
  book [S1][S2]."). A sentence that also gives what the documents do say keeps the answer.
- `ni-17` and `fu-08` also accept an honest partial (what the document states, and what is
  missing), as `nw-13` already did. Changed after seeing the 9B's answers, so the
  benchmark is less independent for these two items.

Three traps were added (`jd-11` best referee, `jd-12` most popular coffee, `jd-13` best
student), all "no facts about this kind of thing" → 92 items.

### Answers, qwen3.5:9b (2026-12-17, M1 Pro, three runs: `--only ni- rg- x-`, `--only nw- lec- fu-`, `--only rs- jd-`)

| | qwen3:4b-instruct (7f/8a) | qwen3.5:9b |
|---|---|---|
| Correct outcome, all items | – | 92/92 |
| Earlier 67 items | 64/67 | 67/67 |
| Reasoning | 11/12 | 12/12 |
| Judgement: outcome, key facts in the verdict | 6/10, – | 10/10, 9/10 |
| Traps refused | 1/1 | 4/4 |
| Answers using a forbidden fact | 0% | 0% |
| Total time, median (lookups) | ~7–9 s | ~11–16 s |

"Correct outcome" counts answer / partial / refusal; read the facts column too. `jd-02`
(MVP) has the right outcome but a wrong verdict: the 9B counted Mateo Varga's second
place in the 100 m freestyle (won by Owen Pike) as a win.

**Step A on the 9B** (`--two-step on` vs `off`, `jd-`): same outcomes; step A gave a usable
table for 4 of 10 judgement items (none for the MVP question; `jd-08`'s rows all failed the
checks) and added 8–19 s. The apparent gain on `jd-08` came from the single-step fallback,
i.e. run-to-run variation. **Step A is off by default** (`JUDGEMENT_TWO_STEP=false`) and
kept for weaker models (V1.5).

**Tighter judgement instruction** (single step): "only a first place (listed as 1.) is a
win; check each placing", "compare the numbers carefully, and give the deciding number or
time in your first sentence". Three seeds (42, 7, 123; new `--seed` option):

| Item | seed 42 | seed 7 | seed 123 |
|---|---|---|---|
| `jd-01` fastest swimmer | correct | correct | correct |
| `jd-02` MVP | Ruiz, but "4 wins" (3) | "cannot be determined" | Varga, "three wins" |
| `jd-08` counts the most | final exam 35% | same | same |

Traps still refused. Kept: it fixed `jd-01` and harmed nothing.

**Thinking on** (`jd-02`, `jd-08`, two seeds; 2,048 output tokens, 8,192 context): every
answer used all 2,048 tokens on thinking (90–103 s) and returned no text (`empty_answer`).
Not usable on this laptop; **thinking stays off** (Daniel's rule: only if the 9B falls
short and thinking fixes it).

**Known limits of qwen3.5:9b in V1:** `jd-02` (reads placings in a results table
unreliably) and `jd-08` (picks the final exam, 35%, over the group project, 40%, in all
three seeds). Three seeds can show instability, not prove stability. A hosted model for
V1.5 must run the full benchmark, including these items.

## Milestone 8c: several documents and broad questions (retrieval only)

Daniel's choice: all four kinds of multi-document question (ask across without naming,
compare, per-document answers, broad "list every…" questions), **without an extra model
call** (search and the instruction only).

- **Routing** now counts the selected documents. **compare**: two or more selected and
  wording such as "these documents", "both", "compare", "each document", "in common",
  "these two documents". **broad**: "list / name / give / show / what are + all / every",
  "for each", "each of the", "all of the". (Bare "all the" and "every" were too loose:
  `rs-04`, "if Northwind opens all the cafes…", would have become broad.)
- **compare**: every selected document gets passages, and they **take turns** by rank (a
  fair share: one long document filled 4 of 5 slots in `md-03`); up to 2 passages per
  document, 5 to 10 in all. Instruction: answer document by document, name each, say in
  one sentence if a document has nothing, keep each part to two or three sentences. A
  sentence that a document has nothing on it does not mark the answer partial.
- **broad**: 10 passages; instruction to go through all the sources.
- Context 4,096 → 8,192 tokens (room for 10 passages; lookups still get 5, same prompt).
  Compare and broad answers get 1,024 tokens (lookups 512): at 512, `md-03` and `md-04`
  stopped mid-sentence. Answers stopped at the token limit are now logged and flagged in
  the eval ("answer cut off at the token limit"), from Ollama's `done_reason`.
- Benchmark: `md-01`…`md-05` (no document named), `br-01` (one point per NIST
  trustworthiness characteristic, pages 19–23), `br-02` (every final with its winner);
  `nw-05` ("List all the marketing campaigns…") relabelled broad → 99 items.

### Answers (2026-12-18, qwen3.5:9b; runs `8c-tokens`, then `8c-brief` for `md-`)

| Item | Result |
|---|---|
| `md-01`, `md-02`, `md-05`, `nw-05` | correct |
| `md-04` (what is each of 3 documents about) | correct, 349 tokens (was cut off at 1,024 before the brevity line) |
| `md-03` (how do Ragas and NIST approach evaluation) | complete; its Ragas part comes from the paper's introduction (pages 1–2), not the method page with "faithfulness": a vague question retrieves the introduction. Accepted |
| `br-01` (each trustworthiness characteristic) | **known limit**: the 10 passages are mostly the overview pages, not each characteristic's own section; finding those needs one search per characteristic, i.e. a model call (declined: +10–20 s on ~30 s) |
| `br-02` (every final) | **known limit**: men's 200 m IM given to Ruiz instead of Menon, where a passage boundary cut the line |

Compare and broad questions take about 22–60 s (median ~30 s), mostly reading prompts of
~3,000 tokens.

**A systematic weakness of qwen3.5:9b: placings in results lists** ("1. X; 2. Y"). Three
times so far: `jd-02` (a second place counted as a win), `br-02`, and `md-04` before the
brevity line ("Owen Pike won the 200 m freestyle", he was second). These three items are
the test cases for any future model or hardware change, together with `br-01` for a
possible "deep research" mode with sub-questions.

## Milestone 8d: "Beyond your documents" (general knowledge, opt-in)

Daniel's choices: a **toggle, off by default**; the section **may fill what the documents
lack**, labelled as unverified; generated by a **separate model call**.

- Off: nothing changes (same prompt, one call). On: after the grounded answer has passed
  every check, one more call (thinking off, ≤ 300 tokens) answers from the model's own
  knowledge, told to say when it is unsure, never claim to be current, and never cite or
  invent sources. `[S1]`-style markers and "Sources:" lines are removed.
- Stored with the turn (`messages.beyond_documents`, migration `20261218090000`), shown
  apart from the answer in a dashed block: "Beyond your documents — from the model's
  general knowledge, not checked against your documents, and may be out of date". No
  citation chips; also shown under a refusal.
- **Never history or grounding:** follow-ups see only grounded answers (tested), so
  unchecked knowledge cannot become "grounded" through an earlier turn.
- Benchmark: `gk-01`…`gk-04` (toggle on) → 103 items. The grounded part is scored as
  usual; the section is listed in the report to be read by hand.

### Answers (2026-12-18, qwen3.5:9b, `--only gk-`)

Grounded part 4/4 correct (three refusals, `gk-04` answered with Lewis, 1898); section given
4/4; +8 s median for the extra call.

| Item | "Beyond your documents" (read by hand) |
|---|---|
| `gk-01` world record, men's 50 m free | **Wrong**: "César Cielo, 21.34, 2009 World Championships in Rome, short course". The record became Cameron McEvoy's 20.88 in March 2026, after the model's knowledge ends; even the old record is misstated (Cielo's was 20.91, São Paulo, December 2009, long course). It did say "as of my knowledge cutoff". |
| `gk-02` caffeine in an espresso | about 63 mg per single shot, hedged (not verified here) |
| `gk-03` who is Philip Kotler | reasonable description |
| `gk-04` AIDA | mostly repeats the documents' answer, against the "do not repeat" rule |

Conclusion: the section works as designed (separate, labelled, never cited, grounding
untouched), but its content can be confidently wrong, including about facts older than its
knowledge. Only the label and the separation protect the user; a prompt cannot fix a 9B
model's memory. `gk-01` is the clearest example of why answers are grounded by default.

## Milestone 8 summary (closed 2026-12-18)

Final run on qwen3.5:9b, all 103 items (`m8-final-1/2/3`), then `m8-tokens` after
brainstorm and judgement answers also got 1,024 tokens (`rs-07` and `jd-01` had stopped
mid-reasoning at 512; their verdicts were already correct).

| | Before Milestone 8 (qwen3:4b-instruct, 7f) | After Milestone 8 (qwen3.5:9b) |
|---|---|---|
| Correct outcomes | – | 102/103 |
| Earlier 67 items | 64/67 | 66/67 (`rg-04`: correct formula, partial by an over-careful note; passed in every earlier 9B run) |
| Reasoning | 11/12 | 12/12 |
| Judgement verdicts | ~5/10 | 8/10 |
| Traps refused | 1/1 | 4/4 |
| Multi-document and broad | – | 7/7 outcomes |
| "Beyond your documents" given when asked | – | 4/4 |
| Answers using a forbidden fact | 0% | 0% |
| Median total time (lookups / other kinds) | ~7–9 s / – | ~11–16 s / ~15–18 s |

What Milestone 8 added: question routing (lookup, judgement, brainstorm, compare, broad),
the switch to qwen3.5:9b (thinking off), judgement two-step (built, off by default),
coverage of several documents and broad questions by retrieval, longer answers where
needed, truncation flagged, cited-refusal detection, and the opt-in "Beyond your
documents" section.

**Known limits carried into Version 1** (targets for any future model, hardware or a
"deep research" mode):

- `jd-02`, `jd-08`, `br-02`: placings and comparisons in ranked results (a second place
  counted as a win; 35% chosen over 40%; a winner filled in at a passage boundary).
- `br-01`: "for each X" across separate sections needs one search per item.
- `md-03`: a vague comparison retrieves a paper's introduction rather than its method.
- "Beyond your documents" can be confidently wrong (`gk-01` once invented an old world
  record) or honestly unsure (next run); it is labelled and never used as grounding.
- Run-to-run variation in over-careful notes (`rg-04`).

## Milestone 9a: PowerPoint slides, text only

Milestone 9 is split (Daniel, 2026-12-18): **9a** text-only slides, **9b** slides with
tables, images and charts (no video).

- **Upload:** `.pptx` beside PDF (python-pptx 1.0.2, MIT; its XML parser has entity
  resolution off). Checked on the bytes before parsing: a real zip, at most 5,000 parts
  and 300 MB expanded (zip bombs), no encrypted parts, no macros (`vbaProject.bin`), and
  a clear message for old `.ppt` or password-protected files (OLE format).
- **Text:** each visible slide is a "page" with its real slide number; title first, then
  text boxes and placeholders top to bottom and left to right (groups included), then
  "Speaker notes: …". **Hidden slides are skipped.** Tables, charts and pictures: 9b.
- **One passage per slide:** the PDF chunker packs ~350 tokens and put the whole 7-slide
  test deck into one passage (citations read "slides 1, 2, 3, 5, 6, 7"). Presentations
  are now chunked slide by slide; a slide over 510 tokens is split within the slide.
- **Labels:** citations read "slide 5" / "slides 5–6" in the UI and the prompt.
- **Benchmark:** a synthetic deck (`harbour-swim-season-plan-2027.pptx`) with bullets, a
  hidden draft slide, side-by-side text boxes added right box first, a group of shapes,
  a fact only in the speaker notes, and a percentage of a total; `sl-01`…`sl-07` → 110
  items.

### Answers (2026-12-18, qwen3.5:9b, `--only sl-`)

| | one passage for the deck (`9a`) | one passage per slide (`9a-slides`) |
|---|---|---|
| Passages | 1 | 6 |
| Correct outcome | 7/7 | 7/7 |
| Fact recall | 100% | 100% |
| Answers citing exactly the right single slide | – (all cite the whole deck) | 6/6 |
| Hidden-slide salary refused (`sl-05`) | yes | yes |
| Median total time | 6.9 s | 7.0 s |

Not tested separately: decks exported to PDF (the slide-style MKT-512 lecture PDF already
behaves like one); a slide that is only a picture has no text until 9b.

## Milestone 9b-1: tables, charts and SmartArt in slides (read exactly, no model)

- **Tables:** "Table:", then one line per row, cells joined by " | ".
- **Charts:** read from the chart's own data in the file, not from its picture:
  "Chart: title", then one line per series (`category = value`). Values stored as
  fractions with a percent format are written as percentages ("45 percent", not 0.45).
  Values come from the cache saved in the file (charts linked to an outside workbook
  give the values from when the deck was last saved).
- **SmartArt:** the diagram's text from its data part, in the diagram's order (XML
  parsed with entity resolution and network access off). The test diagram is built by
  hand; a SmartArt saved by PowerPoint is still to be checked with a real deck.
- **Pictures:** not read yet (9b-2).
- **Benchmark:** a second synthetic deck (`harbour-swim-results-review-2026.pptx`) whose
  facts are only inside a table, a column chart, a SmartArt diagram and a pie chart;
  `ob-01`…`ob-07` (one must refuse: a month outside the chart) → 117 items.

### Answers (2026-12-19, qwen3.5:9b, `--only ob- sl-`, run `9b1`)

| | |
|---|---|
| Correct outcome | 14/14 (`ob-` 7/7, `sl-` 7/7: no 9a regression) |
| Fact recall | 100% |
| Citation precision | 100% |
| Strict recall@5 | 100% (MRR 96%) |
| Chart arithmetic (`ob-04`: June 1,905 − January 1,240 = 665) | correct |
| Month outside the chart refused (`ob-07`) | yes |
| Median total time | 6.7 s |

## Milestone 9b-2: pictures on slides (described by the model at upload)

- **Which pictures:** shown at least 15% of the slide's width and height (icons and logos
  skipped), identical images described once, at most 20 per deck
  (`PICTURE_MIN_SHARE`, `PICTURE_MAX_PER_DOCUMENT`, `PICTURE_DESCRIPTIONS`).
- **Safety:** decoded with Pillow only for common raster formats under 40 million pixels,
  re-encoded as PNG, at most 1024 px on the longest side; EMF/WMF/SVG skipped. Source
  markers and source tags are removed from descriptions; descriptions capped at 1,500
  characters. If Ollama is unreachable, the rest are skipped and the document is still
  made ready with its text.
- **Description prompt:** every piece of text, then each label paired with its value
  (the first probe listed a bar chart's values apart from their days), then one or two
  sentences on what the picture shows. Temperature 0, 400 tokens.
- **In the passage:** after "Picture (described by the model, not checked against the
  slide):", before the speaker notes. A slide that is only a picture becomes searchable.
- **In answers (Daniel, 2026-12-19):** numbers from descriptions count as grounded; any
  citation built on a description is marked `from_picture` (kept in saved chats), and the
  answer shows a note asking the reader to check that slide.
- **Benchmark:** results deck slide 6 (a drawn bar chart, Mon 18 / Tue 25 / Wed 31, plus a
  small logo below the threshold) and slide 7 (a poster, no slide text); `ob-08`…`ob-10`
  → 120 items.

### Vision probe (2026-12-19, `scripts/probe_vision.py`, qwen3.5:9b, M1 Pro)

One drawn 960×540 slide picture: accepted by Ollama, 5/5 planted facts read, 5.2 s,
552 prompt tokens. Values were listed apart from their labels, which led to the
label/value pairing step in the prompt.

### Answers (2026-12-19, qwen3.5:9b, `--only ob- sl-`, run `9b2`)

| | |
|---|---|
| Correct outcome | 17/17 |
| Picture items (`ob-08` Tuesday = 25, `ob-09` 13 March 10:00) | 2/2, both flagged `from_picture` |
| Logo below the size threshold refused (`ob-10`) | yes, "HSC-77" never appears |
| Fact recall | 96% (`ob-04` wrong, see below) |
| Citation precision | 100% |
| Median total time | 6.6 s |

**`ob-04` (not picture-related):** correct in `9b1`; in `9b2` the model named May (1,720)
as the highest month while listing June = 1,905 in its own reasoning. The arithmetic
check passed because 1,720 − 1,240 = 480 is correct: the check verifies calculations,
not the premise they start from. Same weakness as `jd-02`, `br-02` (picking the top
item in a list of numbers).

### ob-04 follow-up: answers that correct themselves (2026-12-19)

Three seeds (`ob04-s1`…`s3`): the **direct answer was wrong in 3/3** ("May, 1,720,
+480"); seeds 2 and 3 corrected themselves further down ("Wait, checking again: June =
1905", "Correction: June…") and were scored correct because "June" and "665" appeared
somewhere in the text. Two changes (Daniel, 2026-12-19):

- **Scoring:** reasoning items, like judgement items, count key facts only in the direct
  answer (before "Reasoning:").
- **Self-correction retry:** an answer that changes its result midway ("Wait, …",
  "Correction:", "my previous answer was incorrect", "let me correct", "checking again",
  "on second thought") gets the single retry, asked to give the checked result first and
  stay consistent. Still self-correcting after the retry: kept (its facts passed every
  check) and logged. Reported as "Answers retried after correcting themselves midway".
  Seen in 5 of 382 answers since 17 December (ob-04 ×2, rs-05, jd-02, jd-08). It cannot
  catch a wrong maximum stated without a correction (seed 1, run `9b2`).

Run `selfcorr` (`--only ob- rs- jd-`, 35 items): **34/35 outcomes**; reasoning facts 100%
under the stricter scoring; ob-04 correct (June, +665) with no retry needed; no
self-correction retries triggered. Misses: rs-10 marked partial by a note saying the 2026
figure "must be calculated" → the note rule now also accepts "must / has to / needs to be
calculated" (it already accepted "can be calculated"). jd-02 (refused the MVP this time)
and jd-08 (first sentence 35%, reasoning says 40 is larger: a contradiction with no
marker) stay known limits.

## Version 1 final run (2026-12-19, qwen3.5:9b, M1 Pro, two halves)

Runs `v1-final-a` (`--only ni- rg- x- nw- lec- fu-`, 67 items) and `v1-final-b`
(`--only rs- jd- md- br- gk- sl- ob-`, 53 items) on commit `af283ab`.

| | Result |
|---|---|
| Correct outcome | **119/120** (A 66/67, B 53/53) |
| Earlier items (Milestones 1–7) | 66/67 (`rg-04`: over-careful note, as in the M8 final run) |
| Reasoning (`rs-`), scored on the direct answer | 12/12 |
| Judgement verdicts | 8/10 (`jd-08` wrong, 35% over 40%; `jd-02` says the MVP can't be determined, then names Elena Ruiz by meet records while miscounting wins: Owen Pike and Ravi Menon won events it says they didn't) |
| Traps (`jd-10`…`jd-13`) | 4/4 refused |
| Several documents / every item (`md-`, `br-`) | 7/7 outcomes; `md-03` thin (wrong passage, 1 sentence removed), `br-01` facts 40%, `br-02` facts 86% (known limits) |
| Slides (`sl-`, `ob-`) | 17/17; picture items 2/2, logo refused |
| "Beyond your documents" given | 4/4, checked by hand: `gk-01` wrong (Cielo, 21.34, Rome 2009, "short course"; the record before March 2026 was Cielo's 20.91, São Paulo, December 2009, long course; current: McEvoy, 20.88, March 2026); `gk-02` matches the USDA figure (about 63 mg per 1 oz shot); `gk-03` broadly right; `gk-04` repeats the documents' answer |
| Forbidden facts | 0% |
| Strict recall@5 | 99% (A), 95% (B: broad and multi-document questions) |
| Retries | arithmetic 1 + 1 (`ni-12`, `md-03`); self-correction 1 (`ob-04`: first answer corrected itself, the retry gave June, +665 directly) |
| Median total time | 14.4 s (A), 13.5 s (B); p90 18.1 s / 32.4 s |

Accepted as honest outcomes: `ni-17` and `fu-08` (honest partial instead of refusal,
allowed since 8b). Citation precision is lower in half B (87%) because brainstorm and
document-by-document answers cite more passages than the answer key lists (`rs-06`,
`md-01`, `md-05`), not because cited passages are missing.

**Known limits for Version 1:** placings and maxima in ranked results (`jd-02`, `jd-08`,
`br-02`; `ob-04` without a self-correction), per-item search for "for each" questions
(`br-01`), vague comparisons (`md-03`), unreliable general knowledge (labelled),
run-to-run variation in notes (`rg-04`), citations that prove a passage exists but not
that it supports every clause.

## Milestone 10, step 1: cross-encoder reranker (2026-12-20, M1 Pro, retrieval only)

The best 20 merged candidates (vector + keyword, RRF) are re-scored by a cross-encoder
before near-duplicate removal and the per-document rules (`app/retrieval/reranker.py`,
`RERANKER_MODEL`, `RETRIEVAL_RERANK_CANDIDATES`). Compared on all 120 items,
`--retrieval-only`, commit with the reranker off by default. Runs `rr-base-1`,
`rr-base-2`, `rr-minilm`, `rr-bge` (own documents) and `rr-lib-base`, `rr-lib-minilm`,
`rr-lib-bge` (`--all-documents`).

Own documents:

| | Strict recall@5 | Strict MRR | Strict recall@1 | Passages given to the model | Rerank p50 / p90 |
|---|---|---|---|---|---|
| No reranker (run 1) | 96% | 85% | 73% | 98% | – |
| No reranker (run 2) | 96% | 86% | 74% | 98% | – |
| ms-marco-MiniLM-L6-v2 | 94% | 87% | 76% | 95% | 42 / 144 ms |
| bge-reranker-base | 96% | 89% | 78% | 96% | 111 / 793 ms |

Whole library:

| | Strict recall@5 | Strict MRR | Strict recall@1 | Passages given to the model | Rerank p50 / p90 |
|---|---|---|---|---|---|
| No reranker | 92% | 83% | 72% | 95% | – |
| ms-marco-MiniLM-L6-v2 | 90% | 85% | 75% | 93% | 140 / 152 ms |
| bge-reranker-base | 93% | 87% | 78% | 94% | 811 / 902 ms |

Run-to-run variation is small: the two identical baseline runs differ on 3 items, MRR
only. No passage was cut at the 512-token limit.

- **MiniLM:** worse. It loses the answer passage for three Ragas term and formula
  questions (`rg-03`, `rg-04`, `rg-07`); it gains `md-04`.
- **bge-reranker-base:** better order (strict MRR +3–4 points, answer passage first
  78% vs 73–74%; library mode gains `rg-04` and half of `md-03`), but two items no longer
  get their answer passage in either mode: `fu-02` (the search text is the previous
  question plus "How is the first one computed?"; the reranker cannot resolve "the first
  one" and moves the page 3 passage from rank 3 to 7) and `br-01` (known limit; the
  baseline's passage was at rank 10 of 10). It adds about 0.8 s with 20 candidates and
  about 1.1 GB of weights.

**Decision (Daniel, 2026-12-20): both rerankers off by default.** The rule was to keep a
reranker only if strict recall@5 or MRR improves beyond noise *and* the passages given to
the model don't drop; bge-reranker-base meets the first, not the second. With answers at
119/120, a full answer run could at best tie the baseline, so it was not run. The code
stays (`RERANKER_MODEL=bge` to try it again, e.g. with a larger library). `fu-02` stays a
known limit; rewriting follow-ups was already measured and rejected in 7d.

## Milestone 10, step 2: claim-level support check (2026-12-20)

Does a cited passage actually back its sentence? The citation checks prove that every
`[S#]` names a passage the model was given and that every number is grounded, not that
the passage says what the sentence says.

**Labelled set** (`data/evaluation/support_pairs.json`, built by
`python -m app.evaluation.support_eval build --runs support-a support-b`; references and
claim text only, passages are read from the git-ignored runs). Runs `support-a` and
`support-b` (all 120 items, qwen3.5:9b, reranker off) recorded each prompt source:
120/120 correct outcomes. 197 cited claims (sentences or list lines, a list's lead-in
prefixed): 160 supported, 1 real error (`jd-08-c1`: "the final exam counts the most,
35%"; the group project is 40%), 36 `not_checkable` (11 statements about what the
documents lack, 12 numbers Enoch calculated, 13 brainstorm ideas). One deliberately
unsupported pair per claim: 53 cited to another passage of the same answer (`swap`), 41
with a number or name changed (`altered`), 62 with a claim from another question
(`other_item`); 5 ambiguous pairs excluded. Labels drafted by Claude; a 30-pair sample is
for Daniel's review.

**Scorers** (317 scored pairs; AUC = chance that a supported pair scores above an
unsupported one; "caught" = unsupported pairs below the threshold that flags 2% of
supported ones):

| Scorer | AUC | Caught at 2% | swap | altered | other | ms/claim (M1 Pro GPU) |
|---|---|---|---|---|---|---|
| Word overlap | 0.908 | 69% | 0.982 | 0.675 | 1.000 | ~0 |
| NLI small (nli-deberta-v3-small), whole passage | 0.703 | 18% | 0.783 | 0.646 | 0.676 | – |
| NLI small, best single sentence | 0.756 | 13% | 0.804 | 0.719 | 0.745 | – |
| NLI small, window | 0.853 | 32% | 0.915 | 0.730 | 0.886 | 44 |
| NLI base (nli-deberta-v3-base), window | 0.894 | 42% | 0.942 | 0.780 | 0.928 | 54 |
| Mean of overlap and NLI base | 0.934 | 73% | 0.987 | 0.768 | 0.998 | ~54 |

- NLI on a whole passage says "neutral" even when the passage holds the exact sentence
  (0.997 neutral; 0.972 entailment on that sentence alone): the models were trained on
  short premises. Single sentences lose context ("Northwind's Student Pass" vs "- Student
  Pass: ..."). The **window** premise (the passage's first sentence and its five sentences
  sharing the most words with the claim, in order) works best. Sentence splitting joins
  wrapped PDF lines and keeps decimals.
- 15 of the 41 altered claims are already caught by the existing number check; on the
  other 26, NLI base reaches 0.785 against 0.680 for overlap.
- The real error `jd-08-c1` (right facts, wrong conclusion) is caught by no scorer at a
  usable threshold: NLI base gives it 0.001, but correct sentences score that low too (its
  2% threshold is 0.0003); overlap gives it 0.63.
- Memory with both NLI models loaded: process peak 1.26 GB, PyTorch on the GPU 1.45 GB;
  swap was already 9–16 GB during answer runs.

**Decision (Daniel, 2026-12-20): word overlap only, shown in the answer trace, no warning
on the answer** (`check_claims`, threshold 0.5). NLI's gain (+0.03 AUC, better on changed
names) does not justify ~1 GB on a Mac that is already swapping, and no scorer catches
Enoch's real error class. Rules: brainstorm answers, statements about what the documents
lack, list lead-in lines and sentences with a number found in none of the answer's
passages (calculations, checked by the number check) are not compared; a list line is
scored without its lead-in. On the 197 real claims: 149 compared, 1 false flag
(`br-01-c2`), 34 of 36 `not_checkable` skipped. Through the same rules: 41 of 53 swapped
citations flagged; other-item and altered claims with numbers are skipped as
calculations, which the number check removes in real answers. Eval runs now report cited
sentences checked and those below the threshold.

## Milestone 10, step 3: small-to-big context (2026-12-21)

After the passages are chosen and fitted into the prompt, the chunks just before and
after the best two are added in reading order, using only the budget left over (a
retrieved passage is never pushed out); the ~60 tokens consecutive chunks share are cut
(`app/retrieval/neighbours.py`, `CONTEXT_NEIGHBOURS`, `CONTEXT_NEIGHBOUR_PASSAGES`).
New eval metric: strict recall of everything in the prompt (neighbours included).

| Run | Items | Neighbours added | Outcomes | Facts | Prompt reading mean / p90 | Total mean / p90 |
|---|---|---|---|---|---|---|
| `support-b` (off) → `s2b-targeted` (on) | 30 (`br- md- jd- ob-`) | 16, in 10 items | 30 → 29 | 86% → 92% | 9.8 → 10.2 s / 12.7 → 15.4 s | 18.2 → 20.1 s / 32.5 → 34.7 s |
| `support-a` (off) → `s2b-a` (on) | 67 (`ni- rg- x- nw- lec- fu-`) | 72, in 31 items | 67 → 67 | 100% → 100% | 11.4 → 13.4 s / 14.6 → 19.9 s | 14.5 → 16.4 s / 19.6 → 24.0 s |

- Everything-in-the-prompt recall equalled passages-given recall in both runs (94%, 100%):
  the neighbours brought in no answer text the retrieved passages lacked.
- The only gain on an item that got neighbours: `md-03` facts 50% → 100% (known to vary).
  The other differences in the targeted run were on items with no neighbours and identical
  prompts (`jd-02` facts 0% → 100%, `jd-10` refusal not recognised): model variation.
- Neighbours added a median of 703 prompt tokens (up to 1,370) where used.

**Decision (Daniel, 2026-12-21): off by default.** No measurable gain on 97 items, about
+2 s mean and +4 s at p90. Kept as a setting (`CONTEXT_NEIGHBOURS=1`).

### Refusal check: reasoning-only refusals (2026-12-21)

`jd-10` ("Who is the best coach?") exposed a gap: the model refused inside a Reasoning
section with no direct answer ("No source mentions coaches … no factual basis in the
documents"), once on its own and once after Enoch's refusal line, which the partial step
removes (and judgement answers are not marked partial). Both passed as answers. Now
(`app/generation/citations.py`): nothing before "Reasoning:" (or only Enoch's refusal
line) and a last reasoning point saying the documents give no basis → refusal
(`model_abstained`). Reasoning-only answers that build an answer are kept and recorded as
"no direct answer" (eval: Items to look at). Replay on 213 recorded answers (five runs):
only `jd-10` changes, to a refusal. Run `refusal-fix` (`rs- jd-`, first version of the
fix): reasoning 15/15, no new refusals; `jd-02` and `jd-08` verdicts still wrong (known).

## Milestone 10, step 4: corrective search (2026-12-21/22)

After a partial answer, Enoch searches once more with the model's "not covered" note
added to the query and 10 passages across every selected document, and answers once
more; the second answer replaces the first only if it answers more (a partial answer
became complete, or a refusal became an answer). Refusals before generation are never
retried. `CORRECTIVE_SEARCH=off|partial|all` ("all" also retries refusals by the model
with 10 passages). No extra model call to rewrite the question (rewriting was rejected in
7d). Trace step "Searched again"; progress step "Searching again and rewriting the answer".

**New items `cs-01`…`cs-06`** (126 items), each checked offline with the real PDFs,
chunking and embedding model so that the first search misses part of the answer: three
two-part questions (one part's passage outside the first five), two single questions
(answer passage at rank 6–8), one vocabulary limit (`cs-06`: "retire" vs "decommissioning",
never reached by search). The offline probe showed that the note alone or 10 passages
alone each missed a case the two together found.

| | Without (`cs-off`) | With, all (`cs-on`) |
|---|---|---|
| `cs-` correct outcomes | 3/6 | 4/6 |
| `cs-` gains | – | `cs-06` partial → answer (facts 0% → 100%); `cs-01` partial → answer (the first answer was partial in this run) |
| `cs-` unchanged | – | `cs-02` (full answer, thin second half: never triggered), `cs-03` (still partial), `cs-04` (withheld by the number check: never triggered), `cs-05` (answered at once) |
| Traps, unanswerable and partial items (23) | 23/23 (`support-a/b`) | 23/23 |
| Their total time, mean / median | 12.4 s / 12.3 s | 21.2 s / 13.6 s (second pass mean 8.8 s, max 35 s) |
| Corrective searches run / kept | – | 26 / 2 (both after a partial answer) |

The 15 retried refusals (traps and unanswerable questions) all stayed refusals and gained
nothing. The support check flagged a supported sentence in `cs-06` ("decommissioning is
listed … within post-deployment monitoring plans"; MANAGE 4.1 does list it): a false flag.

**Decision (Daniel, 2026-12-22): `CORRECTIVE_SEARCH=partial` by default.** Both gains came
from partial answers; retrying refusals cost +8.8 s on every honest refusal for no gain.

## Milestone 10 final run (2026-12-22, qwen3.5:9b, M1 Pro, two halves)

Runs `m10-final-a` (`--only ni- rg- x- nw- lec- fu- cs-`, 73 items) and `m10-final-b`
(`--only rs- jd- md- br- gk- sl- ob-`, 53 items) on commit `bb4f4be`, default settings:
hybrid search, corrective search after partial answers, reranker and small-to-big off.

| | Result |
|---|---|
| Correct outcome | **125/126** (A 72/73, B 53/53) |
| Earlier items (Milestones 1–7) | 67/67 (`rg-04` completed by the second search after a partial first answer) |
| Reasoning (`rs-`), scored on the direct answer | 12/12 |
| Judgement verdicts (`jd-01`…`jd-09`) | 8/9 (`jd-08` wrong again; `jd-02` names Elena Ruiz but its answer reached the 1,024-token limit after a self-correction retry) |
| Traps (`jd-10`…`jd-13`) | 4/4 refused |
| Several documents / every item (`md-`, `br-`) | 7/7 outcomes; `md-03` facts 50%, `br-01` 20%, `br-02` 86% (known limits) |
| Slides (`sl-`, `ob-`) | 17/17 outcomes; `ob-04` direct answer wrong maximum (May 1,720 instead of June 1,905) |
| Hard retrieval (`cs-`) | 5/6; `cs-04` refused (vocabulary, first answer a refusal); `cs-03` answer with facts 0% |
| Forbidden facts | 0% |
| Strict recall of the passages given to the model | 96% (A), 97% (B) |
| Corrective searches | 10 run, 2 kept (`rg-04`, `cs-06`) |
| Sentence support check | 159 sentences compared, 2 below the threshold (`md-03`, `br-01`) |
| Median / p90 total time | 14.5 s / 35.5 s (both halves) |

"Beyond your documents": `gk-01` wrong again (claimed the men's 50 m freestyle is not an
Olympic or World Championship event); `gk-02`, `gk-03` plausible; `gk-04` repeats the
documents' answer. Swap during the runs: 5.4 → 10.8 GB (A), 9.8 → 10.7 GB (B).

## Milestone 10, step 5: verdict check (2026-12-23)

A superlative in the direct answer ("the most", "the lowest", "the fastest") is checked
against the cited passage: the value the answer names is compared with the other values
there of the same kind (same unit or same `label = value` layout; totals and the same
label in another year are not rivals; times compared in seconds). A wrong pick gets one
retry naming the larger (smaller) value; still wrong, the answer is kept and flagged in
the trace (the check reads numbers only, so it never withholds an answer).
`backend/app/generation/verdicts.py`, setting `VERDICT_CHECK`, eval `--verdict-check`.

Replay over 341 recorded answers (nine earlier runs): 5 flagged, all real errors (`jd-08`
four times, `ob-04` once); two false-alarm patterns found in the first version (a total
taken as a rival in `jd-07`; a non-verdict number taken as the claim in `ob-04`) and fixed
before wiring it in.

Live runs, `--only jd- ob-` (23 items), seed 42: `verdict-off` vs `verdict-on`.

| | off | on |
|---|---|---|
| Verdict retries | – | 1 (`jd-08`: 35 percent → 40 percent, fixed) |
| Still flagged after the retry | – | 0 |
| Correct outcome | 23/23 | 23/23 |
| Fact recall | 94% | 100% |
| Median / p90 total time | 11.7 s / 21.2 s | 12.2 s / 24.9 s |

The fact-recall and citation differences (`jd-02` refused in `off`, `jd-01` worded its
reasoning differently) are run-to-run variation, not the check: neither was retried. In
`off`, `jd-08` happened to be right first time; `ob-04` was right in both runs, so the
retry is shown on one real case. Decision: **on by default** (no cost unless it flags, no
false alarms so far).

## Milestone 10, step 6: idea cards (2026-12-23)

Brainstorm and for/against questions are answered as three cards, each with a title
(Idea, For or Against), **From the documents** (cited facts, word-overlap checked), and
Enoch's own **Why / Assumes / To check**, shown apart as reasoning the documents don't
state. Answers are stored as text and the UI parses the cards from it
(`backend/app/generation/ideas.py`, `frontend/src/lib/ideas.ts`); an answer not in card
form is shown as ordinary text. Setting `IDEA_CARDS`, eval `--idea-cards`. Three new
items: `ic-01` (membership target, deck), `ic-02` (cognitive dissonance, lecture),
`ic-03` (for/against the training camp, deck).

Runs on `rs-06`, `rs-07`, `ic-01`…`ic-03`, seed 42:

| | off | on (3–5 cards) | on2 (3–4 cards) | on3 (3 short cards) |
|---|---|---|---|---|
| Shown as idea cards | – | 3/4 | 3/4 | **5/5** |
| Correct outcome | 5/5 | 4/5 | 4/5 | **5/5** |
| Writing time p50 | 16.4 s | 30.7 s | 36.2 s | **16.1 s** |
| Total time p50 / p90 | 22.4 / 54.3 s | 37.4 / 129.0 s | 44.4 / 60.9 s | **23.0 / 42.0 s** |
| Cited sentences checked / below threshold | 0 / 0 | 29 / 0 | 29 / 0 | 17 / 0 |

What made the difference: exactly three cards, one sentence of at most 20 words per
line, a short made-up example card, and "build the ideas yourself from the facts" (the
earlier prompts made `ic-01` decline: three bare numbers and no ready-made strategies).
`ic-01` in `off` was also a refusal in effect, scored as an answer only because it
carried a citation. Citation precision is lower with cards (53% vs 73%) because cards
build on facts from more passages than the items' annotated evidence pages (e.g. `ic-01`
cites the budget and risk slides); no card fact fell below the support threshold.
Decision: **on by default**.

## Repeatable results (2026-12-24)

After the repository moved folders, the venv was rebuilt and half A of the benchmark
dropped from 73/73 to 68/73. Investigation, in order:

- **PDF text:** identical with pypdfium2 5.15.2 and 5.16.0 (all 48 NIST pages compared).
- **Embeddings:** identical between runs (438 of 439 similarity scores equal).
- **Vector index:** pgvector's HNSW index takes 40 candidates by default and filters by
  owner and document after them. Now `hnsw.ef_search = 400` per search (near-exact for a
  personal library); an integration test asks for 50 of 60 passages among 360. This did
  not make runs repeat on its own: `rep-1` and `rep-2` still differed on 19 of 73 items.
- **Keyword search and fusion (the cause):** the keyword score is a float sum whose order
  of addition follows the chunk ids, which are random on every fresh database, so equal
  scores came out a few bits apart; exact ties were also ordered by id. Scores are now
  rounded and ties broken by distance, file and position, in both searches and in rank
  fusion. `rep-3` and `rep-4` returned the same passages in the same order on all 73
  items, at the same recall (strict@5 95%, @10 97%).
- **Dependencies** are pinned (`backend/constraints.txt`) and used by `make setup`, the
  Dockerfile and CI.

The model's own output still varies slightly between runs on the same passages (Ollama,
seed 42), which is why each technique above was judged on its effect, not on one run.

## Version 1 release run (2026-12-24/25, qwen3.5:9b, M1 Pro, two halves)

Runs `v1-release-a3` (`--only ni- rg- x- nw- lec- fu- cs-`, 73 items, 25 December) and
`v1-release-b` (`--only br- gk- jd- md- ob- rs- sl- ic-`, 56 items, 24 December), seed 42,
default settings (verdict check on, idea cards on, corrective search on partial answers).
Between the two, one change: a cited sentence in the direct answer saying part of the
question is not in the documents now marks the answer partial (`ni-18`). Replayed over
every recorded answer of 22–24 December first, it matched no full-answer lookup and none
of half B's answers in a mode where partial is kept, so half B was not rerun.

| | Result |
|---|---|
| Correct outcome | **126 / 129** (A 70/73, B 56/56) |
| Lookups, lists, definitions, follow-ups, partial and absent answers | 67/67 |
| Reasoning (`rs-`) | 12/12 |
| Brainstorm as idea cards (`rs-06`, `rs-07`, `ic-`) | 5/5 |
| Judgement verdicts (`jd-01`…`jd-09`) | 8/9 (`jd-02` declines to name an MVP without a stated criterion) |
| Verdict check | 2 retries (`jd-08`, `ob-04`), both corrected; none left flagged |
| Traps (`jd-10`…`jd-13`) | 4/4 refused |
| Several documents / every item (`md-`, `br-`) | 7/7 outcomes; `br-01` facts 40%, `md-03` 50% (known limits) |
| Slides (`sl-`, `ob-`) | 17/17 |
| Hard retrieval (`cs-`) | 3/6 (`cs-06` answered after a corrective search; `cs-01` partial: the date is the 6th passage; `cs-03` partial and `cs-04` refused: "retire" vs "decommission") |
| Forbidden facts | 0% |
| Strict recall of the passages given to the model | 95% (A), 97% (B) |
| Sentence support check | 180 sentences compared, 3 below the threshold |
| Median / p90 total time | 14.9 s / 30.1 s (both halves) |

Earlier on 24 December, `v1-release-a` (before the `ni-18` change) scored 68/73: `ni-18`
was kept as complete after a corrective search moved its gap inline, and `cs-06` was
partial. Compared with 22 December (125/126 on 126 items): the two wrong maxima of that
run are now corrected, the three new brainstorm items pass, `fu-08` is now refused
outright as expected, and `cs-` is 3/6 instead of 5/6; these six items were written so
that the answer sits outside the first five passages, and with repeatable ordering the
near-ties that sometimes landed in their favour before most likely no longer move
between runs (not proven item by item). "Beyond your documents": `gk-01` wrong again
(claimed the men's 50 m freestyle is not an Olympic event); `gk-02`…`gk-04` plausible.

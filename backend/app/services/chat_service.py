"""Question -> retrieval -> grounded generation -> validated, cited answer."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Literal
from uuid import UUID

from app.db.documents import ChunkHit, DocumentRepository
from app.generation.citations import validate_answer
from app.generation.followup import (
    Turn,
    context_search_query,
    render_history,
    rewrite_question,
)
from app.generation.general_knowledge import (
    GENERAL_NUM_PREDICT,
    build_general_messages,
    clean_general,
)
from app.generation.judgement import (
    EXTRACT_NUM_PREDICT,
    EXTRACT_SCHEMA,
    build_extract_messages,
    build_judge_messages,
    parse_facts,
    render_facts,
)
from app.generation.llm_client import ChatModel, GenerationOptions, LLMUnavailableError
from app.generation.prompts import (
    ABSTENTION_MESSAGE,
    Source,
    build_messages,
    contradicts_itself,
    ideas_request,
    mode_hint,
    render_source,
    repair_request,
    route_question,
    select_sources,
    self_correction_request,
    verdict_request,
)
from app.generation.support import ClaimSupport, check_claims
from app.generation.verdicts import check_verdicts
from app.ingestion.embedder import Embedder
from app.retrieval.neighbours import add_neighbours
from app.retrieval.reranker import Reranker
from app.retrieval.retriever import RetrievalResult, RetrievalSettings, retrieve

logger = logging.getLogger(__name__)

# Room for the system prompt (about 760 tokens with the reasoning rules and examples),
# the question and formatting around the sources.
PROMPT_OVERHEAD_TOKENS = 850
# The LLM's tokenizer differs from the embedding tokenizer; keep a safety margin.
TOKENIZER_SAFETY_FACTOR = 1.25


Stage = Literal["retrieving", "generating", "validating", "general_knowledge"]
FollowupMode = Literal["rewrite", "context"]
StageCallback = Callable[[Stage], None]


@dataclass(frozen=True)
class ChatResult:
    answer: str
    abstained: bool
    abstention_reason: str | None
    partial: bool
    not_covered: str | None
    citations: list[Source]
    sources_in_prompt: int
    retrieval: RetrievalResult
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    timings_ms: dict[str, float]
    # The follow-up rewritten as a standalone question (rewrite mode), else None.
    standalone_question: str | None = None
    repaired: bool = False  # the model was asked once to fix its arithmetic
    # The first answer corrected itself partway ("Wait, ...") and was asked again.
    self_corrected: bool = False
    abstention_detail: str | None = None  # what exactly failed a check (not sent to users)
    mode: str = "lookup"  # how the question was routed (lookup, judgement, brainstorm, ...)
    truncated: bool = False  # the model's answer stopped at the token limit
    # "Beyond your documents" (8d): the model's general knowledge, unchecked against the
    # documents; None unless requested. Kept apart from `answer`, never cited.
    beyond_documents: str | None = None
    beyond_documents_requested: bool = False
    beyond_documents_markers_removed: int = 0
    # Judgement questions (two steps): checked facts given to the judge, None when the
    # single-step prompt was used; rows dropped because their passage did not support them.
    judgement_facts: int | None = None
    judgement_facts_dropped: int = 0
    judgement_table: str | None = None  # the checked facts as given to the judge
    dropped_sentences: int = 0  # removed for unsupported numbers or wrong arithmetic
    # The passages put in the prompt, in order (for the retrieval trace).
    prompt_chunk_ids: tuple[UUID, ...] = ()
    # Word-overlap support of each cited sentence (step 2, shown in the trace only).
    claim_support: tuple[ClaimSupport, ...] = ()
    # Every passage in the prompt, in order (S1, S2, ...), neighbours included, and the
    # chunk ids that were added as neighbours of a retrieved passage (step 3).
    prompt_passages: tuple[ChunkHit, ...] = ()
    neighbour_chunk_ids: frozenset[UUID] = frozenset()
    # The answer had nothing before "Reasoning:" (recorded; not withheld).
    no_direct_answer: bool = False
    # Corrective search (step 4): why a second search ran ("refusal" or "partial"), what
    # was searched for, and whether the second answer was kept (it is kept only when it
    # answers more: a refusal became an answer, or a partial answer became complete).
    corrective: str | None = None
    corrective_query: str | None = None
    corrective_kept: bool = False
    # Verdict check: the first answer named a wrong maximum/minimum and was asked again;
    # problems still found in the final answer (kept and shown in the trace).
    verdict_retried: bool = False
    verdict_problems: tuple[str, ...] = ()
    # A brainstorm question the model refused although passages were given: asked once
    # more to build ideas from them.
    ideas_retried: bool = False


# Passages for a question about every item ("list all the ...") and the most for a
# question about several documents (two per document).
BROAD_TOP_K = 10
# Answer tokens for these kinds of question (lookups keep the configured 512).
LONG_ANSWER_TOKENS = 1024
LONG_ANSWER_MODES = ("compare", "broad", "brainstorm", "judgement")


def retrieval_plan(
    question: str, document_count: int, settings: RetrievalSettings
) -> tuple[str, int | None, bool]:
    """(route, top_k or None for the default, cover every selected document)."""
    mode = route_question(question, document_count)
    if mode == "compare":
        return mode, min(BROAD_TOP_K, max(settings.top_k, 2 * document_count)), True
    if mode == "broad":
        return mode, max(settings.top_k, BROAD_TOP_K), False
    return mode, None, False


def _corrective_search(first: ChatResult, kwargs: dict) -> ChatResult:
    """One more search and answer after a partial answer (the "not covered" note added to
    the query, and more passages across every selected document), and in "all" mode also
    after a refusal by the model (more passages only). The second answer replaces the
    first only if it answers more; a refusal before generation (nothing relevant found)
    is never retried."""
    mode = kwargs["retrieval_settings"].corrective
    if mode == "all" and first.abstained and first.abstention_reason == "model_abstained":
        trigger, extra = "refusal", {"broaden": True}
        query = None
    elif not first.abstained and first.partial and first.not_covered:
        # The missing part added to the query, and more passages: in the offline probe
        # (2026-12-21) either alone missed a case the two together found.
        trigger, extra = "partial", {"search_extra": first.not_covered, "broaden": True}
        query = first.not_covered
    else:
        return first
    notify = kwargs.get("on_stage") or (lambda _stage: None)
    notify("searching_again")
    second = _grounded_answer(**{**kwargs, "on_stage": None, **extra})
    better = (first.abstained and not second.abstained) or (
        trigger == "partial" and not second.abstained and not second.partial
    )
    kept = second if better else first
    logger.info("Corrective search after a %s: %s", trigger, "kept" if better else "not kept")
    timings = {
        **kept.timings_ms,
        "corrective": second.timings_ms.get("total", 0.0),
        "total": first.timings_ms.get("total", 0.0) + second.timings_ms.get("total", 0.0),
    }
    return replace(
        kept,
        corrective=trigger,
        corrective_query=query,
        corrective_kept=better,
        timings_ms=timings,
    )


def context_budget(options: GenerationOptions, question_tokens: int) -> int:
    available = options.num_ctx - options.num_predict - PROMPT_OVERHEAD_TOKENS - question_tokens
    return max(0, int(available / TOKENIZER_SAFETY_FACTOR))


def answer_question(
    *,
    general_knowledge: bool = False,
    **kwargs,
) -> ChatResult:
    """The grounded, cited answer; with `general_knowledge`, also the "Beyond your
    documents" section from one separate model call (Milestone 8d). The grounded answer
    is produced exactly as without it; the section never enters it or the history."""
    result = _grounded_answer(**kwargs)
    if kwargs["retrieval_settings"].corrective in ("partial", "all"):
        result = _corrective_search(result, kwargs)
    if not general_knowledge:
        return result
    notify = kwargs.get("on_stage") or (lambda _stage: None)
    notify("general_knowledge")
    llm: ChatModel = kwargs["llm"]
    options: GenerationOptions = kwargs["options"]
    history = kwargs.get("history") or ()
    started = time.perf_counter()
    try:
        response = llm.chat(
            build_general_messages(
                result.standalone_question or kwargs["question"],
                result.answer,
                result.abstained,
                earlier_question=history[-1].question if history else None,
            ),
            replace(options, num_predict=GENERAL_NUM_PREDICT, response_format=None),
        )
    except LLMUnavailableError:
        logger.warning("General-knowledge section skipped: the model is unavailable")
        return replace(result, beyond_documents_requested=True)
    text, markers = clean_general(response.text)
    if markers:
        logger.info("Removed %d source marker(s) from the general-knowledge section", markers)
    elapsed = (time.perf_counter() - started) * 1000
    return replace(
        result,
        beyond_documents=text,
        beyond_documents_requested=True,
        beyond_documents_markers_removed=markers,
        timings_ms={
            **result.timings_ms,
            "general_knowledge": elapsed,
            "total": result.timings_ms.get("total", 0) + elapsed,
        },
    )


def _grounded_answer(
    *,
    repository: DocumentRepository,
    embedder: Embedder,
    llm: ChatModel,
    owner_id: UUID,
    document_ids: list[UUID],
    question: str,
    retrieval_settings: RetrievalSettings,
    options: GenerationOptions,
    log_model_output: bool = False,
    on_stage: StageCallback | None = None,
    history: Sequence[Turn] = (),
    followup: FollowupMode = "rewrite",
    reranker: Reranker | None = None,
    search_extra: str | None = None,
    broaden: bool = False,
) -> ChatResult:
    """`on_stage` is called as each real stage begins (used for UI progress).

    `search_extra` is added to the search query and `broaden` searches for more passages
    across every selected document (both used only by corrective search).

    `history` holds earlier turns of the conversation (oldest first). In "rewrite"
    mode a follow-up is first rewritten as a standalone question; in "context" mode
    the previous question helps the search and the turns are shown to the model.
    """
    notify = on_stage or (lambda _stage: None)
    started = time.perf_counter()
    notify("retrieving")
    standalone: str | None = None
    prompt_question, search_query, history_text = question, question, None
    rewrite_ms = 0.0
    if history and followup == "rewrite":
        t0 = time.perf_counter()
        standalone = rewrite_question(llm, history, question, options)
        rewrite_ms = (time.perf_counter() - t0) * 1000
        prompt_question = search_query = standalone
    elif history:
        search_query = context_search_query(history, question)
        history_text = render_history(history)
    # Each kind of question gets its own short instruction next to the question (plain
    # lookups get none) and, for questions about several documents or every item, more
    # passages.
    mode, top_k, cover = retrieval_plan(prompt_question, len(set(document_ids)), retrieval_settings)
    if search_extra:
        search_query = f"{search_query} {search_extra}"
    if broaden:
        top_k = max(top_k or retrieval_settings.top_k, BROAD_TOP_K)
        cover = cover or len(set(document_ids)) > 1
    if mode in LONG_ANSWER_MODES:
        # Document-by-document, every-item, idea and verdict answers are longer: at 512
        # tokens they stopped mid-sentence (8c md-03/md-04; final M8 run rs-07, jd-01).
        options = replace(options, num_predict=max(options.num_predict, LONG_ANSWER_TOKENS))
    retrieval = retrieve(
        repository=repository,
        embedder=embedder,
        owner_id=owner_id,
        document_ids=document_ids,
        question=search_query,
        settings=retrieval_settings,
        top_k=top_k,
        cover_every_document=cover,
        reranker=reranker,
    )
    t_retrieved = time.perf_counter()
    hits = [r.hit for r in retrieval.results]

    # With question_first the question appears twice (before and after the sources).
    copies = 2 if options.question_first else 1
    extra = copies * embedder.count_tokens(prompt_question)
    if history_text:
        extra += embedder.count_tokens(history_text)
    hint = mode_hint(mode, options.idea_cards)
    if hint:
        extra += embedder.count_tokens(hint)
    budget = context_budget(options, extra)
    sources = select_sources(hits, embedder.count_tokens, budget)
    neighbour_ids: frozenset[UUID] = frozenset()
    if retrieval_settings.neighbours and sources:
        # Small-to-big: the chunks next to the best passages, with the budget left over.
        expanded = add_neighbours(
            [s.hit for s in sources],
            lambda positions: repository.chunks_at(owner_id, positions),
            lambda hit: embedder.count_tokens(render_source(Source("S99", hit))),
            budget,
            width=retrieval_settings.neighbours,
            passages=retrieval_settings.neighbour_passages,
        )
        sources = [Source(f"S{n}", hit) for n, hit in enumerate(expanded.hits, start=1)]
        neighbour_ids = expanded.neighbours
        if neighbour_ids:
            logger.info("Added %d neighbouring passage(s) for context", len(neighbour_ids))

    judgement_facts: int | None = None
    judgement_dropped = 0
    judgement_table: str | None = None
    extract_ms: float | None = None

    def result(
        answer,
        abstained,
        reason,
        cited,
        prompt_tokens=None,
        completion_tokens=None,
        partial=False,
        not_covered=None,
        llm_timings=None,
        repaired=False,
        self_corrected=False,
        detail=None,
        dropped_sentences=0,
        truncated=False,
        no_direct_answer=False,
        verdict_retried=False,
        verdict_problems=(),
        ideas_retried=False,
    ):
        support = (
            ()
            if abstained
            else tuple(check_claims(answer, {s.source_id: s.hit.text for s in sources}, mode))
        )
        done = time.perf_counter()
        return ChatResult(
            verdict_retried=verdict_retried,
            verdict_problems=tuple(verdict_problems),
            ideas_retried=ideas_retried,
            no_direct_answer=no_direct_answer,
            prompt_passages=tuple(s.hit for s in sources),
            neighbour_chunk_ids=neighbour_ids,
            claim_support=support,
            truncated=truncated,
            mode=mode,
            judgement_facts=judgement_facts,
            judgement_facts_dropped=judgement_dropped,
            judgement_table=judgement_table,
            repaired=repaired,
            self_corrected=self_corrected,
            abstention_detail=detail,
            dropped_sentences=dropped_sentences,
            answer=answer,
            abstained=abstained,
            abstention_reason=reason,
            partial=partial,
            not_covered=not_covered,
            citations=cited,
            sources_in_prompt=len(sources),
            prompt_chunk_ids=tuple(s.hit.chunk_id for s in sources),
            retrieval=retrieval,
            model=llm.model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            standalone_question=standalone,
            timings_ms={
                **({"rewrite": rewrite_ms} if standalone is not None else {}),
                "retrieval": (t_retrieved - started) * 1000,
                "generation": (done - t_retrieved) * 1000,
                "total": (done - started) * 1000,
                **({"judgement_extract": extract_ms} if extract_ms is not None else {}),
                **(llm_timings or {}),
            },
        )

    if not sources:
        # Nothing relevant (or nothing fits): no LLM call, no chance to make things up.
        logger.info("Abstained before generation: no usable sources")
        return result(ABSTENTION_MESSAGE, True, "no_relevant_sources", [])

    notify("generating")
    messages = build_messages(
        prompt_question,
        sources,
        question_first=options.question_first,
        history=history_text,
        mode=mode,
        idea_cards=options.idea_cards,
    )
    if mode == "judgement" and options.judgement_two_step:
        # Step A: list the relevant facts as JSON; rows their passage doesn't support are
        # dropped. Step B (below) judges from those facts alone. With no usable facts the
        # single-step prompt above is kept.
        t_extract = time.perf_counter()
        extract = llm.chat(
            build_extract_messages(prompt_question, sources),
            replace(
                options,
                temperature=0.0,
                num_predict=EXTRACT_NUM_PREDICT,
                response_format=EXTRACT_SCHEMA,
                # Listing facts is copying, not reasoning: never spend tokens thinking.
                think=None if options.think is None else False,
            ),
        )
        extract_ms = (time.perf_counter() - t_extract) * 1000
        extracted = parse_facts(extract.text, sources)
        judgement_dropped = extracted.dropped
        if extracted.facts:
            judgement_facts = len(extracted.facts)
            judgement_table = render_facts(extracted.facts)
            messages = build_judge_messages(prompt_question, extracted.facts, history_text)
        logger.info(
            "Judgement facts: %d kept, %d dropped%s",
            len(extracted.facts),
            extracted.dropped,
            "" if extracted.parsed else " (reply was not readable JSON)",
        )
    response = llm.chat(messages, options)
    notify("validating")
    # Numbers the answer may use besides the sources: the question and earlier turns
    # (whose answers were checked when they were given).
    grounding = "\n".join(
        [question, prompt_question, *(f"{t.question}\n{t.answer}" for t in history)]
    )
    validated = validate_answer(response.text, sources, question=grounding)
    repaired = False
    self_corrected = False
    passages = {s.source_id: s.hit.text for s in sources}
    verdict_problems: list[str] = []
    verdict_retried = False
    ideas_retried = False
    if validated.reason not in REPAIRABLE and not validated.abstained:
        self_corrected = contradicts_itself(response.text)
        if not self_corrected and options.verdict_check:
            verdict_problems = [p.describe() for p in check_verdicts(validated.text, passages)]
    if verdict_problems:
        # A superlative naming a value that is not the largest (smallest) in its cited
        # passage: one retry with the comparison named. Still wrong afterwards, the
        # answer is kept and the problem shown in the trace (the check reads numbers
        # only, so it can be wrong; it never withholds an answer).
        logger.info("Retrying once: verdict check found %s", verdict_problems)
        retry = [
            *messages[:-1],
            {
                **messages[-1],
                "content": messages[-1]["content"] + "\n\n" + verdict_request(verdict_problems),
            },
        ]
        second = llm.chat(retry, options)
        checked = validate_answer(second.text, sources, question=grounding)
        if not checked.abstained and checked.reason not in REPAIRABLE:
            response, validated = second, checked
            verdict_problems = [p.describe() for p in check_verdicts(validated.text, passages)]
        else:
            logger.info(
                "Verdict retry failed another check (%s): first answer kept", checked.reason
            )
        verdict_retried = True
        if verdict_problems:
            logger.warning("Verdict still looks wrong after the retry: %s", verdict_problems)
    elif mode == "brainstorm" and validated.reason == "model_abstained":
        # Brainstorming builds on the facts given; a refusal here usually means "the
        # documents don't state ideas" (ic-01: three numbers, no strategies). One retry;
        # kept only if it answers.
        logger.info(
            "Retrying once: a brainstorm question was refused despite %d passages", len(sources)
        )
        retry = [
            *messages[:-1],
            {**messages[-1], "content": messages[-1]["content"] + "\n\n" + ideas_request()},
        ]
        second = llm.chat(retry, options)
        checked = validate_answer(second.text, sources, question=grounding, drop_unsupported=True)
        if not checked.abstained:
            response, validated = second, checked
        ideas_retried = True
    elif validated.reason in REPAIRABLE or self_corrected:
        # One more try with the problem named (e.g. a sum done by hand and done wrong).
        # The same prompt plus a short note, so the context does not grow; the new
        # answer goes through every check again.
        # An answer that changes its result midway gets the same single retry, asked to
        # give the checked result first (at most one retry per answer either way).
        if self_corrected:
            logger.info("Retrying once: the answer corrected itself partway through")
            note = self_correction_request()
        else:
            logger.info(
                "Retrying once after a failed check (%s): %s", validated.reason, validated.detail
            )
            note = repair_request(validated.detail or validated.reason)
        retry = [
            *messages[:-1],
            {**messages[-1], "content": messages[-1]["content"] + "\n\n" + note},
        ]
        response = llm.chat(retry, options)
        # Last attempt: sentences with unsupported numbers or wrong arithmetic are
        # removed; the answer is withheld only if nothing cited remains.
        validated = validate_answer(
            response.text, sources, question=grounding, drop_unsupported=True
        )
        repaired = True
        if self_corrected and contradicts_itself(response.text):
            # Kept (its facts passed every check) but logged: the reader may see two
            # results; the eval scores only the direct answer.
            logger.warning("Answer still corrects itself after the retry")

    if validated.abstained and validated.reason != "model_abstained":
        _log_rejection(validated.reason, sources, response.text, log_model_output)
    elif validated.abstained:
        # The model declined although it had sources: worth reviewing (passage IDs only).
        logger.info("Model declined to answer. Sources: %s", _describe(sources))
    if validated.dropped_sentences:
        logger.info(
            "Removed %d sentence(s) with unsupported numbers or wrong arithmetic",
            validated.dropped_sentences,
        )
    if validated.dropped_reasoning:
        logger.info("Uncited reasoning section removed from the answer")

    if response.truncated:
        logger.warning(
            "Answer stopped at the %d-token limit (mode %s): it may be cut off",
            options.num_predict,
            mode,
        )
    partial = validated.partial
    if mode in ("brainstorm", "judgement", "compare") and partial and not validated.abstained:
        # Ideas built on cited facts, a verdict by a named measure, or a document-by-
        # document answer ("the results report says nothing about it") answer the
        # question even with a note about what is missing; the note is kept.
        logger.info("%s answer: 'not covered' note kept but not marked partial", mode)
        partial = False

    if validated.no_direct_answer:
        logger.info("%s answer: nothing before 'Reasoning:' (kept)", mode)

    return result(
        validated.text,
        validated.abstained,
        validated.reason,
        validated.cited,
        response.prompt_tokens,
        response.completion_tokens,
        partial=partial,
        not_covered=validated.not_covered,
        repaired=repaired,
        self_corrected=self_corrected,
        truncated=response.truncated,
        detail=validated.detail,
        dropped_sentences=validated.dropped_sentences,
        no_direct_answer=validated.no_direct_answer,
        verdict_retried=verdict_retried,
        verdict_problems=verdict_problems,
        ideas_retried=ideas_retried,
        llm_timings={
            k: v
            for k, v in (
                ("llm_prompt_eval", response.prompt_eval_ms),
                ("llm_decode", response.eval_ms),
            )
            if v is not None
        },
    )


def _log_rejection(
    reason: str | None, sources: list[Source], raw: str, include_output: bool
) -> None:
    logger.warning("Answer withheld (%s). Sources: %s", reason, _describe(sources))
    if include_output:
        # Development aid only: model output can quote document text.
        logger.warning("Raw model output for withheld answer: %r", raw[:2000])


# Problems the model can fix when told exactly what was wrong.
REPAIRABLE = {"wrong_calculation", "ungrounded_number", "invalid_calculation"}


def _describe(sources: list[Source]) -> str:
    return ", ".join(f"{s.source_id}={s.hit.chunk_id}@{s.hit.distance:.3f}" for s in sources)

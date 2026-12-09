"""Question -> retrieval -> grounded generation -> validated, cited answer."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.db.documents import DocumentRepository
from app.generation.citations import validate_answer
from app.generation.followup import (
    Turn,
    context_search_query,
    render_history,
    rewrite_question,
)
from app.generation.llm_client import ChatModel, GenerationOptions
from app.generation.prompts import ABSTENTION_MESSAGE, Source, build_messages, select_sources
from app.ingestion.embedder import Embedder
from app.retrieval.retriever import RetrievalResult, RetrievalSettings, retrieve

logger = logging.getLogger(__name__)

# Room for the system prompt, the question and formatting around the sources.
PROMPT_OVERHEAD_TOKENS = 450
# The LLM's tokenizer differs from the embedding tokenizer; keep a safety margin.
TOKENIZER_SAFETY_FACTOR = 1.25


Stage = Literal["retrieving", "generating", "validating"]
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


def context_budget(options: GenerationOptions, question_tokens: int) -> int:
    available = options.num_ctx - options.num_predict - PROMPT_OVERHEAD_TOKENS - question_tokens
    return max(0, int(available / TOKENIZER_SAFETY_FACTOR))


def answer_question(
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
) -> ChatResult:
    """`on_stage` is called as each real stage begins (used for UI progress).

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
    retrieval = retrieve(
        repository=repository,
        embedder=embedder,
        owner_id=owner_id,
        document_ids=document_ids,
        question=search_query,
        settings=retrieval_settings,
    )
    t_retrieved = time.perf_counter()
    hits = [r.hit for r in retrieval.results]

    # With question_first the question appears twice (before and after the sources).
    copies = 2 if options.question_first else 1
    extra = copies * embedder.count_tokens(prompt_question)
    if history_text:
        extra += embedder.count_tokens(history_text)
    budget = context_budget(options, extra)
    sources = select_sources(hits, embedder.count_tokens, budget)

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
    ):
        done = time.perf_counter()
        return ChatResult(
            answer=answer,
            abstained=abstained,
            abstention_reason=reason,
            partial=partial,
            not_covered=not_covered,
            citations=cited,
            sources_in_prompt=len(sources),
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
                **(llm_timings or {}),
            },
        )

    if not sources:
        # Nothing relevant (or nothing fits): no LLM call, no chance to make things up.
        logger.info("Abstained before generation: no usable sources")
        return result(ABSTENTION_MESSAGE, True, "no_relevant_sources", [])

    notify("generating")
    messages = build_messages(
        prompt_question, sources, question_first=options.question_first, history=history_text
    )
    response = llm.chat(messages, options)
    notify("validating")
    validated = validate_answer(response.text, sources)

    if validated.abstained and validated.reason != "model_abstained":
        _log_rejection(validated.reason, sources, response.text, log_model_output)

    return result(
        validated.text,
        validated.abstained,
        validated.reason,
        validated.cited,
        response.prompt_tokens,
        response.completion_tokens,
        partial=validated.partial,
        not_covered=validated.not_covered,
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
    retrieved = ", ".join(f"{s.source_id}={s.hit.chunk_id}@{s.hit.distance:.3f}" for s in sources)
    logger.warning("Answer withheld (%s). Sources: %s", reason, retrieved)
    if include_output:
        # Development aid only: model output can quote document text.
        logger.warning("Raw model output for withheld answer: %r", raw[:2000])

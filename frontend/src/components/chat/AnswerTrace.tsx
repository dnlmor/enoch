import { useId, useState } from 'react'
import { formatPages } from '../../lib/format'
import { shortName } from '../../lib/sources'
import type { AnswerTrace as Trace, TracePassage } from '../../types/api'

const MODES: Record<string, string> = {
  lookup: 'a fact lookup',
  judgement: 'a judgement (best, fastest, most…)',
  brainstorm: 'a request for ideas',
  compare: 'a comparison across documents',
  broad: 'a question about every item',
}

const REASONS: Record<NonNullable<TracePassage['reason']>, string> = {
  ranked: 'Top match',
  fair_share: 'Fair share per document',
  named_document: 'Named in your question',
  every_document: 'Every document heard',
  neighbour: 'Next to a selected passage',
}

const OUTCOMES: Record<Trace['checks']['outcome'], string> = {
  answered: 'Answered: every claim cites a passage Enoch was given',
  partial: 'Partly answered: the cited part passed the checks, the rest is named as missing',
  withheld: 'Withheld: the answer failed a check',
  refused: 'The model found no support in the passages',
  no_sources: 'No relevant passage was found, so the model was not asked',
}

const CHECK_REASONS: Record<string, string> = {
  uncited_answer: 'it cited no passage',
  invalid_citation: 'it cited a passage it was not given',
  ungrounded_number: 'it used a number that is not in the documents',
  wrong_calculation: 'its arithmetic was wrong',
  invalid_calculation: 'a calculation could not be computed',
}

function seconds(ms: number | undefined) {
  return ms === undefined ? null : `${(ms / 1000).toFixed(1)} s`
}

function rank(value: number | null | undefined) {
  return value === null || value === undefined ? '–' : value
}

/** "cross-encoder/ms-marco-MiniLM-L6-v2" → "ms-marco-MiniLM-L6-v2". */
function modelName(name: string) {
  return name.split('/').pop() ?? name
}

/** "How Enoch found this answer": the real retrieval and checking steps, on request. */
export function AnswerTrace({
  trace,
  timings,
}: {
  trace: Trace
  timings?: Record<string, number>
}) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const selected = trace.passages.filter((p) => p.selected)
  const inPrompt = trace.passages.filter((p) => p.in_prompt).length
  const cited = trace.passages.filter((p) => p.cited).length
  const { checks } = trace
  const claims = trace.claims ?? []
  const compared = claims.filter((c) => c.score !== null)
  const low = compared.filter((c) => c.low)
  const notCompared = claims.length - compared.length
  const reranked = trace.reranker ? (trace.reranked ?? 0) : 0
  const truncated = trace.rerank_truncated ?? 0
  const model =
    timings?.llm_prompt_eval !== undefined && timings?.llm_decode !== undefined
      ? `${seconds(timings.llm_prompt_eval)} reading the prompt, ${seconds(timings.llm_decode)} writing`
      : seconds(timings?.generation)

  return (
    <div className="mt-4 max-w-[68ch]">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="text-[12.5px] font-medium text-zinc-500 underline-offset-4 hover:text-accent hover:underline"
      >
        {open ? 'Hide how Enoch found this answer' : 'How Enoch found this answer'}
      </button>
      {open && (
        <section
          id={panelId}
          aria-label="How Enoch found this answer"
          className="mt-2 rounded-lg border border-zinc-200 bg-zinc-50/60 px-4 py-3 text-[13px] leading-relaxed text-zinc-700"
        >
          <ol className="space-y-2">
            <Step title="Understood the question">Read as {MODES[trace.mode] ?? trace.mode}.</Step>
            <Step title="Searched" time={seconds(timings?.retrieval)}>
              {trace.documents_searched === 1
                ? '1 document'
                : `${trace.documents_searched} documents`}{' '}
              searched by meaning ({trace.vector_candidates} candidates)
              {trace.hybrid && <> and by keywords ({trace.keyword_candidates} candidates)</>}
              {trace.hybrid && ', the two rankings merged'}.
            </Step>
            {trace.reranker && (
              <Step
                title="Re-ranked"
                time={trace.rerank_ms == null ? null : seconds(trace.rerank_ms)}
              >
                The best {reranked} candidate{reranked === 1 ? '' : 's'} re-scored by{' '}
                {modelName(trace.reranker)}, which reads the question and each passage together.
                {truncated > 0 &&
                  ` ${truncated} long passage${truncated === 1 ? ' was' : 's were'} cut at its length limit.`}
              </Step>
            )}
            <Step title="Selected passages">
              {selected.length} kept, at most {trace.top_k}
              {trace.removed_as_redundant > 0 &&
                `, ${trace.removed_as_redundant} near-duplicate${trace.removed_as_redundant === 1 ? '' : 's'} dropped`}
              {trace.every_document && ', with a passage from each selected document'}.
            </Step>
            <Step title="Wrote the answer" time={model}>
              {inPrompt} passage{inPrompt === 1 ? '' : 's'} given to the model
              {(trace.neighbours_added ?? 0) > 0 &&
                ` (${trace.neighbours_added} of them next to a selected passage, for context)`}
              ; {cited} cited in the answer.
            </Step>
            <Step title="Checked it">
              {OUTCOMES[checks.outcome]}
              {checks.reason &&
                CHECK_REASONS[checks.reason] &&
                ` (${CHECK_REASONS[checks.reason]})`}
              .
              {checks.retry === 'arithmetic' &&
                ' The first answer failed the number check, so the model was asked once more.'}
              {checks.retry === 'self_correction' &&
                ' The first answer changed its result midway, so the model was asked once more.'}
              {checks.retry === 'ideas' &&
                ' The model first declined to brainstorm, so it was asked once more to build ideas from the passages.'}
              {checks.retry === 'verdict' &&
                ' The first answer named a maximum or minimum that its source contradicts, so the model was asked once more.'}
              {(checks.verdict_problems ?? []).map((p) => (
                <span key={p} className="mt-1 block text-zinc-900">
                  Verdict may be wrong: {p}.
                </span>
              ))}
              {checks.sentences_removed > 0 &&
                ` ${checks.sentences_removed} sentence${checks.sentences_removed === 1 ? ' was' : 's were'} removed for unsupported numbers or wrong arithmetic.`}
              {checks.truncated && ' The answer reached the length limit and may be cut off.'}
            </Step>
            {trace.corrective && (
              <Step title="Searched again" time={seconds(timings?.corrective)}>
                {trace.corrective === 'refusal'
                  ? 'The first answer found no support, so Enoch searched more widely (more passages, every selected document) and answered once more.'
                  : `The first answer was partial, so Enoch searched again for the missing part (“${trace.corrective_query ?? ''}”) and answered once more.`}{' '}
                {trace.corrective_kept
                  ? 'The second answer covers more, so it is the one shown.'
                  : 'The second answer covered no more, so the first is shown.'}
              </Step>
            )}
            {claims.length > 0 && (
              <Step title="Compared sentences">
                {compared.length === 0 ? (
                  `No cited sentence was compared word by word: ${
                    notCompared === 1
                      ? 'it is a calculation, an idea or a note'
                      : `all ${notCompared} are calculations, ideas or notes`
                  } on what is missing, which word overlap cannot judge.`
                ) : (
                  <>
                    {compared.length} cited sentence{compared.length === 1 ? '' : 's'} compared word
                    by word with {compared.length === 1 ? 'its' : 'their'} passages
                    {notCompared > 0 &&
                      ` (${notCompared} not compared: calculations, ideas or notes on what is missing)`}
                    .{' '}
                  </>
                )}
                {compared.length > 0 &&
                  (low.length === 0 ? (
                    'Each shares most of its words with what it cites.'
                  ) : (
                    <>
                      {low.length === 1
                        ? '1 shares few words with what it cites; check it against the passage:'
                        : `${low.length} share few words with what they cite; check them against the passages:`}
                      <ul className="mt-1 space-y-1">
                        {low.map((c) => (
                          <li key={c.text} className="text-zinc-900">
                            “{c.text}”{' '}
                            <span className="text-zinc-500 tabular-nums">
                              {c.sources.join(', ')} · {Math.round((c.score ?? 0) * 100)}% of its
                              words
                            </span>
                          </li>
                        ))}
                      </ul>
                    </>
                  ))}
              </Step>
            )}
          </ol>

          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[34rem] border-collapse text-left text-[12.5px]">
              <caption className="pb-1.5 text-left text-xs text-zinc-500">
                Passages considered, best first. Rank 1 is the closest match; – means that search
                did not find it.
              </caption>
              <thead className="text-xs text-zinc-500">
                <tr className="border-b border-zinc-200">
                  <th scope="col" className="py-1 pr-3 font-medium">
                    Passage
                  </th>
                  <th scope="col" className="py-1 pr-3 font-medium tabular-nums">
                    Meaning
                  </th>
                  {trace.hybrid && (
                    <th scope="col" className="py-1 pr-3 font-medium tabular-nums">
                      Keywords
                    </th>
                  )}
                  {trace.reranker && (
                    <th scope="col" className="py-1 pr-3 font-medium tabular-nums">
                      Re-ranked
                    </th>
                  )}
                  <th scope="col" className="py-1 pr-3 font-medium tabular-nums">
                    Similarity
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    What happened
                  </th>
                </tr>
              </thead>
              <tbody>
                {trace.passages.map((p) => (
                  <tr
                    key={p.chunk_id}
                    className={`border-b border-zinc-100 last:border-0 ${p.selected ? '' : 'text-zinc-400'}`}
                  >
                    <td className="py-1.5 pr-3">
                      <span title={p.filename}>{shortName(p.filename, 28)}</span>{' '}
                      <span className="tabular-nums">
                        {formatPages(p.page_numbers, p.filename)}
                      </span>
                    </td>
                    <td className="py-1.5 pr-3 tabular-nums">{rank(p.vector_rank)}</td>
                    {trace.hybrid && (
                      <td className="py-1.5 pr-3 tabular-nums">{rank(p.keyword_rank)}</td>
                    )}
                    {trace.reranker && (
                      <td className="py-1.5 pr-3 tabular-nums">{rank(p.rerank_rank)}</td>
                    )}
                    <td className="py-1.5 pr-3 tabular-nums">
                      {p.similarity === null ? '–' : p.similarity.toFixed(2)}
                    </td>
                    <td className="py-1.5">{status(p)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

function status(p: TracePassage) {
  if (!p.selected) return 'Not selected'
  const parts = [p.reason ? REASONS[p.reason] : 'Selected']
  parts.push(p.in_prompt ? 'given to the model' : 'did not fit the prompt')
  if (p.cited) parts.push('cited')
  if (p.from_picture) parts.push('includes a picture description')
  return parts.join(', ')
}

function Step({
  title,
  time,
  children,
}: {
  title: string
  time?: string | null
  children: React.ReactNode
}) {
  return (
    <li className="grid grid-cols-[9.5rem_1fr] gap-x-3 max-sm:grid-cols-1">
      <span className="font-medium text-zinc-900">
        {title}
        {time && <span className="ml-1.5 font-normal text-zinc-500 tabular-nums">{time}</span>}
      </span>
      <span>{children}</span>
    </li>
  )
}

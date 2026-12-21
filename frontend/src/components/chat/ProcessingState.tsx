import { useEffect, useState } from 'react'
import type { ChatStage } from '../../types/api'
import { CheckIcon, Spinner } from '../ui/Icons'

const STEPS: { stage: ChatStage; label: string }[] = [
  { stage: 'retrieving', label: 'Searching your documents' },
  { stage: 'generating', label: 'Writing the answer' },
  { stage: 'validating', label: 'Checking citations' },
]

// Shown only once a corrective search starts (after a refusal or a partial answer).
const SEARCH_AGAIN_STEP: { stage: ChatStage; label: string } = {
  stage: 'searching_again',
  label: 'Searching again and rewriting the answer',
}

const GENERAL_STEP: { stage: ChatStage; label: string } = {
  stage: 'general_knowledge',
  label: 'Adding general knowledge',
}

/** Progress driven by real backend stage events, plus elapsed time. */
export function ProcessingState({
  stage,
  startedAt,
  withGeneralKnowledge = false,
}: {
  stage: ChatStage | null
  startedAt: number
  withGeneralKnowledge?: boolean
}) {
  const [searchedAgain, setSearchedAgain] = useState(false)
  if (stage === 'searching_again' && !searchedAgain) setSearchedAgain(true)
  const steps = [
    ...STEPS,
    ...(searchedAgain ? [SEARCH_AGAIN_STEP] : []),
    ...(withGeneralKnowledge ? [GENERAL_STEP] : []),
  ]
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(timer)
  }, [])
  const current = stage ? steps.findIndex((s) => s.stage === stage) : -1
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000))

  return (
    <div role="status" aria-live="polite" className="text-[13px]">
      <ol className="space-y-1.5">
        {steps.map((step, i) => {
          const state = i < current ? 'done' : i === current ? 'active' : 'todo'
          return (
            <li
              key={step.stage}
              className={`flex items-center gap-2 ${
                state === 'active'
                  ? 'font-medium text-zinc-900'
                  : state === 'done'
                    ? 'text-zinc-500'
                    : 'text-zinc-400'
              }`}
            >
              <span aria-hidden="true" className="inline-flex size-4 items-center justify-center">
                {state === 'done' ? (
                  <CheckIcon width="14" height="14" className="text-emerald-600" />
                ) : state === 'active' ? (
                  <Spinner />
                ) : (
                  <span className="size-1.5 rounded-full bg-zinc-300" />
                )}
              </span>
              {step.label}
              <span className="sr-only">
                {state === 'done' ? ' (done)' : state === 'active' ? ' (in progress)' : ''}
              </span>
            </li>
          )
        })}
      </ol>
      <p className="mt-2.5 pl-6 text-xs text-zinc-400 tabular-nums">
        {seconds}s · runs locally on your Mac
      </p>
    </div>
  )
}

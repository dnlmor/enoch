import { useEffect, useState } from 'react'
import type { ChatStage } from '../../types/api'

const STEPS: { stage: ChatStage; label: string }[] = [
  { stage: 'retrieving', label: 'Searching your documents' },
  { stage: 'generating', label: 'Writing the answer' },
  { stage: 'validating', label: 'Checking citations' },
]

/** Progress driven by real backend stage events, plus elapsed time. */
export function ProcessingState({
  stage,
  startedAt,
}: {
  stage: ChatStage | null
  startedAt: number
}) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(timer)
  }, [])
  const current = stage ? STEPS.findIndex((s) => s.stage === stage) : -1
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000))

  return (
    <div role="status" aria-live="polite" className="text-sm">
      <ol className="space-y-1">
        {STEPS.map((step, i) => {
          const state = i < current ? 'done' : i === current ? 'active' : 'todo'
          return (
            <li
              key={step.stage}
              className={
                state === 'active'
                  ? 'font-medium text-stone-900'
                  : state === 'done'
                    ? 'text-stone-500'
                    : 'text-stone-400'
              }
            >
              <span aria-hidden="true" className="inline-block w-5">
                {state === 'done' ? '✓' : state === 'active' ? '›' : '·'}
              </span>
              {step.label}
              {state === 'active' ? '…' : ''}
              <span className="sr-only">
                {state === 'done' ? ' (done)' : state === 'active' ? ' (in progress)' : ''}
              </span>
            </li>
          )
        })}
      </ol>
      <p className="mt-2 text-xs text-stone-500">{seconds}s · runs locally on your Mac</p>
    </div>
  )
}

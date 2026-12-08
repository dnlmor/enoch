import { useEffect, useState } from 'react'
import { fetchHealth } from '../services/api'
import type { DependencyStatus, HealthResponse } from '../types/health'

type State =
  { kind: 'loading' } | { kind: 'ready'; health: HealthResponse } | { kind: 'unreachable' }

const LABELS: Record<keyof HealthResponse['dependencies'], string> = {
  database: 'Database',
  llm: 'Language model',
}

function StatusRow({ label, status }: { label: string; status: DependencyStatus }) {
  const ok = status === 'ok'
  return (
    <li className="flex items-center justify-between py-2">
      <span className="text-stone-700">{label}</span>
      <span className={ok ? 'font-medium text-emerald-700' : 'font-medium text-red-700'}>
        {ok ? '● Connected' : '○ Unavailable'}
      </span>
    </li>
  )
}

export function HealthStatus() {
  const [state, setState] = useState<State>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchHealth(controller.signal)
      .then((health) => setState({ kind: 'ready', health }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') return
        setState({ kind: 'unreachable' })
      })
    return () => controller.abort()
  }, [])

  if (state.kind === 'loading') {
    return <p className="text-stone-500">Checking backend…</p>
  }

  if (state.kind === 'unreachable') {
    return (
      <p role="alert" className="text-red-700">
        Backend unreachable. Is the API running on port 8000?
      </p>
    )
  }

  const { health } = state
  return (
    <section aria-label="System status">
      <p className="mb-2 text-sm text-stone-500">
        API v{health.version} — {health.status === 'ok' ? 'all systems ready' : 'degraded'}
      </p>
      <ul className="divide-y divide-stone-200">
        {(Object.keys(LABELS) as (keyof typeof LABELS)[]).map((key) => (
          <StatusRow key={key} label={LABELS[key]} status={health.dependencies[key]} />
        ))}
      </ul>
    </section>
  )
}

import { useQuery } from '@tanstack/react-query'
import { fetchHealth } from '../services/api'
import type { DependencyStatus } from '../types/api'

function Pill({ label, status }: { label: string; status: DependencyStatus | 'unknown' }) {
  const ok = status === 'ok'
  const text = status === 'unknown' ? 'checking' : ok ? 'ready' : 'unavailable'
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs ${
        ok
          ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
          : 'border-stone-200 bg-white text-stone-700'
      }`}
    >
      <span aria-hidden="true">{ok ? '●' : '○'}</span>
      {label}: {text}
    </span>
  )
}

/** Compact backend status for the header. Re-checked every 30 s. */
export function HealthStatus() {
  const { data, isError, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => fetchHealth(signal),
    refetchInterval: 30_000,
    retry: false,
  })

  if (isError) {
    return (
      <p role="status" className="text-xs text-red-700">
        Backend unreachable — start it with <code>make dev-backend</code>
      </p>
    )
  }
  const deps = data?.dependencies
  return (
    <div role="status" aria-label="System status" className="flex flex-wrap gap-2">
      <Pill label="Database" status={isPending ? 'unknown' : (deps?.database ?? 'error')} />
      <Pill label="Language model" status={isPending ? 'unknown' : (deps?.llm ?? 'error')} />
    </div>
  )
}

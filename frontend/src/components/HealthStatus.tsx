import { useQuery } from '@tanstack/react-query'
import { fetchHealth } from '../services/api'
import type { DependencyStatus } from '../types/api'

function Indicator({ label, status }: { label: string; status: DependencyStatus | 'unknown' }) {
  const text = status === 'unknown' ? 'checking' : status === 'ok' ? 'ready' : 'unavailable'
  const dot =
    status === 'ok' ? 'bg-emerald-500' : status === 'unknown' ? 'bg-zinc-300' : 'bg-red-500'
  return (
    <span className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-zinc-600">
      <span aria-hidden="true" className={`size-1.5 rounded-full ${dot}`} />
      <span>
        {label}
        <span className="sr-only">: {text}</span>
      </span>
      {status !== 'ok' && <span className="text-zinc-400">{text}</span>}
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
      <p role="status" className="flex items-center gap-1.5 text-xs text-red-700">
        <span aria-hidden="true" className="size-1.5 rounded-full bg-red-500" />
        Backend unreachable. Start it with{' '}
        <code className="rounded bg-red-50 px-1 font-mono">make dev-backend</code>
      </p>
    )
  }
  const deps = data?.dependencies
  return (
    <div role="status" aria-label="System status" className="flex items-center">
      <Indicator label="Database" status={isPending ? 'unknown' : (deps?.database ?? 'error')} />
      <Indicator label="Model" status={isPending ? 'unknown' : (deps?.llm ?? 'error')} />
    </div>
  )
}

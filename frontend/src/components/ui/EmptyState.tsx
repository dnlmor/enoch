import type { ReactNode } from 'react'

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mx-auto max-w-md pt-[18vh] text-center">
      <h2 className="text-lg font-semibold tracking-[-0.01em] text-zinc-900">{title}</h2>
      {children && <div className="mt-1.5 text-zinc-500">{children}</div>}
    </div>
  )
}

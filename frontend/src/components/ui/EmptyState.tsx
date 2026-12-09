import type { ReactNode } from 'react'

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <h2 className="text-lg font-semibold text-stone-900">{title}</h2>
      {children && <div className="mt-2 text-sm text-stone-600">{children}</div>}
    </div>
  )
}

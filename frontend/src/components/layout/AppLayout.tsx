import { useState, type ReactNode } from 'react'
import { HealthStatus } from '../HealthStatus'

export function AppLayout({ sidebar, children }: { sidebar: ReactNode; children: ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  return (
    <div className="flex h-screen flex-col bg-stone-50 text-stone-900">
      <header className="flex items-center justify-between gap-3 border-b border-stone-200 bg-white px-4 py-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="rounded px-2 py-1 text-stone-700 hover:bg-stone-100 md:hidden"
            aria-expanded={sidebarOpen}
            aria-controls="document-sidebar"
            onClick={() => setSidebarOpen((open) => !open)}
          >
            {sidebarOpen ? 'Close' : 'Documents'}
          </button>
          <h1 className="text-lg font-semibold tracking-tight">Enoch</h1>
          <span className="hidden text-sm text-stone-500 sm:inline">
            Answers from your documents
          </span>
        </div>
        <HealthStatus />
      </header>
      <div className="flex min-h-0 flex-1">
        <aside
          id="document-sidebar"
          aria-label="Documents"
          className={`${sidebarOpen ? 'block' : 'hidden'} w-full shrink-0 overflow-y-auto border-r border-stone-200 bg-stone-50 p-4 md:block md:w-80`}
        >
          {sidebar}
        </aside>
        <main className={`${sidebarOpen ? 'hidden' : 'flex'} min-w-0 flex-1 flex-col md:flex`}>
          {children}
        </main>
      </div>
    </div>
  )
}

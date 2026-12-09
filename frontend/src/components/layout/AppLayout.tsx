import { useState, type ReactNode } from 'react'
import { HealthStatus } from '../HealthStatus'
import { EnochMark, MenuIcon } from '../ui/Icons'

export function AppLayout({ sidebar, children }: { sidebar: ReactNode; children: ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  return (
    <div className="flex h-screen flex-col bg-white text-zinc-900">
      <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-zinc-200 px-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="inline-flex size-8 items-center justify-center rounded-md text-zinc-600 hover:bg-zinc-100 md:hidden"
            aria-expanded={sidebarOpen}
            aria-controls="document-sidebar"
            aria-label={sidebarOpen ? 'Close library' : 'Open library'}
            onClick={() => setSidebarOpen((open) => !open)}
          >
            <MenuIcon />
          </button>
          <EnochMark />
          <h1 className="text-[15px] font-semibold tracking-[-0.01em]">Enoch</h1>
          <span className="hidden text-zinc-300 sm:inline" aria-hidden="true">
            /
          </span>
          <span className="hidden text-zinc-500 sm:inline">Answers from your PDFs</span>
        </div>
        <HealthStatus />
      </header>
      <div className="flex min-h-0 flex-1">
        <aside
          id="document-sidebar"
          aria-label="Library"
          className={`${sidebarOpen ? 'flex' : 'hidden'} w-full shrink-0 flex-col border-r border-zinc-200 bg-zinc-50/70 md:flex md:w-72`}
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

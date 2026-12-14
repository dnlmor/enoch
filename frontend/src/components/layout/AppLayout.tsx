import { useState, type ReactNode } from 'react'
import { HealthStatus } from '../HealthStatus'
import { EnochMark, FileIcon, MenuIcon } from '../ui/Icons'

interface AppLayoutProps {
  sidebar: ReactNode
  /** The evidence rail; shown beside the chat on wide screens, as a drawer on narrow ones. */
  rail: ReactNode
  railOpen: boolean
  onCloseRail: () => void
  children: ReactNode
}

export function AppLayout({ sidebar, rail, railOpen, onCloseRail, children }: AppLayoutProps) {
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
          className={`${sidebarOpen ? 'flex' : 'hidden'} w-full shrink-0 flex-col border-r border-zinc-200 bg-zinc-50/70 transition-[width] duration-200 md:flex md:w-72 ${railOpen ? 'lg:w-12' : ''}`}
        >
          {/* While the sources rail is open on a wide screen, the library folds to a strip. */}
          <div className={`min-h-0 flex-1 flex-col ${railOpen ? 'flex lg:hidden' : 'flex'}`}>
            {sidebar}
          </div>
          <div className={`hidden flex-col items-center gap-1 pt-3 ${railOpen ? 'lg:flex' : ''}`}>
            <button
              type="button"
              onClick={onCloseRail}
              aria-label="Show library"
              title="Show library"
              className="inline-flex size-8 items-center justify-center rounded-md text-zinc-600 hover:bg-zinc-200/70 hover:text-zinc-900"
            >
              <FileIcon />
            </button>
          </div>
        </aside>
        <main className={`${sidebarOpen ? 'hidden' : 'flex'} min-w-0 flex-1 flex-col md:flex`}>
          {children}
        </main>
        {railOpen && (
          <>
            <div
              className="fixed inset-0 z-20 bg-zinc-900/15 lg:hidden"
              aria-hidden="true"
              onClick={onCloseRail}
            />
            <aside
              aria-label="Sources"
              className="fixed inset-y-0 right-0 z-30 w-[min(26rem,92vw)] border-l border-zinc-200 bg-zinc-50 shadow-[0_0_24px_rgb(0_0_0/0.08)] lg:static lg:z-auto lg:w-2/5 lg:max-w-xl lg:shrink-0 lg:bg-zinc-50/70 lg:shadow-none"
            >
              {rail}
            </aside>
          </>
        )}
      </div>
    </div>
  )
}

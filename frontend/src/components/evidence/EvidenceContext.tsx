import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { EvidenceContext, type Evidence, type Focus } from '../../hooks/useEvidence'

function isWide(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 1024px)').matches
}

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const [evidence, setEvidence] = useState<Evidence | null>(null)
  const [hovered, setHovered] = useState<Focus | null>(null)
  const [pinned, setPinned] = useState<Focus | null>(null)
  const [railOpen, setRailOpen] = useState(false)
  const autoOpened = useRef(false)

  const current = useRef<Evidence | null>(null)

  const select = useCallback((next: Evidence) => {
    const shown = current.current
    if (shown?.turnId === next.turnId && shown.citations === next.citations) return
    if (shown?.turnId !== next.turnId) setPinned(null)
    current.current = next
    setEvidence(next)
  }, [])

  const show = useCallback(
    (next: Evidence, options?: { auto?: boolean }) => {
      select(next)
      if (options?.auto && !autoOpened.current && isWide()) {
        autoOpened.current = true
        setRailOpen(true)
      }
    },
    [select],
  )

  const hover = useCallback(
    (next: Evidence, focus: Focus | null) => {
      if (focus) select(next)
      setHovered(focus)
    },
    [select],
  )

  const pin = useCallback(
    (next: Evidence, focus: Focus) => {
      select(next)
      setPinned(focus)
      setRailOpen(true)
    },
    [select],
  )

  const clear = useCallback(() => {
    current.current = null
    setEvidence(null)
    setHovered(null)
    setPinned(null)
  }, [])

  const value = useMemo(
    () => ({ evidence, hovered, pinned, railOpen, setRailOpen, show, hover, pin, clear }),
    [evidence, hovered, pinned, railOpen, show, hover, pin, clear],
  )
  return <EvidenceContext.Provider value={value}>{children}</EvidenceContext.Provider>
}

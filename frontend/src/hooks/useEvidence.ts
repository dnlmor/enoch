import { createContext, useContext } from 'react'
import type { Evidence } from '../lib/sources'

export type { Evidence }

/** Sources brought into focus, and the claim (answer text) they support. */
export interface Focus {
  ids: string[]
  claim: string
}

export interface EvidenceValue {
  evidence: Evidence | null
  /** Sources of the claim under the pointer. */
  hovered: Focus | null
  /** Sources the user clicked or selected; stays until another pick. */
  pinned: Focus | null
  railOpen: boolean
  setRailOpen: (open: boolean) => void
  /** Shows an answer's sources; `auto` opens the rail once, on wide screens only. */
  show: (evidence: Evidence, options?: { auto?: boolean }) => void
  hover: (evidence: Evidence, focus: Focus | null) => void
  pin: (evidence: Evidence, focus: Focus) => void
  clear: () => void
}

const noop = () => {}
export const EvidenceContext = createContext<EvidenceValue>({
  evidence: null,
  hovered: null,
  pinned: null,
  railOpen: false,
  setRailOpen: noop,
  show: noop,
  hover: noop,
  pin: noop,
  clear: noop,
})

export function useEvidence(): EvidenceValue {
  return useContext(EvidenceContext)
}

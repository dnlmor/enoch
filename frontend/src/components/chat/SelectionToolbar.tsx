import { useEffect, useState, type RefObject } from 'react'

interface Picked {
  x: number
  y: number
  text: string
  turnId: string
  ids: string[]
}

/** Reads the current text selection if it lies inside one answer within `root`. */
function readSelection(root: HTMLElement | null): Picked | null {
  const selection = window.getSelection()
  if (!root || !selection || selection.isCollapsed || selection.rangeCount === 0) return null
  const range = selection.getRangeAt(0)
  // The selected words without the source chips' labels.
  const copy = range.cloneContents()
  copy.querySelectorAll('[data-source-ids]').forEach((chip) => chip.remove())
  const text = (copy.textContent ?? '')
    .replace(/\s+/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim()
  if (text.length < 3) return null
  const node = range.commonAncestorContainer
  const start = node instanceof Element ? node : node.parentElement
  const answer = start?.closest<HTMLElement>('[data-answer]')
  if (!answer || !root.contains(answer)) return null
  const ids = new Set<string>()
  answer.querySelectorAll('[data-claim-ids]').forEach((el) => {
    if (range.intersectsNode(el))
      el.getAttribute('data-claim-ids')
        ?.split(' ')
        .forEach((id) => ids.add(id))
  })
  const rect = range.getBoundingClientRect()
  return {
    x: rect.left + rect.width / 2,
    y: rect.top,
    text,
    turnId: answer.dataset.answer ?? '',
    ids: [...ids],
  }
}

/** A small toolbar over text selected in an answer. */
export function SelectionToolbar({
  root,
  onShowSources,
  onAsk,
}: {
  root: RefObject<HTMLElement | null>
  onShowSources: (turnId: string, ids: string[], text: string) => void
  onAsk: (text: string) => void
}) {
  const [picked, setPicked] = useState<Picked | null>(null)

  useEffect(() => {
    const update = () => setPicked(readSelection(root.current))
    const hideIfEmpty = () => {
      const s = window.getSelection()
      if (!s || s.isCollapsed) setPicked(null)
    }
    const hide = () => setPicked(null)
    document.addEventListener('mouseup', update)
    document.addEventListener('keyup', update)
    document.addEventListener('selectionchange', hideIfEmpty)
    const scroller = root.current
    scroller?.addEventListener('scroll', hide, { passive: true })
    return () => {
      document.removeEventListener('mouseup', update)
      document.removeEventListener('keyup', update)
      document.removeEventListener('selectionchange', hideIfEmpty)
      scroller?.removeEventListener('scroll', hide)
    }
  }, [root])

  if (!picked) return null
  const finish = () => {
    window.getSelection()?.removeAllRanges()
    setPicked(null)
  }
  return (
    <div
      role="toolbar"
      aria-label="Selected text"
      style={{ left: picked.x, top: picked.y }}
      // Keep the selection while clicking the toolbar.
      onMouseDown={(e) => e.preventDefault()}
      onMouseUp={(e) => e.stopPropagation()}
      className="fixed z-40 flex -translate-x-1/2 -translate-y-[calc(100%+8px)] items-center gap-0.5 rounded-lg border border-zinc-200 bg-white p-0.5 text-[12.5px] shadow-[0_4px_16px_rgb(0_0_0/0.08)]"
    >
      <button
        type="button"
        disabled={picked.ids.length === 0}
        onClick={() => {
          onShowSources(picked.turnId, picked.ids, picked.text)
          finish()
        }}
        className="h-7 rounded-md px-2.5 font-medium text-zinc-700 hover:bg-zinc-100 disabled:cursor-not-allowed disabled:text-zinc-400 disabled:hover:bg-transparent"
        title={picked.ids.length === 0 ? 'This text has no citation of its own' : undefined}
      >
        Show its sources
      </button>
      <span className="h-4 w-px bg-zinc-200" aria-hidden="true" />
      <button
        type="button"
        onClick={() => {
          onAsk(picked.text)
          finish()
        }}
        className="h-7 rounded-md px-2.5 font-medium text-zinc-700 hover:bg-zinc-100"
      >
        Ask about this
      </button>
    </div>
  )
}

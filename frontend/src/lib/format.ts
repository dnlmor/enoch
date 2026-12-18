/** True for PowerPoint files, whose "pages" are slides. */
export function isSlides(filename: string | undefined): boolean {
  return /\.pptx$/i.test(filename ?? '')
}

/** "p. 4", "pp. 2–3", or for a presentation "slide 4", "slides 2–3". */
export function formatPages(pages: number[], filename?: string): string {
  if (pages.length === 0) return ''
  const sorted = [...pages].sort((a, b) => a - b)
  const contiguous = sorted.every((p, i) => i === 0 || p === sorted[i - 1] + 1)
  const [one, many] = isSlides(filename) ? ['slide ', 'slides '] : ['p. ', 'pp. ']
  if (sorted.length === 1) return `${one}${sorted[0]}`
  return contiguous
    ? `${many}${sorted[0]}–${sorted[sorted.length - 1]}`
    : `${many}${sorted.join(', ')}`
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** "just now", "5 min ago", "3 h ago", "yesterday", or a short date. */
export function formatRelative(iso: string, now: number = Date.now()): string {
  const then = Date.parse(iso)
  const minutes = Math.round((now - then) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  if (hours < 48) return 'yesterday'
  return new Date(then).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

/**
 * Idea cards: a brainstorm answer written as separate ideas (or arguments for and
 * against), each saying what comes from the documents and what is Enoch's own reasoning.
 * Mirrors backend/app/generation/ideas.py; an answer that doesn't follow the shape is
 * shown as ordinary text.
 */

export type IdeaKind = 'idea' | 'for' | 'against'

export interface IdeaCard {
  kind: IdeaKind
  title: string
  /** Facts from the documents, cited. */
  evidence: string
  /** Enoch's reasoning from those facts. */
  why: string
  /** What the idea takes for granted that the documents don't say. */
  assumes: string
  /** What to find out before acting on it. */
  check: string
}

const CARD =
  /^[ \t]*(?:#+[ \t]*|[-*•][ \t]+|\d+[.)][ \t]+)?\**[ \t]*(idea|for|against)[ \t]*\**[ \t]*:[ \t]*\**[ \t]*(.*?)[ \t]*\**[ \t]*$/gim
const FIELD =
  /^[ \t]*(?:[-*•][ \t]+)?\**[ \t]*(from the documents|why|assumes|to check)[ \t]*\**[ \t]*:[ \t]*\**[ \t]*/i
const CITATION = /\[S\d+\]/i
const NOTHING = /^\W*(?:none|nothing|n\/?a|-+)?\W*$/i
const FIELDS = {
  'from the documents': 'evidence',
  why: 'why',
  assumes: 'assumes',
  'to check': 'check',
} as const

/** The cards in an answer, or null: at least two titled cards, two or more citing facts
 * from the documents (an argument the documents give nothing for stays a card). */
export function parseIdeaCards(text: string): { intro: string; cards: IdeaCard[] } | null {
  const starts = [...text.matchAll(CARD)]
  if (starts.length < 2) return null
  const cards: IdeaCard[] = []
  for (let n = 0; n < starts.length; n++) {
    const start = starts[n]
    const from = (start.index ?? 0) + start[0].length
    const to = n + 1 < starts.length ? (starts[n + 1].index ?? text.length) : text.length
    const card: IdeaCard = {
      kind: start[1].toLowerCase() as IdeaKind,
      // A citation in the title ("Easy returns [S2]") belongs to the facts below it.
      title: start[2].replace(/\s*\[S\d+\]/gi, '').replace(/^[\s.*]+|[\s.*]+$/g, ''),
      evidence: '',
      why: '',
      assumes: '',
      check: '',
    }
    let current: (typeof FIELDS)[keyof typeof FIELDS] | null = null
    for (const line of text.slice(from, to).split('\n')) {
      if (!line.trim()) continue
      const m = FIELD.exec(line)
      if (m) {
        current = FIELDS[m[1].toLowerCase() as keyof typeof FIELDS]
        card[current] = line.slice(m[0].length).trim()
      } else if (current) {
        card[current] = `${card[current]} ${line.trim()}`.trim()
      }
    }
    if (!card.title) return null
    if (!CITATION.test(card.evidence) && NOTHING.test(card.evidence)) card.evidence = ''
    cards.push(card)
  }
  if (cards.filter((c) => CITATION.test(c.evidence)).length < 2) return null
  return { intro: text.slice(0, starts[0].index).trim(), cards }
}

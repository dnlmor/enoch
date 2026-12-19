import type { AnswerView, Citation } from '../types/api'
import { formatPages } from './format'

/** A short, readable document name for chips: "world_geography.pdf" → "world geography". */
export function shortName(filename: string, max = 22): string {
  const name =
    filename
      .replace(/\.(pdf|pptx)$/i, '')
      .replace(/[_-]+/g, ' ')
      .trim() || filename
  return name.length > max ? `${name.slice(0, max - 1).trimEnd()}…` : name
}

export interface SourceGroup {
  /** Source IDs in this group, e.g. ["S1", "S3"]. */
  ids: string[]
  filename: string
  pages: number[]
}

/**
 * Groups a run of source IDs by document, so "[S1][S2][S3]" from two documents shows
 * as two chips. IDs with no matching citation keep a group of their own.
 */
export function groupSources(ids: string[], citations: Citation[]): SourceGroup[] {
  const groups: SourceGroup[] = []
  for (const id of ids) {
    const citation = citations.find((c) => c.source_id === id)
    const key = citation?.document_id
    const existing = key ? groups.find((g) => g.filename === citation.filename) : undefined
    if (existing && citation) {
      existing.ids.push(id)
      existing.pages = [...new Set([...existing.pages, ...citation.page_numbers])]
    } else {
      groups.push({
        ids: [id],
        filename: citation?.filename ?? '',
        pages: citation ? [...citation.page_numbers] : [],
      })
    }
  }
  return groups
}

export function groupLabel(group: SourceGroup): string {
  if (!group.filename) return group.ids.join(', ')
  return `${shortName(group.filename)} ${formatPages(group.pages, group.filename)}`.trim()
}

export function groupAriaLabel(group: SourceGroup): string {
  const numbers = group.ids.map((id) => id.slice(1))
  const which =
    numbers.length === 1
      ? `Source ${numbers[0]}`
      : `Sources ${numbers.slice(0, -1).join(', ')} and ${numbers[numbers.length - 1]}`
  return group.filename
    ? `${which}: ${group.filename}, ${formatPages(group.pages, group.filename)}`
    : which
}

const TOKEN = /([\p{L}\p{N}][\p{L}\p{N}.,%'’-]*[\p{L}\p{N}%]|[\p{L}\p{N}])/u
const STOP = new Set(
  'about also been from have into more most other over such than that their them then there these they this were what when where which while with would your'.split(
    ' ',
  ),
)

/** Words from a claim worth looking for in its source: numbers, and words of 4+ letters. */
export function matchTerms(claim: string): Set<string> {
  const terms = new Set<string>()
  for (const part of claim.split(TOKEN)) {
    if (!TOKEN.test(part)) continue
    const word = part.toLowerCase()
    if (/\d/.test(word) || (word.length >= 4 && !STOP.has(word))) terms.add(word)
  }
  return terms
}

/** Splits an excerpt into plain and matching pieces, for highlighting shared words. */
export function highlightParts(text: string, terms: Set<string>): { text: string; hit: boolean }[] {
  if (terms.size === 0) return [{ text, hit: false }]
  return text
    .split(TOKEN)
    .filter((p) => p !== '')
    .map((p) => ({ text: p, hit: terms.has(p.toLowerCase()) }))
}

export function documentCount(citations: Citation[]): number {
  return new Set(citations.map((c) => c.document_id)).size
}

/** The rail's view of an answer: its ID, question and sources. */
export interface Evidence {
  turnId: string
  question: string
  citations: Citation[]
}

export function evidenceOf(turn: {
  id: string
  question: string
  response?: AnswerView
}): Evidence {
  return { turnId: turn.id, question: turn.question, citations: turn.response?.citations ?? [] }
}

/** The backend gives Enoch's reasoning one heading line, exactly "Reasoning:". */
const REASONING_HEADING = /^Reasoning:[ \t]*$/m

export function splitReasoning(text: string): { facts: string; reasoning: string | null } {
  const match = REASONING_HEADING.exec(text)
  if (!match) return { facts: text, reasoning: null }
  const reasoning = text.slice(match.index + match[0].length).trim()
  return { facts: text.slice(0, match.index).trim(), reasoning: reasoning || null }
}

/**
 * Where an answer rests on model-written picture descriptions, e.g.
 * "slide 6 of results review" — empty when no citation comes from a picture.
 */
export function pictureSources(citations: Citation[]): string[] {
  const seen = new Set<string>()
  for (const c of citations) {
    if (c.from_picture) {
      seen.add(`${formatPages(c.page_numbers, c.filename)} of ${shortName(c.filename, 40)}`)
    }
  }
  return [...seen]
}

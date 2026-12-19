import { useId, useRef, useState } from 'react'
import { useDocuments } from '../../hooks/useDocuments'
import { useUpload } from '../../hooks/useUpload'
import { ACCEPTED_FILES } from '../../lib/files'
import { documentCount, pictureSources, splitReasoning } from '../../lib/sources'
import type { AnswerView } from '../../types/api'
import { EnochMark, PlusIcon, Spinner } from '../ui/Icons'

function plural(n: number, one: string, many: string) {
  return `${n} ${n === 1 ? one : many}`
}

/** Status line above an answer: how fully it is answered and what it rests on. */
export function CoverageHeader({
  response,
  onShowSources,
}: {
  response: AnswerView
  onShowSources: () => void
}) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const passages = response.citations.length
  const documents = documentCount(response.citations)
  const reasoned = splitReasoning(response.answer).reasoning !== null
  const pictures = pictureSources(response.citations)

  return (
    <div className="mb-3">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
        <EnochMark className="shrink-0" />
        {response.partial ? (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((o) => !o)}
            className="inline-flex min-w-0 items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 py-0.5 pr-2.5 pl-2 text-amber-900 hover:border-amber-300"
          >
            <span className="size-1.5 shrink-0 rounded-full bg-amber-500" aria-hidden="true" />
            <span className="font-medium">Partly answered</span>
            {response.not_covered && (
              <span className="hidden max-w-[26ch] truncate text-amber-800/80 sm:inline">
                Missing: {response.not_covered}
              </span>
            )}
          </button>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-zinc-600">
            <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            {reasoned
              ? 'Answered from your documents, with reasoning'
              : 'Answered from your documents'}
          </span>
        )}
        {passages > 0 && (
          <button
            type="button"
            onClick={onShowSources}
            className="text-zinc-500 tabular-nums underline-offset-4 hover:text-accent hover:underline"
          >
            {plural(passages, 'passage', 'passages')} from{' '}
            {plural(documents, 'document', 'documents')}
          </button>
        )}
      </div>
      {pictures.length > 0 && (
        <p className="mt-2 max-w-[68ch] rounded-lg border border-dashed border-amber-300 bg-amber-50/50 px-3.5 py-2 text-[12.5px] leading-relaxed text-amber-950">
          Part of this answer rests on a picture that Enoch described, not on text written in the
          slides. Picture descriptions can misread numbers or labels: check {pictures.join(', ')}.
        </p>
      )}
      {response.partial && open && (
        <div
          id={panelId}
          className="mt-2 max-w-[68ch] rounded-lg border border-amber-200/80 bg-amber-50/60 px-3.5 py-3 text-[13px] leading-relaxed text-amber-950"
        >
          <p>
            {response.not_covered
              ? `Your documents don't cover: ${response.not_covered}`
              : 'Part of this question is not covered by the selected documents.'}
          </p>
          <p className="mt-1 text-amber-900/80">
            The answer below covers only what the documents support. Add a document on the missing
            part, then ask again.
          </p>
          <GapUpload />
        </div>
      )}
    </div>
  )
}

function GapUpload() {
  const documents = useDocuments()
  const used = documents.data?.reduce((sum, d) => sum + d.size_bytes, 0) ?? 0
  const { handleFiles, error, pending } = useUpload(used)
  const inputRef = useRef<HTMLInputElement>(null)
  return (
    <div className="mt-2.5">
      <button
        type="button"
        disabled={pending}
        onClick={() => inputRef.current?.click()}
        className="inline-flex h-7 items-center gap-1.5 rounded-md border border-amber-300 bg-white px-2.5 text-[12.5px] font-medium text-amber-950 hover:bg-amber-100/60 disabled:opacity-60"
      >
        {pending ? <Spinner className="border-amber-400" /> : <PlusIcon width="13" height="13" />}
        {pending ? 'Uploading…' : 'Upload a document'}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_FILES}
        multiple
        aria-label="Upload a document for the missing part"
        className="sr-only"
        onChange={(e) => {
          handleFiles(e.target.files)
          e.target.value = ''
        }}
      />
      {error && (
        <p role="alert" className="mt-1.5 text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}

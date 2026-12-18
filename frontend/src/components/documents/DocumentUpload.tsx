import { useRef, useState, type DragEvent } from 'react'
import { useUpload } from '../../hooks/useUpload'
import { ACCEPTED_FILES, MAX_UPLOAD_MB } from '../../lib/files'
import { PlusIcon, Spinner } from '../ui/Icons'

export function DocumentUpload({ usedBytes }: { usedBytes: number }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const { handleFiles, error, pending } = useUpload(usedBytes)

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    handleFiles(event.dataTransfer.files)
  }

  return (
    <div className="px-3 pt-3">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-lg border border-dashed px-3 py-3 transition-colors ${
          dragging ? 'border-accent bg-accent-soft' : 'border-zinc-300 bg-white'
        }`}
      >
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={pending}
          className="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-md bg-zinc-900 px-3 text-[13px] font-medium text-white hover:bg-zinc-700 disabled:opacity-60"
        >
          {pending ? <Spinner className="border-zinc-500" /> : <PlusIcon />}
          {pending ? 'Uploading…' : 'Upload'}
        </button>
        <p className="mt-2 text-center text-xs text-zinc-500">
          or drop files here · PDF or PowerPoint (.pptx), up to {MAX_UPLOAD_MB} MB
        </p>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED_FILES}
          multiple
          aria-label="Upload PDF or PowerPoint files"
          className="sr-only"
          onChange={(e) => {
            handleFiles(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {error && (
        <p role="alert" className="mt-2 text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type DragEvent } from 'react'
import { DOCUMENTS_KEY } from '../../hooks/useDocuments'
import { checkLibrarySpace, checkPdf, MAX_UPLOAD_MB } from '../../lib/files'
import { ApiError, uploadDocument } from '../../services/api'
import { PlusIcon, Spinner } from '../ui/Icons'

export function DocumentUpload({ usedBytes }: { usedBytes: number }) {
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const upload = useMutation({
    mutationFn: uploadDocument,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Upload failed.'),
  })

  function handleFiles(files: FileList | null) {
    setError(null)
    // Count files accepted in this same batch so a multi-file drop can't overfill.
    let planned = usedBytes
    for (const file of Array.from(files ?? [])) {
      const problem = checkPdf(file) ?? checkLibrarySpace(file, planned)
      if (problem) {
        setError(problem)
        continue
      }
      planned += file.size
      upload.mutate(file)
    }
  }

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
          disabled={upload.isPending}
          className="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-md bg-zinc-900 px-3 text-[13px] font-medium text-white hover:bg-zinc-700 disabled:opacity-60"
        >
          {upload.isPending ? <Spinner className="border-zinc-500" /> : <PlusIcon />}
          {upload.isPending ? 'Uploading…' : 'Upload PDF'}
        </button>
        <p className="mt-2 text-center text-xs text-zinc-500">
          or drop files here · text PDFs up to {MAX_UPLOAD_MB} MB
        </p>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          aria-label="Upload PDF files"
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

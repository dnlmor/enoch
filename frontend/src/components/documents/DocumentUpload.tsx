import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type DragEvent } from 'react'
import { checkPdf, MAX_UPLOAD_MB } from '../../lib/files'
import { ApiError, uploadDocument } from '../../services/api'
import { DOCUMENTS_KEY } from '../../hooks/useDocuments'

export function DocumentUpload() {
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
    for (const file of Array.from(files ?? [])) {
      const problem = checkPdf(file)
      if (problem) {
        setError(problem)
        continue
      }
      upload.mutate(file)
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    handleFiles(event.dataTransfer.files)
  }

  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-lg border border-dashed p-4 text-center text-sm transition-colors ${
          dragging ? 'border-stone-500 bg-stone-100' : 'border-stone-300 bg-white'
        }`}
      >
        <p className="text-stone-700">Drop PDFs here, or</p>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={upload.isPending}
          className="mt-2 rounded-md bg-stone-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-stone-700 disabled:opacity-50"
        >
          {upload.isPending ? 'Uploading…' : 'Choose files'}
        </button>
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
        <p className="mt-2 text-xs text-stone-500">Text-based PDFs, up to {MAX_UPLOAD_MB} MB</p>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}

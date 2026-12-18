import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { checkFile, checkLibrarySpace } from '../lib/files'
import { ApiError, uploadDocument } from '../services/api'
import { DOCUMENTS_KEY } from './useDocuments'

/** Checks and uploads PDFs; `usedBytes` is the library's current size. */
export function useUpload(usedBytes: number) {
  const queryClient = useQueryClient()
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
      const problem = checkFile(file) ?? checkLibrarySpace(file, planned)
      if (problem) {
        setError(problem)
        continue
      }
      planned += file.size
      upload.mutate(file)
    }
  }

  return { handleFiles, error, pending: upload.isPending }
}

import { useQuery } from '@tanstack/react-query'
import { listDocuments } from '../services/api'
import type { DocumentInfo } from '../types/api'

export const DOCUMENTS_KEY = ['documents'] as const

const isProcessing = (d: DocumentInfo) => d.status === 'uploaded' || d.status === 'processing'

/** Lists documents and refreshes every 2 s while any of them is still processing. */
export function useDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: listDocuments,
    refetchInterval: (query) => (query.state.data?.some(isProcessing) ? 2000 : false),
  })
}

import { useQuery } from '@tanstack/react-query'
import { listConversations } from '../services/api'

export const CONVERSATIONS_KEY = ['conversations'] as const
export const conversationKey = (id: string) => ['conversation', id] as const

export function useConversations() {
  return useQuery({ queryKey: CONVERSATIONS_KEY, queryFn: listConversations })
}

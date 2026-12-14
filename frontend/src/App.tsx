import { useEffect, useRef, useState } from 'react'
import { ChatWindow } from './components/chat/ChatWindow'
import { DocumentSidebar } from './components/documents/DocumentSidebar'
import { EvidenceProvider } from './components/evidence/EvidenceContext'
import { useEvidence } from './hooks/useEvidence'
import { EvidenceRail } from './components/evidence/EvidenceRail'
import { AppLayout } from './components/layout/AppLayout'
import { useDocuments } from './hooks/useDocuments'

function App() {
  return (
    <EvidenceProvider>
      <Workspace />
    </EvidenceProvider>
  )
}

function Workspace() {
  const { railOpen, setRailOpen } = useEvidence()
  const documents = useDocuments()
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const seenReady = useRef<Set<string>>(new Set())

  // Select a document automatically the first time it becomes ready.
  useEffect(() => {
    const newlyReady = (documents.data ?? []).filter(
      (d) => d.status === 'ready' && !seenReady.current.has(d.id),
    )
    if (newlyReady.length === 0) return
    newlyReady.forEach((d) => seenReady.current.add(d.id))
    setSelectedIds((current) => new Set([...current, ...newlyReady.map((d) => d.id)]))
  }, [documents.data])

  const toggle = (id: string) =>
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const removeFromSelection = (id: string) =>
    setSelectedIds((current) => {
      const next = new Set(current)
      next.delete(id)
      return next
    })

  // Which conversation the chat shows (null = a new one), and a key that changes only
  // when the user switches chats, so the chat window reloads without losing a new
  // conversation's first answer.
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [chatKey, setChatKey] = useState(0)
  const openChat = (id: string | null) => {
    setConversationId(id)
    setChatKey((k) => k + 1)
  }

  const readyIds = new Set(
    (documents.data ?? []).filter((d) => d.status === 'ready').map((d) => d.id),
  )
  const searchable = [...selectedIds].filter((id) => readyIds.has(id))

  return (
    <AppLayout
      rail={<EvidenceRail />}
      railOpen={railOpen}
      onCloseRail={() => setRailOpen(false)}
      sidebar={
        <DocumentSidebar
          documents={documents.data}
          loadError={documents.error}
          onRetry={() => void documents.refetch()}
          selectedIds={selectedIds}
          onToggle={toggle}
          onDeleted={removeFromSelection}
          activeConversationId={conversationId}
          onOpenConversation={(id) => {
            if (id !== conversationId) openChat(id)
          }}
          onNewConversation={() => openChat(null)}
          onConversationDeleted={(id) => {
            if (id === conversationId) openChat(null)
          }}
        />
      }
    >
      <ChatWindow
        key={chatKey}
        selectedIds={searchable}
        hasReadyDocuments={readyIds.size > 0}
        conversationId={conversationId}
        onConversationStarted={setConversationId}
      />
    </AppLayout>
  )
}

export default App

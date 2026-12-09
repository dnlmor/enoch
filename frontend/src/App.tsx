import { useEffect, useRef, useState } from 'react'
import { ChatWindow } from './components/chat/ChatWindow'
import { DocumentSidebar } from './components/documents/DocumentSidebar'
import { AppLayout } from './components/layout/AppLayout'
import { useDocuments } from './hooks/useDocuments'

function App() {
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

  const readyIds = new Set(
    (documents.data ?? []).filter((d) => d.status === 'ready').map((d) => d.id),
  )
  const searchable = [...selectedIds].filter((id) => readyIds.has(id))

  return (
    <AppLayout
      sidebar={
        <DocumentSidebar
          documents={documents.data}
          loadError={documents.error}
          onRetry={() => void documents.refetch()}
          selectedIds={selectedIds}
          onToggle={toggle}
          onDeleted={removeFromSelection}
        />
      }
    >
      <ChatWindow selectedIds={searchable} hasReadyDocuments={readyIds.size > 0} />
    </AppLayout>
  )
}

export default App

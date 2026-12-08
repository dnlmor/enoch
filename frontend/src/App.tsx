import { HealthStatus } from './components/HealthStatus'

function App() {
  return (
    <main className="min-h-screen bg-stone-50 px-6 py-16">
      <div className="mx-auto max-w-md rounded-xl border border-stone-200 bg-white p-8 shadow-sm">
        <h1 className="text-2xl font-semibold text-stone-900">Enoch</h1>
        <p className="mb-6 text-stone-600">Ask questions about your documents.</p>
        <HealthStatus />
      </div>
    </main>
  )
}

export default App

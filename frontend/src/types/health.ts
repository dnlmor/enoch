export type DependencyStatus = 'ok' | 'error'

export interface HealthResponse {
  status: 'ok' | 'degraded'
  version: string
  dependencies: {
    database: DependencyStatus
    llm: DependencyStatus
  }
}

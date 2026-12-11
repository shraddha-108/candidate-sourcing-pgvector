import type {
  CandidateDetail,
  DeletionResult,
  Id,
  IngestionRun,
  IngestionRunDetail,
  SearchRequest,
  SearchResponse,
} from './backendTypes'

// All calls to the backend (FastAPI). In development, Vite forwards /api to localhost:8000.
const BASE = import.meta.env.VITE_API_BASE_URL ?? '/api'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, init)
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Is the backend running?')
  }
  if (!res.ok) {
    let message = res.statusText
    try {
      const body = await res.json()
      message = body.detail ?? message
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

const postJson = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  search: (req: SearchRequest) => request<SearchResponse>('/search', postJson(req)),

  getCandidate: (id: Id) => request<CandidateDetail>(`/candidates/${encodeURIComponent(id)}`),

  uploadResumes: (files: File[]) => {
    const form = new FormData()
    files.forEach((f) => form.append('files', f))
    return request<IngestionRun>('/ingestion/runs', { method: 'POST', body: form })
  },

  listIngestionRuns: () => request<IngestionRun[]>('/ingestion/runs'),

  getIngestionRun: (id: Id) => request<IngestionRunDetail>(`/ingestion/runs/${encodeURIComponent(id)}`),

  resumeDownloadUrl: (resumeId: Id) => `${BASE}/resumes/${encodeURIComponent(resumeId)}/file`,

  /** Deletes the resume everywhere: stored file, its rows, and its candidate if it was their only resume. */
  deleteResume: (resumeId: Id) =>
    request<DeletionResult>(`/resumes/${encodeURIComponent(resumeId)}`, { method: 'DELETE' }),

  /** Deletes a whole import: every file in it, everywhere, then the import itself. */
  deleteImport: (runId: Id) =>
    request<DeletionResult>(`/ingestion/runs/${encodeURIComponent(runId)}`, { method: 'DELETE' }),
}

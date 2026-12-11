// Shapes the backend API returns. These mirror the database design but are
// shaped for screens (names already resolved from ids, contact data masked).
// Later these can be generated from the FastAPI OpenAPI spec.

export type Id = string

/** One card in search results or the candidates list. */
export interface CandidateSummary {
  id: Id
  full_name: string
  current_title: string | null
  current_company: string | null
  location: string | null
  total_exp_months: number
  skills: string[] // canonical names, most relevant first
}

/** What the LLM understood from the recruiter's query. Every field is editable in the UI. */
export interface ParsedQuery {
  role: string | null
  locations: string[]
  must_skills: string[]
  prefer_skills: string[]
  min_exp_years: number | null
  max_exp_years: number | null
  keywords: string[]
}

export interface SearchResult extends CandidateSummary {
  score: number // final score, 0..1
  matched_skills: string[] // must/prefer skills this candidate has
}

export interface SearchResponse {
  search_id: Id
  query: string
  parsed: ParsedQuery
  total: number
  results: SearchResult[]
  latency_ms: number
}

export interface SearchRequest {
  query: string
  /** When the recruiter edits filters, the edited version replaces the LLM parse. */
  filters?: ParsedQuery
}

export type EmploymentType = 'full_time' | 'part_time' | 'contract' | 'internship' | 'freelance'

export interface Experience {
  id: Id
  title: string | null
  company: string | null
  location: string | null
  employment_type: EmploymentType
  start: string | null // "2021-04"
  end: string | null // null when is_current
  is_current: boolean
  duration_months: number | null
  domain: string | null
  description: string | null
  skills: string[]
}

export interface Project {
  id: Id
  name: string | null
  description: string | null
  url: string | null
  skills: string[]
}

export interface Education {
  id: Id
  institution: string | null
  degree: string | null
  degree_level: 'class_10' | 'class_12' | 'diploma' | 'bachelors' | 'masters' | 'phd' | 'other' | null
  field_of_study: string | null
  start_year: number | null
  end_year: number | null
  grade: string | null // "8.4 / 10", "76%"
}

export interface Certification {
  id: Id
  name: string
  issuer: string | null
  issued_year: number | null
  expires_year: number | null
}

export interface CandidateSkill {
  name: string
  years: number | null
  last_used_year: number | null
}

export interface CandidateDetail extends CandidateSummary {
  emails: string[] // primary first
  phones: string[] // primary first
  linkedin_url: string | null
  github_url: string | null
  portfolio_url: string | null
  resume_summary: string | null
  professional_exp_months: number
  experiences: Experience[]
  projects: Project[]
  education: Education[]
  certifications: Certification[]
  skill_details: CandidateSkill[]
  resume: { id: Id; file_name: string; uploaded_at: string } | null
}

export type RunStatus = 'running' | 'waiting_batch' | 'completed' | 'failed' | 'cancelled'

/** Matches resume_files.status in the backend. */
export type FileStatus =
  | 'queued'
  | 'text_ready'
  | 'extracting'
  | 'extracted'
  | 'saved'
  | 'searchable'
  | 'duplicate'
  | 'failed'

export interface ResumeFile {
  id: Id
  file_name: string
  status: FileStatus
  message: string // ready-to-show text written by the backend
  error: string | null // technical detail when failed
  warnings: string[]
  page_count: number | null
  candidate_id: Id | null
  candidate_name: string | null
}

export interface IngestionRun {
  id: Id
  source: 'upload' | 'zip' | 'api'
  mode: 'realtime' | 'bulk'
  status: RunStatus
  total_files: number
  indexed_count: number // became searchable
  duplicate_count: number
  failed_count: number
  started_at: string
  finished_at: string | null
}

/** A run still needs polling while it is not finished. */
export const isRunActive = (r: IngestionRun) => r.status === 'running' || r.status === 'waiting_batch'

export interface IngestionRunDetail extends IngestionRun {
  files: ResumeFile[]
}

export interface DeletionResult {
  files_deleted: number
  candidates_deleted: number
  candidates_rebuilt: number // candidates with another resume, rebuilt from it
  files_left_in_storage: number // stored files that could not be removed
}

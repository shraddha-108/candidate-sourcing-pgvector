import { useQuery } from '@tanstack/react-query'
import { Pencil, Plus, Search, SlidersHorizontal } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../services/backendClient'
import type { ParsedQuery } from '../services/backendTypes'
import { CandidateCard } from '../components/CandidateCard'
import { FilterChips, FiltersEditor } from '../components/SearchFilters'
import { Button, EmptyState, ErrorBox, Spinner } from '../components/SharedUi'

const EXAMPLES = [
  'Software engineers in Pune with React and Node.js',
  'Senior Java developer with Kafka, banking',
  'Data engineer in Bengaluru with Spark, 5+ years',
  'Fresher full-stack developer in Pune',
]

// URL holds the search (?q=… and, once edited, ?f=<json filters>) so a search can be
// bookmarked, shared, and reloaded with the back button.
export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const filters = parseFilters(params.get('f'))
  const [editingQuery, setEditingQuery] = useState(false)
  const [editingFilters, setEditingFilters] = useState(false)

  const search = useQuery({
    queryKey: ['search', q, filters],
    queryFn: () => api.search({ query: q, filters: filters ?? undefined }),
    enabled: q.length > 0,
    staleTime: 5 * 60_000,
  })

  const run = (query: string) => {
    setEditingQuery(false)
    setEditingFilters(false)
    setParams(query ? { q: query } : {})
  }

  const applyFilters = (f: ParsedQuery) => {
    setEditingFilters(false)
    setParams({ q, f: JSON.stringify(f) })
  }

  if (!q || editingQuery) {
    return <SearchBox initial={q} onSubmit={run} onCancel={q ? () => setEditingQuery(false) : undefined} />
  }

  const data = search.data

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-zinc-500">
            <Search className="h-3.5 w-3.5" /> Search
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{q}</h1>
        </div>
        <div className="flex gap-2">
          <Button onClick={() => setEditingQuery(true)}>
            <Pencil className="h-4 w-4" /> Edit query
          </Button>
          <Button onClick={() => setEditingFilters((v) => !v)} disabled={!data}>
            <SlidersHorizontal className="h-4 w-4" /> Edit filters
          </Button>
          <Button variant="primary" onClick={() => run('')}>
            <Plus className="h-4 w-4" /> New search
          </Button>
        </div>
      </div>

      {data && (
        <div className="mt-4">
          <FilterChips f={data.parsed} />
        </div>
      )}

      {editingFilters && data && (
        <div className="mt-4">
          <FiltersEditor value={data.parsed} onApply={applyFilters} onCancel={() => setEditingFilters(false)} />
        </div>
      )}

      <hr className="my-6 border-zinc-200" />

      {search.isPending && <Spinner label="Understanding your query and ranking candidates…" />}
      {search.isError && <ErrorBox error={search.error} />}

      {data && (
        <>
          <p className="mb-4 text-zinc-700">
            Found <span className="font-semibold">{data.total}</span> candidate{data.total === 1 ? '' : 's'}
            <span className="ml-2 text-sm text-zinc-400">{data.latency_ms} ms</span>
          </p>
          {data.results.length === 0 ? (
            <EmptyState title="No candidates match all filters">
              Try removing a must-have skill or widening the location in Edit filters.
            </EmptyState>
          ) : (
            <div className="flex flex-col gap-3">
              {data.results.map((r) => (
                <CandidateCard key={r.id} candidate={r} matchedSkills={r.matched_skills} searchId={data.search_id} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}

function SearchBox({
  initial,
  onSubmit,
  onCancel,
}: {
  initial: string
  onSubmit: (q: string) => void
  onCancel?: () => void
}) {
  const [text, setText] = useState(initial)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) onSubmit(text.trim())
  }
  return (
    <div className="mx-auto max-w-2xl pt-10">
      <h1 className="text-center text-2xl font-semibold tracking-tight">Find candidates</h1>
      <p className="mt-2 text-center text-zinc-500">Describe who you need in plain words.</p>
      <form onSubmit={submit} className="mt-6">
        <div className="flex items-center gap-2 rounded-2xl border border-zinc-300 bg-white p-2 shadow-sm focus-within:border-zinc-500">
          <Search className="ml-2 h-5 w-5 text-zinc-400" />
          <input
            autoFocus
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Backend engineers in Pune with Node.js and Kafka, 3+ years"
            className="min-w-0 flex-1 bg-transparent px-1 py-2 outline-none"
          />
          <Button variant="primary" type="submit" disabled={!text.trim()}>
            Search
          </Button>
        </div>
      </form>
      {onCancel && (
        <div className="mt-3 text-center">
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      )}
      <div className="mt-8">
        <p className="mb-2 text-sm text-zinc-500">Try:</p>
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              onClick={() => onSubmit(ex)}
              className="rounded-full border border-zinc-200 bg-white px-3 py-1.5 text-sm text-zinc-700 hover:bg-zinc-50"
            >
              {ex}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

function parseFilters(raw: string | null): ParsedQuery | null {
  if (!raw) return null
  try {
    return JSON.parse(raw) as ParsedQuery
  } catch {
    return null
  }
}

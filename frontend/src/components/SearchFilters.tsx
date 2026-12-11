import { X } from 'lucide-react'
import { useState } from 'react'
import type { ParsedQuery } from '../services/backendTypes'
import { Button } from './SharedUi'

const toList = (s: string) =>
  s
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean)

const toNum = (s: string) => (s.trim() === '' ? null : Math.max(0, Number(s)))

/** Lets the recruiter correct what the query parser understood. */
export function FiltersEditor({
  value,
  onApply,
  onCancel,
}: {
  value: ParsedQuery
  onApply: (f: ParsedQuery) => void
  onCancel: () => void
}) {
  const [role, setRole] = useState(value.role ?? '')
  const [locations, setLocations] = useState(value.locations.join(', '))
  const [must, setMust] = useState(value.must_skills.join(', '))
  const [prefer, setPrefer] = useState(value.prefer_skills.join(', '))
  const [minExp, setMinExp] = useState(value.min_exp_years?.toString() ?? '')
  const [maxExp, setMaxExp] = useState(value.max_exp_years?.toString() ?? '')

  const apply = () =>
    onApply({
      ...value,
      role: role.trim() || null,
      locations: toList(locations),
      must_skills: toList(must),
      prefer_skills: toList(prefer),
      min_exp_years: toNum(minExp),
      max_exp_years: toNum(maxExp),
    })

  const field = 'mt-1 w-full rounded-lg border border-zinc-200 px-3 py-2 text-sm outline-none focus:border-zinc-400'

  return (
    <div className="rounded-2xl border border-zinc-200 bg-white p-5">
      <div className="mb-4 flex items-center justify-between">
        <p className="font-medium">Edit filters</p>
        <button onClick={onCancel} className="text-zinc-400 hover:text-zinc-700" aria-label="Close">
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="text-sm text-zinc-600">
          Role
          <input className={field} value={role} onChange={(e) => setRole(e.target.value)} placeholder="Software Engineer" />
        </label>
        <label className="text-sm text-zinc-600">
          Locations <span className="text-zinc-400">(comma separated)</span>
          <input className={field} value={locations} onChange={(e) => setLocations(e.target.value)} placeholder="Pune, Mumbai" />
        </label>
        <label className="text-sm text-zinc-600">
          Must-have skills
          <input className={field} value={must} onChange={(e) => setMust(e.target.value)} placeholder="React, Node.js" />
        </label>
        <label className="text-sm text-zinc-600">
          Nice-to-have skills
          <input className={field} value={prefer} onChange={(e) => setPrefer(e.target.value)} placeholder="TypeScript" />
        </label>
        <label className="text-sm text-zinc-600">
          Min experience (years)
          <input className={field} type="number" min={0} value={minExp} onChange={(e) => setMinExp(e.target.value)} />
        </label>
        <label className="text-sm text-zinc-600">
          Max experience (years)
          <input className={field} type="number" min={0} value={maxExp} onChange={(e) => setMaxExp(e.target.value)} />
        </label>
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant="primary" onClick={apply}>
          Apply filters
        </Button>
      </div>
    </div>
  )
}

/** Read-only chips summarising the active filters. */
export function FilterChips({ f }: { f: ParsedQuery }) {
  const items: [string, string][] = []
  if (f.role) items.push(['Role', f.role])
  if (f.locations.length) items.push(['Location', f.locations.join(', ')])
  if (f.must_skills.length) items.push(['Skills', f.must_skills.join(', ')])
  if (f.prefer_skills.length) items.push(['Nice to have', f.prefer_skills.join(', ')])
  if (f.min_exp_years !== null || f.max_exp_years !== null) {
    const exp =
      f.max_exp_years === null
        ? `${f.min_exp_years}+ years`
        : `${f.min_exp_years ?? 0}–${f.max_exp_years} years`
    items.push(['Experience', exp])
  }
  if (!items.length) return <p className="text-sm text-zinc-500">No filters: ranking by relevance only.</p>
  return (
    <div className="flex flex-wrap gap-2">
      {items.map(([k, v]) => (
        <span key={k} className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1 text-sm">
          <span className="text-zinc-500">{k}: </span>
          <span className="font-medium text-zinc-800">{v}</span>
        </span>
      ))}
    </div>
  )
}

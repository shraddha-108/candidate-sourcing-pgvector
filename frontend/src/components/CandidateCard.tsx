import { MapPin } from 'lucide-react'
import { Link } from 'react-router'
import type { CandidateSummary } from '../services/backendTypes'
import { formatExperience } from '../lib/formatters'
import { Avatar, Chip } from './SharedUi'

const MAX_SKILLS = 5

export function CandidateCard({
  candidate,
  matchedSkills = [],
  searchId,
}: {
  candidate: CandidateSummary
  matchedSkills?: string[]
  searchId?: string
}) {
  const matched = new Set(matchedSkills.map((s) => s.toLowerCase()))
  const shown = candidate.skills.slice(0, MAX_SKILLS)
  const more = candidate.skills.length - shown.length
  const to = `/candidates/${candidate.id}${searchId ? `?search=${searchId}` : ''}`

  return (
    <Link
      to={to}
      className="flex gap-4 rounded-2xl border border-zinc-200 bg-white p-5 transition hover:border-zinc-300 hover:shadow-sm"
    >
      <Avatar name={candidate.full_name} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-zinc-900">{candidate.full_name}</p>
        {(candidate.current_title || candidate.current_company) && (
          <p className="text-zinc-600">
            {candidate.current_title}
            {candidate.current_company && <> at {candidate.current_company}</>}
          </p>
        )}
        <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-zinc-500">
          {candidate.location && (
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5" />
              {candidate.location}
            </span>
          )}
          <span>{formatExperience(candidate.total_exp_months)}</span>
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {shown.map((s) => (
            <Chip key={s} tone={matched.has(s.toLowerCase()) ? 'match' : 'neutral'}>
              {s}
            </Chip>
          ))}
          {more > 0 && <span className="text-sm text-zinc-500">+{more} more</span>}
        </div>
      </div>
    </Link>
  )
}

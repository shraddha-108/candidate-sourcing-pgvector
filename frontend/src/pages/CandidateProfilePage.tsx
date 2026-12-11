import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Download, ExternalLink, Mail, MapPin, Phone } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api } from '../services/backendClient'
import type { CandidateDetail } from '../services/backendTypes'
import { Avatar, Card, Chip, ErrorBox, SectionTitle, Spinner } from '../components/SharedUi'
import { formatDuration, formatExperience, formatYearMonth } from '../lib/formatters'

export function CandidateProfilePage() {
  const { id = '' } = useParams()
  const [params] = useSearchParams()
  const fromSearch = params.has('search')
  const navigate = useNavigate()

  const candidate = useQuery({ queryKey: ['candidate', id], queryFn: () => api.getCandidate(id) })

  return (
    <div>
      <button
        onClick={() => (fromSearch || window.history.length > 1 ? navigate(-1) : navigate('/search'))}
        className="mb-5 inline-flex items-center gap-1.5 text-sm text-zinc-500 hover:text-zinc-800"
      >
        <ArrowLeft className="h-4 w-4" /> {fromSearch ? 'Back to results' : 'Back'}
      </button>
      {candidate.isPending && <Spinner />}
      {candidate.isError && <ErrorBox error={candidate.error} />}
      {candidate.data && <Profile c={candidate.data} />}
    </div>
  )
}

function Profile({ c }: { c: CandidateDetail }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
      <div className="flex min-w-0 flex-col gap-6">
        <Card className="p-6">
          <div className="flex gap-4">
            <Avatar name={c.full_name} size="lg" />
            <div className="min-w-0">
              <h1 className="text-2xl font-semibold tracking-tight">{c.full_name}</h1>
              {c.current_title && (
                <p className="text-zinc-600">
                  {c.current_title}
                  {c.current_company && <> at {c.current_company}</>}
                </p>
              )}
              <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-zinc-500">
                {c.location && (
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="h-3.5 w-3.5" /> {c.location}
                  </span>
                )}
                <span>{formatExperience(c.total_exp_months)}</span>
                {c.professional_exp_months !== c.total_exp_months && (
                  <span>({formatDuration(c.professional_exp_months)} excluding internships)</span>
                )}
              </p>
            </div>
          </div>
          {c.resume_summary && <p className="mt-5 leading-relaxed text-zinc-700">{c.resume_summary}</p>}
        </Card>

        {c.experiences.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Experience</SectionTitle>
            <ol className="flex flex-col gap-5">
              {c.experiences.map((e) => (
                <li key={e.id} className="border-l-2 border-zinc-200 pl-4">
                  <p className="font-medium">
                    {e.title ?? 'Role not stated'}
                    {e.employment_type === 'internship' && (
                      <span className="ml-2 rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-normal text-zinc-600">Internship</span>
                    )}
                  </p>
                  <p className="text-zinc-600">
                    {e.company}
                    {e.location && <span className="text-zinc-400"> · {e.location}</span>}
                    {e.domain && <span className="text-zinc-400"> · {e.domain}</span>}
                  </p>
                  <p className="text-sm text-zinc-500">
                    {formatYearMonth(e.start)} – {e.is_current ? 'Present' : formatYearMonth(e.end)}
                    {e.duration_months !== null && <> · {formatDuration(e.duration_months)}</>}
                  </p>
                  {e.description && <p className="mt-2 text-sm leading-relaxed text-zinc-700">{e.description}</p>}
                  {e.skills.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {e.skills.map((s) => (
                        <Chip key={s}>{s}</Chip>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ol>
          </Card>
        )}

        {c.projects.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Projects</SectionTitle>
            <ul className="flex flex-col gap-4">
              {c.projects.map((p) => (
                <li key={p.id}>
                  <p className="font-medium">{p.name}</p>
                  {p.description && <p className="text-sm text-zinc-700">{p.description}</p>}
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {p.skills.map((s) => (
                      <Chip key={s}>{s}</Chip>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        )}

        {c.education.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Education</SectionTitle>
            <ul className="flex flex-col gap-3">
              {c.education.map((ed) => (
                <li key={ed.id}>
                  <p className="font-medium">{ed.institution}</p>
                  <p className="text-sm text-zinc-600">
                    {[ed.degree, ed.field_of_study].filter(Boolean).join(', ')}
                    {ed.end_year && <span className="text-zinc-400"> · {ed.start_year ? `${ed.start_year}–` : ''}{ed.end_year}</span>}
                    {ed.grade && <span className="text-zinc-400"> · {ed.grade}</span>}
                  </p>
                </li>
              ))}
            </ul>
          </Card>
        )}

        {c.certifications.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Certifications</SectionTitle>
            <ul className="flex flex-col gap-2">
              {c.certifications.map((ce) => (
                <li key={ce.id} className="text-sm">
                  <span className="font-medium">{ce.name}</span>
                  <span className="text-zinc-500">
                    {ce.issuer && <> · {ce.issuer}</>}
                    {ce.issued_year && <> · {ce.issued_year}</>}
                    {ce.expires_year && <> (expires {ce.expires_year})</>}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <aside className="flex flex-col gap-6">
        <Card className="p-5">
          <SectionTitle>Contact</SectionTitle>
          <div className="flex flex-col gap-2 text-sm">
            {c.emails.map((email) => (
              <ContactRow key={email} icon={<Mail className="h-4 w-4" />}>
                {email}
              </ContactRow>
            ))}
            {c.phones.map((phone) => (
              <ContactRow key={phone} icon={<Phone className="h-4 w-4" />}>
                {phone}
              </ContactRow>
            ))}
            {c.emails.length === 0 && c.phones.length === 0 && (
              <span className="text-zinc-400">No phone or email in the resume</span>
            )}
            {[
              ['LinkedIn', c.linkedin_url],
              ['GitHub', c.github_url],
              ['Portfolio', c.portfolio_url],
            ]
              .filter(([, url]) => url)
              .map(([label, url]) => (
                <a key={label} href={url!} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 text-sky-700 hover:underline">
                  <ExternalLink className="h-4 w-4" /> {label}
                </a>
              ))}
          </div>
        </Card>

        <Card className="p-5">
          <SectionTitle>Skills</SectionTitle>
          <ul className="flex flex-col gap-1.5 text-sm">
            {c.skill_details.map((s) => (
              <li key={s.name} className="flex justify-between gap-3">
                <span>{s.name}</span>
                <span className="text-zinc-400">{s.years !== null ? `${s.years} yr${s.years === 1 ? '' : 's'}` : ''}</span>
              </li>
            ))}
          </ul>
        </Card>

        {c.resume && (
          <Card className="p-5">
            <SectionTitle>Resume</SectionTitle>
            <a
              href={api.resumeDownloadUrl(c.resume.id)}
              className="inline-flex items-center gap-2 text-sm text-sky-700 hover:underline"
            >
              <Download className="h-4 w-4" /> {c.resume.file_name}
            </a>
          </Card>
        )}

        <Link to="/search" className="text-center text-sm text-zinc-500 hover:text-zinc-800">
          New search
        </Link>
      </aside>
    </div>
  )
}

function ContactRow({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 break-all text-zinc-700">
      <span className="text-zinc-400">{icon}</span>
      {children}
    </span>
  )
}

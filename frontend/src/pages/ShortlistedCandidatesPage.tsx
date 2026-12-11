import { Link } from 'react-router'
import { EmptyState } from '../components/SharedUi'

// Shortlisting is not built yet. This page will list candidates a recruiter
// shortlisted from search results once the backend supports it.
export function ShortlistedCandidatesPage() {
  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">Shortlisted candidates</h1>
      <p className="mt-1 text-zinc-500">0 candidates</p>
      <div className="mt-6">
        <EmptyState title="No shortlisted candidates yet">
          Candidates you shortlist from{' '}
          <Link to="/search" className="text-sky-700 hover:underline">
            search results
          </Link>{' '}
          will appear here.
        </EmptyState>
      </div>
    </div>
  )
}

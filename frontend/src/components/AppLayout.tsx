import { Bookmark, FileUp, Search } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { cx } from '../lib/formatters'

// Shortlisting is not built yet, so the count is always 0 for now.
const SHORTLIST_COUNT = 0

const nav = [
  { to: '/search', label: 'Search', icon: Search, count: undefined },
  { to: '/shortlisted', label: 'Shortlisted', icon: Bookmark, count: SHORTLIST_COUNT },
  { to: '/import', label: 'Import candidates', icon: FileUp, count: undefined },
]

export function AppLayout() {
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-zinc-200 bg-white px-3 py-5 md:flex">
        <div className="mb-6 px-3 text-[15px] font-semibold">Candidate Sourcing</div>
        <nav className="flex flex-col gap-1">
          {nav.map(({ to, label, icon: Icon, count }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cx(
                  'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm',
                  isActive ? 'bg-zinc-100 font-medium text-zinc-900' : 'text-zinc-600 hover:bg-zinc-50',
                )
              }
            >
              <Icon className="h-4 w-4" />
              <span className="flex-1">{label}</span>
              {count !== undefined && (
                <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600">{count}</span>
              )}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top nav for small screens */}
        <nav className="flex gap-1 border-b border-zinc-200 bg-white px-4 py-2 md:hidden">
          {nav.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cx('rounded-md px-2.5 py-1.5 text-sm', isActive ? 'bg-zinc-100 font-medium' : 'text-zinc-600')
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <main className="mx-auto w-full max-w-5xl px-4 py-8 md:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

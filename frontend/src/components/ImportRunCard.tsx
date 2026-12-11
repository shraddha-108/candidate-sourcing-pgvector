import { Loader2 } from 'lucide-react'
import { Link } from 'react-router'
import { isRunActive, type IngestionRun } from '../services/backendTypes'
import { cx, formatDateTime } from '../lib/formatters'

/** One import (a batch of uploaded resumes) with its progress bar and counts. */
export function ImportRunCard({ run }: { run: IngestionRun }) {
  const finished = run.indexed_count + run.duplicate_count + run.failed_count
  const pct = run.total_files ? Math.round((finished / run.total_files) * 100) : 0
  const active = isRunActive(run)
  return (
    <Link to={`/import/${run.id}`} className="block rounded-2xl border border-zinc-200 bg-white p-4 hover:border-zinc-300">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">
          {run.total_files} file{run.total_files === 1 ? '' : 's'}
          <span className="ml-2 text-sm font-normal text-zinc-500">
            {run.source === 'zip' ? 'ZIP' : 'Upload'} · {formatDateTime(run.started_at)}
          </span>
        </p>
        <ImportStatusBadge run={run} />
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-zinc-100">
        <div
          className={cx('h-full rounded-full transition-all', active ? 'bg-sky-500' : 'bg-emerald-500')}
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-2 text-sm text-zinc-500">
        {active ? `Processing ${finished} of ${run.total_files} files · ` : ''}
        {run.indexed_count} added · {run.duplicate_count} duplicate{run.duplicate_count === 1 ? '' : 's'} ·{' '}
        {run.failed_count} failed
      </p>
    </Link>
  )
}

function ImportStatusBadge({ run }: { run: IngestionRun }) {
  if (run.status === 'running')
    return (
      <span className="inline-flex items-center gap-1 text-sm text-sky-700">
        <Loader2 className="h-3.5 w-3.5 animate-spin" /> Processing
      </span>
    )
  if (run.status === 'waiting_batch')
    return (
      <span className="inline-flex items-center gap-1 text-sm text-sky-700">
        <Loader2 className="h-3.5 w-3.5 animate-spin" /> In the bulk AI queue
      </span>
    )
  if (run.status === 'failed') return <span className="text-sm text-rose-700">Failed</span>
  if (run.status === 'cancelled') return <span className="text-sm text-zinc-500">Cancelled</span>
  return <span className="text-sm text-emerald-700">Completed</span>
}

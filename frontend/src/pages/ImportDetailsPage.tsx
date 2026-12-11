import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Copy, Loader2, Trash2, XCircle } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../services/backendClient'
import { isRunActive, type FileStatus, type IngestionRunDetail } from '../services/backendTypes'
import { ImportRunCard } from '../components/ImportRunCard'
import { Button, Card, ErrorBox, Spinner } from '../components/SharedUi'
import { cx } from '../lib/formatters'

// The wording comes from the backend (file.message); this only picks colour and icon.
type Look = { className: string; icon: typeof CheckCircle2 | null; spin?: boolean }
const IN_PROGRESS: Look = { className: 'text-sky-700', icon: Loader2, spin: true }
const fileLook: Record<FileStatus, Look> = {
  queued: { className: 'text-zinc-500', icon: null },
  text_ready: IN_PROGRESS,
  extracting: IN_PROGRESS,
  extracted: IN_PROGRESS,
  saved: { className: 'text-emerald-700', icon: CheckCircle2 }, // final until search (embeddings) exists
  searchable: { className: 'text-emerald-700', icon: CheckCircle2 },
  duplicate: { className: 'text-amber-700', icon: Copy },
  failed: { className: 'text-rose-700', icon: XCircle },
}

// Every poll is a billed database operation: 3 s while files are being processed,
// 30 s while they wait in an OpenAI batch, nothing once the import is finished.
function pollInterval(run: IngestionRunDetail | undefined): number | false {
  if (!run || !isRunActive(run)) return false
  return run.status === 'waiting_batch' ? 30_000 : 3_000
}

/** One import: the status of every file in it. */
export function ImportDetailsPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const run = useQuery({
    queryKey: ['run', id],
    queryFn: () => api.getIngestionRun(id),
    refetchInterval: (q) => pollInterval(q.state.data),
  })

  const deleteFile = useMutation({
    mutationFn: (fileId: string) => api.deleteResume(fileId),
    onSuccess: (_, fileId) => {
      qc.invalidateQueries({ queryKey: ['runs'] })
      // Deleting the last file deletes the import too.
      if (run.data && run.data.files.length <= 1 && run.data.files[0]?.id === fileId) navigate('/import')
      else qc.invalidateQueries({ queryKey: ['run', id] })
    },
  })
  const deleteImport = useMutation({
    mutationFn: () => api.deleteImport(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['runs'] })
      navigate('/import')
    },
  })

  const confirmDeleteFile = (fileId: string, name: string) => {
    if (window.confirm(`Delete "${name}"?

The file and everything read from it are removed. If it is the candidate's only resume, the candidate is deleted too. This cannot be undone.`))
      deleteFile.mutate(fileId)
  }
  const confirmDeleteImport = () => {
    const n = run.data?.files.length ?? 0
    if (window.confirm(`Delete this whole import (${n} file${n === 1 ? '' : 's'})?

Every file and everything read from them are removed, including candidates built only from these resumes. This cannot be undone.`))
      deleteImport.mutate()
  }

  return (
    <div>
      <div className="flex items-center justify-between">
        <Link to="/import" className="text-sm text-zinc-500 hover:text-zinc-800">
          ← All imports
        </Link>
        {run.data && (
          <Button onClick={confirmDeleteImport} disabled={deleteImport.isPending} className="text-rose-700">
            {deleteImport.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
            Delete import
          </Button>
        )}
      </div>
      {(deleteFile.isError || deleteImport.isError) && (
        <div className="mt-4">
          <ErrorBox error={deleteFile.error ?? deleteImport.error} />
        </div>
      )}
      {run.isPending && <Spinner />}
      {run.isError && <ErrorBox error={run.error} />}
      {run.data && (
        <>
          <div className="mt-4">
            <ImportRunCard run={run.data} />
          </div>
          <Card className="mt-6 overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-zinc-50 text-left text-zinc-500">
                <tr>
                  <th className="px-4 py-2.5 font-medium">File</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="hidden px-4 py-2.5 font-medium sm:table-cell">Candidate</th>
                  <th className="w-12 px-2 py-2.5"><span className="sr-only">Delete</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {run.data.files.map((f) => {
                  const look = fileLook[f.status] ?? fileLook.queued
                  const Icon = look.icon
                  return (
                    <tr key={f.id} className="align-top">
                      <td className="max-w-0 px-4 py-2.5">
                        <p className="truncate" title={f.file_name}>
                          {f.file_name}
                        </p>
                        {f.warnings.length > 0 && (
                          <details className="mt-1 text-xs text-amber-700">
                            <summary className="inline-flex cursor-pointer items-center gap-1">
                              <AlertTriangle className="h-3.5 w-3.5" /> Check details ({f.warnings.length})
                            </summary>
                            <ul className="mt-1 list-disc pl-5">
                              {f.warnings.map((w) => (
                                <li key={w}>{w}</li>
                              ))}
                            </ul>
                          </details>
                        )}
                      </td>
                      <td className={cx('px-4 py-2.5', look.className)}>
                        <span className="inline-flex items-center gap-1.5">
                          {Icon && <Icon className={cx('h-3.5 w-3.5 shrink-0', look.spin && 'animate-spin')} />}
                          {f.message}
                        </span>
                      </td>
                      <td className="hidden px-4 py-2.5 sm:table-cell">
                        {f.candidate_id ? (
                          <Link to={`/candidates/${f.candidate_id}`} className="text-sky-700 hover:underline">
                            {f.candidate_name ?? 'View candidate'}
                          </Link>
                        ) : (
                          <span className="text-zinc-400">—</span>
                        )}
                      </td>
                      <td className="px-2 py-2">
                        <button
                          onClick={() => confirmDeleteFile(f.id, f.file_name)}
                          disabled={deleteFile.isPending}
                          className="rounded-md p-1.5 text-zinc-400 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
                          aria-label={`Delete ${f.file_name}`}
                          title="Delete this resume"
                        >
                          {deleteFile.isPending && deleteFile.variables === f.id ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <Trash2 className="h-4 w-4" />
                          )}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  )
}

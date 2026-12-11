import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileUp, Loader2 } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { api } from '../services/backendClient'
import { isRunActive } from '../services/backendTypes'
import { ImportRunCard } from '../components/ImportRunCard'
import { Button, EmptyState, ErrorBox, SectionTitle, Spinner } from '../components/SharedUi'
import { cx } from '../lib/formatters'

const ACCEPT = '.pdf,.docx,.doc,.rtf,.zip'
const MAX_FILES = 500

/** Drag-and-drop resume upload plus the list of recent imports. */
export function ImportCandidatesPage() {
  const qc = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const runs = useQuery({
    queryKey: ['runs'],
    queryFn: api.listIngestionRuns,
    // Keep polling while any import is still processing.
    refetchInterval: (q) => (q.state.data?.some(isRunActive) ? 3000 : false),
  })

  const upload = useMutation({
    mutationFn: (files: File[]) => api.uploadResumes(files),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['runs'] }),
  })

  const send = (list: FileList | null) => {
    if (!list?.length) return
    upload.mutate(Array.from(list).slice(0, MAX_FILES))
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    send(e.dataTransfer.files)
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">Import candidates</h1>
      <p className="mt-1 text-zinc-500">PDF, DOCX or DOC files, or one ZIP of resumes. Duplicates are detected automatically.</p>

      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cx(
          'mt-6 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-14 text-center transition-colors',
          dragging ? 'border-zinc-500 bg-zinc-100' : 'border-zinc-300 bg-white',
        )}
      >
        <FileUp className="h-8 w-8 text-zinc-400" />
        <p className="mt-3 font-medium">Drag and drop files here</p>
        <p className="text-sm text-zinc-500">Up to {MAX_FILES} files at once</p>
        <Button variant="primary" className="mt-4" onClick={() => inputRef.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Choose files
        </Button>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => {
            send(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {upload.isError && (
        <div className="mt-4">
          <ErrorBox error={upload.error} />
        </div>
      )}

      <div className="mt-10">
        <SectionTitle>Recent imports</SectionTitle>
        {runs.isPending && <Spinner />}
        {runs.isError && <ErrorBox error={runs.error} />}
        {runs.data && runs.data.length === 0 && <EmptyState title="No imports yet" />}
        {runs.data && runs.data.length > 0 && (
          <div className="flex flex-col gap-3">
            {runs.data.map((r) => (
              <ImportRunCard key={r.id} run={r} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

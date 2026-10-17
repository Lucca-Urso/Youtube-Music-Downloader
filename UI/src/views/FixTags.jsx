import { useEffect, useState } from 'react'
import { call } from '../api'
import { Button, Card, Checkbox, ErrorBox, Notice, PageHeader, Spinner, StatusIcon } from '../components/ui'
import Tutorial, { TutorialButton, useTutorial } from '../components/Tutorial'
import { usePolling } from '../hooks/usePolling'
import { useSetToggle } from '../hooks/useSetToggle'

const SOURCES = [
  { id: '', label: 'Detect from existing tags' },
  { id: 'spotify', label: 'Spotify' },
  { id: 'soundcloud', label: 'SoundCloud' },
  { id: 'youtube', label: 'YouTube' },
]

export default function FixTags({ onBack }) {
  const [step, setStep] = useState('setup')
  const [folder, setFolder] = useState(null)
  const [source, setSource] = useState('')
  const [folderGenre, setFolderGenre] = useState(true)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [armed, setArmed] = useState(false)
  const checked = useSetToggle()
  const [status] = usePolling('get_migration_status', step === 'scanning')
  const tutorial = useTutorial()

  useEffect(() => {
    call('migration_default_folder').then(setFolder)
  }, [])

  useEffect(() => {
    if (step !== 'scanning' || !status || status.running) return
    if (status.error) {
      setError(status.error)
      setStep('setup')
      return
    }
    checked.replace(status.plans.filter((p) => p.changes.length).map((p) => p.path))
    setStep('review')
  }, [status, step])

  const pickFolder = async () => {
    const path = await call('select_folder')
    if (path) setFolder(path)
  }

  const scan = async () => {
    setError(null)
    setResult(null)
    const started = await call('start_migration_scan', folder, source || null, folderGenre)
    if (started?.error) {
      setError(started.error)
      return
    }
    setStep('scanning')
  }

  const apply = async () => {
    if (!armed) {
      setArmed(true)
      return
    }
    setArmed(false)
    setStep('applying')
    const outcome = await call('apply_migration', [...checked.selected])
    if (outcome.error) {
      setError(outcome.error)
      setStep('review')
      return
    }
    setResult(outcome)
    setStep('done')
  }

  const pending = status?.plans.filter((p) => p.changes.length) ?? []
  const unreadable = status?.plans.filter((p) => p.error) ?? []
  const untouched = (status?.plans.length ?? 0) - pending.length - unreadable.length

  return (
    <div className="mx-auto flex min-h-screen max-w-2xl flex-col px-8 pb-12">
      <PageHeader
        title="Fix tags"
        subtitle="Bring older downloads up to the current RekordBox-ready format"
        onBack={onBack}
        action={<TutorialButton onClick={tutorial.toggle} open={tutorial.open} />}
      />
      <Tutorial id="fixtags" open={tutorial.open} onClose={tutorial.close} />

      {step === 'setup' && (
        <div className="flex flex-col gap-5">
          <Card className="p-6">
            <h2 className="text-[13px] font-medium text-zinc-400">Folder to check</h2>
            <div className="mt-3 flex items-center gap-3">
              <Button variant="secondary" onClick={pickFolder}>
                Choose folder
              </Button>
              <p className="min-w-0 flex-1 truncate text-xs text-zinc-400">{folder}</p>
            </div>
            <p className="mt-3 text-xs text-zinc-600">Subfolders are included. Nothing is deleted or moved.</p>
          </Card>

          <Card className="p-6">
            <h2 className="text-[13px] font-medium text-zinc-400">Where did these tracks come from?</h2>
            <p className="mt-1 text-xs text-zinc-600">Used only for files that have no provider tag yet.</p>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {SOURCES.map((option) => (
                <button
                  key={option.id}
                  onClick={() => setSource(option.id)}
                  className={`rounded-xl border px-3 py-2.5 text-left text-sm transition-colors ${
                    source === option.id ? 'border-[#0a84ff] bg-[#0a84ff]/10 text-zinc-100' : 'border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.06]'
                  }`}
                >
                  {option.label}
                </button>
              ))}
            </div>
            <label className="mt-4 flex cursor-pointer items-center gap-3 text-sm text-zinc-300">
              <Checkbox checked={folderGenre} onChange={setFolderGenre} />
              Use the folder name as genre when a track has none
            </label>
          </Card>

          <ErrorBox>{error}</ErrorBox>

          <Button onClick={scan} disabled={!folder} className="self-end">
            Check files
          </Button>
        </div>
      )}

      {step === 'scanning' && (
        <div className="flex flex-1 flex-col items-center justify-center gap-4 pb-24">
          <Spinner className="h-8 w-8" />
          <p className="text-sm text-zinc-400">Reading tags...</p>
        </div>
      )}

      {step === 'review' && status && (
        <div className="flex flex-col gap-5">
          <div>
            <h2 className="text-lg font-semibold text-white">
              {pending.length} of {status.plans.length} files need changes
            </h2>
            <p className="text-[13px] text-zinc-500">
              {untouched} already up to date{unreadable.length ? ` · ${unreadable.length} unreadable` : ''}
            </p>
            <p className="truncate text-xs text-zinc-600">{status.folder}</p>
          </div>

          {pending.length === 0 && (
            <div className="flex flex-col items-center py-8 text-center">
              <StatusIcon ok />
              <h3 className="mt-4 text-lg font-semibold text-white">Everything is already in the current format</h3>
            </div>
          )}

          {pending.length > 0 && (
            <Card className="overflow-hidden">
              <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-3">
                <span className="text-[13px] font-medium text-zinc-200">Changes to apply</span>
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-zinc-500">{checked.size} selected</span>
                  <span className="text-zinc-700">·</span>
                  <button onClick={() => checked.replace(pending.map((p) => p.path))} className="text-[#0a84ff] hover:underline">
                    Select all
                  </button>
                  <span className="text-zinc-700">·</span>
                  <button onClick={checked.clear} className="text-[#0a84ff] hover:underline">
                    Clear
                  </button>
                </div>
              </div>
              <div className="max-h-[360px] overflow-y-auto">
                {pending.map((plan) => (
                  <div
                    key={plan.path}
                    onClick={() => checked.toggle(plan.path)}
                    className="flex cursor-pointer items-start gap-4 border-t border-white/[0.05] px-5 py-3 transition-colors first:border-t-0 hover:bg-white/[0.04]"
                  >
                    <Checkbox checked={checked.has(plan.path)} onChange={() => checked.toggle(plan.path)} />
                    <div className="min-w-0 flex-1">
                      <p className={`truncate text-sm ${checked.has(plan.path) ? 'text-zinc-100' : 'text-zinc-500'}`}>{plan.name}</p>
                      <p className="truncate text-xs text-zinc-600">{plan.changes.join(' · ')}</p>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {unreadable.length > 0 && (
            <Notice>
              {unreadable.length} file(s) could not be read as MP3 and were skipped: {unreadable.map((p) => p.name).join(', ')}
            </Notice>
          )}

          <ErrorBox>{error}</ErrorBox>

          <div className="flex items-center justify-between">
            <Button variant="ghost" onClick={() => setStep('setup')}>
              Back
            </Button>
            <div className="flex items-center gap-3">
              {armed && <span className="text-xs text-[#ff9f0a]">Tags are rewritten in place. Audio is not changed.</span>}
              <Button onClick={apply} disabled={!checked.size}>
                {armed ? 'Confirm' : `Update ${checked.size} ${checked.size === 1 ? 'file' : 'files'}`}
              </Button>
            </div>
          </div>
        </div>
      )}

      {step === 'applying' && (
        <div className="flex flex-1 flex-col items-center justify-center gap-4 pb-24">
          <Spinner className="h-8 w-8" />
          <p className="text-sm text-zinc-400">Rewriting tags...</p>
        </div>
      )}

      {step === 'done' && result && (
        <div className="flex flex-col items-center py-12 text-center">
          <StatusIcon ok={!result.failed} />
          <h2 className="mt-4 text-xl font-semibold text-white">
            {result.updated} {result.updated === 1 ? 'file' : 'files'} updated
            {result.failed ? ` · ${result.failed} failed` : ''}
          </h2>
          <p className="mt-1 max-w-md text-[13px] text-zinc-500">
            Tracks already in RekordBox keep their old info until you reload their tags there (right-click → Reload Tag) or sync the folder again.
          </p>
          <div className="mt-6 flex gap-3">
            <Button variant="secondary" onClick={() => setStep('setup')}>
              Check another folder
            </Button>
            <Button onClick={onBack}>Done</Button>
          </div>
        </div>
      )}
    </div>
  )
}

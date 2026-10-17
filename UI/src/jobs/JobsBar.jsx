import { useState } from 'react'
import { useJobs } from './JobsContext'

const STAGE_LABEL = {
  analyzing: 'Reading playlists',
  comparing: 'Comparing',
  matching: 'Matching',
  downloading: 'Downloading',
  planning: 'Checking RekordBox',
  review: 'Waiting for you',
  idle: 'Waiting for you',
  working: 'Working',
}

export default function JobsBar() {
  const { tabs, active, summaries, limit, setActive, closeTab, goHome } = useJobs()
  const [open, setOpen] = useState(false)

  if (!tabs.length) return null

  const byId = Object.fromEntries(summaries.map((job) => [job.id, job]))
  const busy = tabs.filter((tab) => byId[tab.id]?.busy).length

  return (
    <div className="fixed top-4 right-4 z-40 flex flex-col items-end gap-2">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 rounded-full border border-white/[0.1] bg-zinc-900/95 px-4 py-2 text-sm font-medium text-zinc-200 shadow-lg shadow-black/40 backdrop-blur transition-colors hover:border-white/[0.2]"
      >
        {busy > 0 && <span className="h-2 w-2 animate-pulse rounded-full bg-[#0a84ff]" />}
        {busy > 0 ? `${busy} running` : `${tabs.length} open`}
        <span className="text-xs text-zinc-500">
          {tabs.length}/{limit}
        </span>
      </button>

      {open && (
        <div className="w-80 overflow-hidden rounded-2xl border border-white/[0.1] bg-zinc-900/95 shadow-xl shadow-black/50 backdrop-blur">
          {tabs.map((tab) => {
            const job = byId[tab.id] || {}
            const isActive = active === tab.id
            const progress = job.total ? Math.round((job.done / job.total) * 100) : null
            return (
              <div
                key={tab.id}
                className={`border-b border-white/[0.06] px-4 py-3 last:border-b-0 ${isActive ? 'bg-[#0a84ff]/10' : ''}`}
              >
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => {
                      setActive(tab.id)
                      setOpen(false)
                    }}
                    className="min-w-0 flex-1 text-left"
                  >
                    <p className="truncate text-sm text-zinc-100">{job.label || tab.label || (tab.view === 'synchronizer' ? 'Synchronizer' : 'Downloader')}</p>
                    <p className="truncate text-xs text-zinc-500">
                      {tab.view === 'synchronizer' ? 'Sync' : 'Download'} · {STAGE_LABEL[job.stage] || 'Waiting for you'}
                      {job.stage === 'downloading' && job.total ? ` · ${job.done}/${job.total}` : ''}
                    </p>
                    {job.active?.length > 0 && <p className="truncate text-[11px] text-zinc-600">{job.active.join(' · ')}</p>}
                  </button>
                  {!job.busy && (
                    <button
                      onClick={() => closeTab(tab.id)}
                      aria-label="Close"
                      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-zinc-500 transition-colors hover:bg-white/[0.08] hover:text-zinc-200"
                    >
                      <svg viewBox="0 0 12 12" className="h-3 w-3 fill-none stroke-current" strokeWidth="2" strokeLinecap="round">
                        <path d="M3 3l6 6M9 3l-6 6" />
                      </svg>
                    </button>
                  )}
                </div>
                {progress !== null && job.busy && (
                  <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/[0.08]">
                    <div className="h-full rounded-full bg-[#0a84ff] transition-all duration-500" style={{ width: `${progress}%` }} />
                  </div>
                )}
              </div>
            )
          })}
          {active && (
            <button
              onClick={() => {
                goHome()
                setOpen(false)
              }}
              className="w-full border-t border-white/[0.08] px-4 py-2.5 text-left text-xs text-[#0a84ff] hover:bg-white/[0.04]"
            >
              Back to home (keeps everything running)
            </button>
          )}
        </div>
      )}
    </div>
  )
}

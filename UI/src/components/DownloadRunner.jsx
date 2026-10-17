import { useEffect, useState } from 'react'
import { call } from '../api'
import { Button, Card, Spinner, StatusIcon } from './ui'
import { useSteadyInterval } from '../hooks/useSteadyInterval'

function ActiveTrack({ item }) {
  const percent = item.percent ?? null
  return (
    <div className="flex flex-col gap-1.5">
      <p className="flex items-center gap-2.5 text-sm text-zinc-300">
        <Spinner className="h-4 w-4" />
        <span className="truncate">
          {item.retrying ? `Retrying on ${item.provider}: ` : ''}
          {item.title}
        </span>
      </p>
      <div className="ml-[26px] flex items-center gap-3">
        <div className="h-1 flex-1 overflow-hidden rounded-full bg-white/[0.08]">
          <div
            className={`h-full rounded-full bg-[#0a84ff] transition-all duration-300 ${percent === null ? 'w-1/4 animate-pulse' : ''}`}
            style={percent !== null ? { width: `${Math.min(100, percent)}%` } : undefined}
          />
        </div>
        <span className="w-[55%] truncate text-xs text-zinc-500">{item.message}</span>
      </div>
    </div>
  )
}

export default function DownloadRunner({
  jobId = null,
  videos,
  playlistName,
  onReset,
  resetLabel = 'New download',
  operation = 'youtube',
  outputDirectory = null,
  starter = null,
  onDone = null,
  doneActions = null,
}) {
  const [status, setStatus] = useState(null)
  const [outputDir, setOutputDir] = useState(null)
  const [started, setStarted] = useState(false)
  const [done, setDone] = useState(false)
  const [stopArmed, setStopArmed] = useState(false)
  const [stopping, setStopping] = useState(false)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const dir = starter
        ? await starter()
        : await call('start_download', videos, playlistName, operation, outputDirectory, jobId)
      if (cancelled) return
      setOutputDir(typeof dir === 'string' ? dir : dir?.error || null)
      setStarted(true)
    })()
    return () => {
      cancelled = true
    }
  }, [])

  useSteadyInterval(
    async () => {
      const s = await call('get_status', jobId)
      setStatus(s)
      if (!s.running && (s.items.length >= videos.length || s.cancelled)) {
        setDone(true)
        if (onDone) onDone(s)
      }
    },
    800,
    started && !done,
  )

  const stop = async () => {
    if (!stopArmed) {
      setStopArmed(true)
      return
    }
    setStopArmed(false)
    setStopping(true)
    await call('cancel_download', jobId)
  }

  if (done && status) {
    const failed = status.items.filter((i) => !i.ok && i.error !== 'Cancelled')
    const succeeded = status.items.filter((i) => i.ok)
    const notDownloaded = videos.length - succeeded.length - failed.length
    return (
      <div className="flex flex-col gap-5">
        <div className="flex flex-col items-center py-8 text-center">
          <StatusIcon ok={!failed.length && !status.cancelled} />
          <h2 className="mt-4 text-xl font-semibold text-white">
            {status.cancelled ? 'Download stopped' : `${succeeded.length} of ${status.total} tracks downloaded`}
          </h2>
          <p className="mt-1 text-[13px] text-zinc-500">
            {status.cancelled
              ? `${succeeded.length} finished and kept · ${notDownloaded} not downloaded${failed.length ? ` · ${failed.length} failed` : ''}`
              : outputDir}
          </p>
          {status.cancelled && <p className="mt-1 text-xs text-zinc-600">{outputDir}</p>}
        </div>

        {failed.length > 0 && (
          <Card className="max-h-[240px] overflow-y-auto">
            <div className="border-b border-white/[0.06] px-5 py-3 text-[13px] font-medium text-[#ff6961]">Failed downloads</div>
            {failed.map((item, index) => (
              <div key={`${item.id}-${index}`} className="border-t border-white/[0.05] px-5 py-3 first:border-t-0">
                <p className="truncate text-sm text-zinc-300">{item.title}</p>
                <p className="truncate text-xs text-zinc-600">{item.url}</p>
                {item.error && <p className="mt-0.5 break-words text-xs text-[#ff6961]">{item.error}</p>}
              </div>
            ))}
          </Card>
        )}

        {succeeded.length > 0 && (
          <Card className="max-h-[280px] overflow-y-auto">
            <div className="border-b border-white/[0.06] px-5 py-3 text-[13px] font-medium text-zinc-300">Downloaded</div>
            {succeeded.map((item, index) => (
              <div key={`${item.id}-${index}`} className="flex items-center gap-4 border-t border-white/[0.05] px-5 py-3 first:border-t-0">
                <StatusIcon ok />
                <span className="flex-1 truncate text-sm text-zinc-300">{item.title}</span>
                <span className="shrink-0 text-[11px] text-zinc-600">{item.provider}</span>
              </div>
            ))}
          </Card>
        )}

        <div className="flex items-center justify-center gap-3">
          <Button variant="secondary" onClick={() => call('open_output_directory', jobId)}>
            Open folder
          </Button>
          {doneActions || <Button onClick={onReset}>{resetLabel}</Button>}
        </div>
      </div>
    )
  }

  const finished = status?.items.length ?? 0

  return (
    <div className="flex flex-col gap-5">
      <Card className="p-6">
        <div className="mb-3 flex items-center justify-between gap-4 text-sm">
          <span className="font-medium text-zinc-200">{stopping ? 'Stopping after the current step...' : 'Downloading'}</span>
          <div className="flex items-center gap-3">
            <span className="text-zinc-500">
              {finished} / {status?.total ?? '...'}
            </span>
            <Button variant="danger" onClick={stop} disabled={stopping || !started} className="px-4 py-1.5 text-[13px]">
              {stopping ? 'Stopping...' : stopArmed ? 'Confirm stop' : 'Stop'}
            </Button>
          </div>
        </div>
        {stopArmed && !stopping && (
          <p className="mb-3 text-xs text-[#ff9f0a]">Finished tracks stay on disk. Tracks in progress are discarded.</p>
        )}
        <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
          <div
            className="h-full rounded-full bg-[#0a84ff] transition-all duration-500"
            style={{ width: `${status?.total ? (finished / status.total) * 100 : 0}%` }}
          />
        </div>
        {status?.paused && (
          <div className="mt-4 rounded-xl border border-[#ff9f0a]/30 bg-[#ff9f0a]/10 px-4 py-3 text-sm text-[#ff9f0a]">
            Paused to avoid a block. Resuming in {status.resume_in}s.
          </div>
        )}
        {status?.shared_jobs && Object.values(status.shared_jobs).some((n) => n > 1) && (
          <p className="mt-3 text-xs text-zinc-500">
            Sharing the download slots with {Math.max(...Object.values(status.shared_jobs)) - 1} other operation(s): waits between tracks are longer to stay under the radar.
          </p>
        )}
        {status?.active?.length > 0 && (
          <div className="mt-5 flex flex-col gap-4">
            {status.active.map((item, index) => (
              <ActiveTrack key={`${item.id}-${index}`} item={item} />
            ))}
          </div>
        )}
      </Card>

      {status?.items.length > 0 && (
        <Card className="max-h-[300px] overflow-y-auto">
          {[...status.items].reverse().map((item, index) => (
            <div key={`${item.id}-${index}`} className={`flex items-center gap-4 px-5 py-3 ${index > 0 ? 'border-t border-white/[0.05]' : ''}`}>
              <StatusIcon ok={item.ok} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-zinc-300">{item.title}</p>
                {!item.ok && item.error && <p className="truncate text-xs text-[#ff6961]">{item.error}</p>}
              </div>
              <span className="shrink-0 text-[11px] text-zinc-600">{item.provider}</span>
            </div>
          ))}
        </Card>
      )}
    </div>
  )
}

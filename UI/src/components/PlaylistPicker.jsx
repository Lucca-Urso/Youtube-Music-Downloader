import { useEffect, useState } from 'react'
import { call } from '../api'
import { Button, Card, ErrorBox, Spinner } from './ui'

export default function PlaylistPicker({ folder, onConfirm, onBack, backLabel = 'Back', confirmLabel = 'Continue' }) {
  const [info, setInfo] = useState(null)
  const [mode, setMode] = useState('existing')
  const [selected, setSelected] = useState('')
  const [name, setName] = useState('')
  const [filter, setFilter] = useState('')

  useEffect(() => {
    call('rekordbox_playlists', folder).then((result) => {
      setInfo(result)
      if (result.error) return
      if (result.exists) {
        setMode('existing')
        setSelected(result.suggestion)
      } else {
        setMode(result.playlists.length ? 'existing' : 'new')
        setName(result.suggestion || '')
      }
    })
  }, [folder])

  if (!info) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 pb-24">
        <Spinner className="h-8 w-8" />
        <p className="text-sm text-zinc-400">Reading your RekordBox playlists...</p>
      </div>
    )
  }

  if (info.error) {
    return (
      <div className="flex flex-col gap-5">
        <ErrorBox>{info.error}</ErrorBox>
        <Button variant="ghost" onClick={onBack} className="self-start">
          {backLabel}
        </Button>
      </div>
    )
  }

  const chosen = mode === 'existing' ? selected : name.trim()
  const duplicateName = mode === 'new' && info.playlists.some((p) => p.toLowerCase() === name.trim().toLowerCase())
  const visible = info.playlists.filter((p) => p.toLowerCase().includes(filter.toLowerCase()))

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h2 className="text-lg font-semibold text-white">Which RekordBox playlist should mirror this folder?</h2>
        <p className="text-[13px] text-zinc-500">
          {info.exists
            ? `A playlist named "${info.suggestion}" already exists and is selected.`
            : 'Pick an existing playlist or create a new one. Only playlist entries change; your collection is never touched.'}
        </p>
        {folder && <p className="truncate text-xs text-zinc-600">{folder}</p>}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <button
          onClick={() => setMode('existing')}
          disabled={!info.playlists.length}
          className={`rounded-2xl border p-4 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
            mode === 'existing' ? 'border-[#0a84ff] bg-[#0a84ff]/10' : 'border-white/[0.08] bg-white/[0.04] hover:bg-white/[0.07]'
          }`}
        >
          <p className="text-[15px] font-semibold text-zinc-100">Update an existing playlist</p>
          <p className="mt-1 text-[13px] text-zinc-500">{info.playlists.length} in RekordBox</p>
        </button>
        <button
          onClick={() => setMode('new')}
          className={`rounded-2xl border p-4 text-left transition-colors ${
            mode === 'new' ? 'border-[#0a84ff] bg-[#0a84ff]/10' : 'border-white/[0.08] bg-white/[0.04] hover:bg-white/[0.07]'
          }`}
        >
          <p className="text-[15px] font-semibold text-zinc-100">Create a new playlist</p>
          <p className="mt-1 text-[13px] text-zinc-500">You choose the name</p>
        </button>
      </div>

      {mode === 'existing' && (
        <Card className="overflow-hidden">
          <div className="border-b border-white/[0.06] p-3">
            <input
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Search playlists"
              className="w-full rounded-lg border border-white/[0.1] bg-black/40 px-3 py-2 text-sm text-zinc-100 placeholder-zinc-600 outline-none focus:border-[#0a84ff]"
            />
          </div>
          <div className="max-h-[260px] overflow-y-auto">
            {visible.map((playlist) => (
              <button
                key={playlist}
                onClick={() => setSelected(playlist)}
                className={`flex w-full items-center gap-3 border-t border-white/[0.05] px-5 py-3 text-left text-sm transition-colors first:border-t-0 hover:bg-white/[0.04] ${
                  selected === playlist ? 'text-[#0a84ff]' : 'text-zinc-300'
                }`}
              >
                <span className={`h-2 w-2 shrink-0 rounded-full ${selected === playlist ? 'bg-[#0a84ff]' : 'bg-white/20'}`} />
                <span className="truncate">{playlist}</span>
              </button>
            ))}
            {visible.length === 0 && <p className="px-5 py-4 text-sm text-zinc-600">No playlist matches.</p>}
          </div>
        </Card>
      )}

      {mode === 'new' && (
        <Card className="p-6">
          <label className="mb-1.5 block text-[13px] font-medium text-zinc-400">New playlist name</label>
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && chosen && !duplicateName && onConfirm(chosen)}
            className="w-full rounded-xl border border-white/[0.1] bg-black/40 px-4 py-3 text-sm text-zinc-100 outline-none focus:border-[#0a84ff]"
          />
          {duplicateName && (
            <p className="mt-2 text-xs text-[#ff9f0a]">A playlist with this name already exists. Pick it from the list instead to update it.</p>
          )}
        </Card>
      )}

      <div className="flex items-center justify-between">
        <Button variant="ghost" onClick={onBack}>
          {backLabel}
        </Button>
        <Button onClick={() => onConfirm(chosen)} disabled={!chosen || duplicateName}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  )
}

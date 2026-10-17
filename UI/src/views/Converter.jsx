import { useState } from 'react'
import { PageHeader } from '../components/ui'
import Tutorial, { TutorialButton, useTutorial } from '../components/Tutorial'
import PlaylistBuilder from './PlaylistBuilder'
import FixTags from './FixTags'

const OPTIONS = [
  {
    id: 'builder',
    title: 'Playlist Builder',
    description: 'Turn a playlist file (.xml / .txt) or a folder of music into RekordBox playlists.',
  },
  {
    id: 'fixtags',
    title: 'Fix tags',
    description: 'Update older downloads so artist, album, genre and source show up correctly in RekordBox.',
  },
]

export default function Converter({ onBack }) {
  const [tool, setTool] = useState(null)
  const tutorial = useTutorial()

  if (tool === 'builder') return <PlaylistBuilder onBack={() => setTool(null)} />
  if (tool === 'fixtags') return <FixTags onBack={() => setTool(null)} />

  return (
    <div className="mx-auto flex min-h-screen max-w-2xl flex-col px-8 pb-12">
      <PageHeader
        title="Converter"
        subtitle="Read what you already have and make it RekordBox-ready"
        onBack={onBack}
        action={<TutorialButton onClick={tutorial.toggle} open={tutorial.open} />}
      />
      <Tutorial id="converter" open={tutorial.open} onClose={tutorial.close} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {OPTIONS.map((option) => (
          <button
            key={option.id}
            onClick={() => setTool(option.id)}
            className="rounded-2xl border border-white/[0.08] bg-white/[0.04] p-6 text-left transition-colors hover:border-white/[0.16] hover:bg-white/[0.07]"
          >
            <h2 className="text-[15px] font-semibold text-zinc-100">{option.title}</h2>
            <p className="mt-1.5 text-[13px] leading-relaxed text-zinc-500">{option.description}</p>
          </button>
        ))}
      </div>
    </div>
  )
}

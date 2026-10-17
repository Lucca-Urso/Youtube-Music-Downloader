import { useState } from 'react'
import Home from './views/Home'
import Downloader from './views/Downloader'
import Synchronizer from './views/Synchronizer'
import PlaylistBuilder from './views/PlaylistBuilder'
import History from './views/History'
import Setup from './views/Setup'
import { JobsProvider, useJobs } from './jobs/JobsContext'
import JobsBar from './jobs/JobsBar'
import { ErrorBox } from './components/ui'

const TAB_VIEWS = { downloader: Downloader, synchronizer: Synchronizer }

function Shell() {
  const { tabs, active, openTab, goHome, setActive } = useJobs()
  const [page, setPage] = useState('home')
  const [limitError, setLimitError] = useState(null)

  const navigate = async (view) => {
    setLimitError(null)
    if (TAB_VIEWS[view]) {
      const result = await openTab(view)
      if (result.error) setLimitError(result.error)
      return
    }
    goHome()
    setPage(view)
  }

  const showPage = !active
  const toSetup = () => {
    goHome()
    setPage('setup')
  }

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <JobsBar />

      {showPage && page === 'home' && (
        <>
          {limitError && (
            <div className="mx-auto max-w-4xl px-8 pt-20">
              <ErrorBox>{limitError}</ErrorBox>
            </div>
          )}
          <Home onNavigate={navigate} />
        </>
      )}
      {showPage && page === 'builder' && <PlaylistBuilder onBack={() => setPage('home')} />}
      {showPage && page === 'history' && <History onBack={() => setPage('home')} />}
      {showPage && page === 'setup' && <Setup onBack={() => setPage('home')} />}

      {tabs.map((tab) => {
        const View = TAB_VIEWS[tab.view]
        return (
          <div key={tab.id} style={{ display: active === tab.id ? 'block' : 'none' }}>
            <View jobId={tab.id} onBack={() => { goHome(); setPage('home') }} onSetup={toSetup} />
          </div>
        )
      })}
    </div>
  )
}

export default function App() {
  return (
    <JobsProvider>
      <Shell />
    </JobsProvider>
  )
}

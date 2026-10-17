import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { call } from '../api'
import { useSteadyInterval } from '../hooks/useSteadyInterval'

const JobsContext = createContext(null)

export function JobsProvider({ children }) {
  const [tabs, setTabs] = useState([])
  const [active, setActive] = useState(null)
  const [summaries, setSummaries] = useState([])
  const [limit, setLimit] = useState(3)

  const refresh = useCallback(async () => {
    const result = await call('list_jobs')
    setSummaries(result.jobs)
    setLimit(result.limit)
  }, [])

  const hasBusy = summaries.some((job) => job.busy)
  useSteadyInterval(refresh, hasBusy ? 1000 : 4000, true)

  const openTab = useCallback(async (view, label) => {
    const created = await call('create_job', view, label || null)
    if (created.error) return { error: created.error }
    const tab = { id: created.id, view, label }
    setTabs((prev) => [...prev, tab])
    setActive(created.id)
    refresh()
    return tab
  }, [refresh])

  const closeTab = useCallback(async (id) => {
    const result = await call('remove_job', id)
    if (!result.ok) return false
    setTabs((prev) => prev.filter((tab) => tab.id !== id))
    setActive((current) => (current === id ? null : current))
    refresh()
    return true
  }, [refresh])

  const goHome = useCallback(() => setActive(null), [])

  const value = useMemo(
    () => ({ tabs, active, summaries, limit, openTab, closeTab, setActive, goHome, refresh }),
    [tabs, active, summaries, limit, openTab, closeTab, goHome, refresh],
  )

  return <JobsContext.Provider value={value}>{children}</JobsContext.Provider>
}

export function useJobs() {
  return useContext(JobsContext)
}

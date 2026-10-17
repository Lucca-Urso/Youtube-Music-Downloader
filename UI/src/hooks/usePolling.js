import { useState } from 'react'
import { call } from '../api'
import { useSteadyInterval } from './useSteadyInterval'

export function usePolling(method, running, interval = 700, ...args) {
  const [status, setStatus] = useState(null)
  const key = JSON.stringify(args)

  useSteadyInterval(
    async () => {
      const next = await call(method, ...JSON.parse(key))
      setStatus(next)
    },
    interval,
    running,
  )

  return [status, setStatus]
}

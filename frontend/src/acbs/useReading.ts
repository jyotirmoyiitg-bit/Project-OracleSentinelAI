import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api'

/** Loads one reading, again whenever a key changes. A failed reload keeps what is on the page. */
export function useReading<T>(load: ((signal: AbortSignal) => Promise<T>) | null, keys: unknown[]) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const loader = useRef(load)
  loader.current = load

  useEffect(() => {
    const run = loader.current
    if (!run) {
      setData(null)
      setError('')
      setLoading(false)
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setError('')
    run(controller.signal)
      .then((next) => { if (!controller.signal.aborted) setData(next) })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return
        setError(reason instanceof ApiError ? reason.message : 'The reading could not be completed.')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, keys)

  return { data, error, loading }
}

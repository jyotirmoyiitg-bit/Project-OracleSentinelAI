import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api'
import { isFresh, keepReading, keptReading } from '../readingCache'

/**
 * Loads one reading, again whenever a key changes. A failed reload keeps what is on the page.
 *
 * Phase 32: with a `cacheKey` (the database and the choices, not the refresh counter), the last reading is
 * kept. A view opened again shows it at once, and reads Oracle again only when it is older than 30 s or
 * when another key (Read again, the portal's refresh, a timer) changes.
 */
export function useReading<T>(load: ((signal: AbortSignal) => Promise<T>) | null, keys: unknown[], cacheKey?: string | null) {
  const [data, setData] = useState<T | null>(() => (cacheKey ? keptReading<T>(cacheKey)?.value ?? null : null))
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const loader = useRef(load)
  loader.current = load
  // The keys and the decision of the previous run. StrictMode runs an effect twice with the same keys.
  const previous = useRef<{ keys: string; cacheKey: string | null; skipped: boolean } | null>(null)

  useEffect(() => {
    const run = loader.current
    if (!run) {
      previous.current = null
      setData(null)
      setError('')
      setLoading(false)
      return
    }
    const key = cacheKey ?? null
    const joined = JSON.stringify(keys)
    const last = previous.current
    let skip = false
    if (key) {
      const kept = keptReading<T>(key)
      if (last && last.keys === joined) skip = last.skipped
      else if (!last || last.cacheKey !== key) {
        // A new choice, or the view was just opened: show what was kept, and leave Oracle alone if it is fresh.
        if (kept) setData(kept.value)
        skip = isFresh(kept)
      }
    }
    previous.current = { keys: joined, cacheKey: key, skipped: skip }
    if (skip) {
      setError('')
      setLoading(false)
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setError('')
    run(controller.signal)
      .then((next) => {
        if (controller.signal.aborted) return
        setData(next)
        if (key) keepReading(key, next)
      })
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

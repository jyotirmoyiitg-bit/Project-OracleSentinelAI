import { useEffect, useState } from 'react'
import { getAcbsStatus } from '../api'
import type { AcbsStatus } from './types'
import { useAcbsLicensed } from './acbsLicense'

// Checks already read in this browser tab, so moving between database tabs does not ask again.
const known = new Map<string, AcbsStatus>()
const listeners = new Set<() => void>()

/** Keep a check read by the ACBS EOD page (for example after Check again), so the tab bar follows it. */
export function rememberAcbsStatus(status: AcbsStatus) {
  known.set(status.database_id, status)
  listeners.forEach((listener) => listener())
}

export function forgetAcbsStatus() {
  known.clear()
}

/** Whether a database shows the ACBS EOD tab: the key includes ACBS Sentinel and the database hosts ACBS. */
export function useAcbsTab(databaseId: string | null | undefined): boolean {
  const licensed = useAcbsLicensed()
  const [, setVersion] = useState(0)
  useEffect(() => {
    const listener = () => setVersion((value) => value + 1)
    listeners.add(listener)
    return () => { listeners.delete(listener) }
  }, [])
  useEffect(() => {
    if (!licensed || !databaseId || known.has(databaseId)) return undefined
    const controller = new AbortController()
    getAcbsStatus(databaseId, controller.signal)
      .then((status) => { if (!controller.signal.aborted) rememberAcbsStatus(status) })
      .catch(() => { /* No tab when the check cannot be read; the page itself shows why. */ })
    return () => controller.abort()
  }, [databaseId, licensed])
  return licensed && !!databaseId && known.get(databaseId)?.show_tab === true
}

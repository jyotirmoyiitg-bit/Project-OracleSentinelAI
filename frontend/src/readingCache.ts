/**
 * Phase 32: the last reading of each database tab, kept in this page's memory.
 *
 * Opening a tab again shows its kept reading at once. A reading younger than FRESH_MS is not read
 * again; an older one is shown while a fresh reading runs in the background. Nothing is written to
 * browser storage: readings can hold details only an administrator may see, so they end with the
 * page or the sign-in.
 */
export const FRESH_MS = 30_000
export const MAX_ENTRIES = 40

export type Kept<T> = { value: T; at: number }

const store = new Map<string, Kept<unknown>>()

/** The kept reading under this key, marked as recently used. */
export function keptReading<T>(key: string): Kept<T> | null {
  const kept = store.get(key)
  if (!kept) return null
  store.delete(key)
  store.set(key, kept)
  return kept as Kept<T>
}

export function keepReading<T>(key: string, value: T, at = Date.now()): void {
  store.delete(key)
  store.set(key, { value, at })
  while (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value
    if (oldest === undefined) break
    store.delete(oldest)
  }
}

export function isFresh(kept: Kept<unknown> | null, now = Date.now()): boolean {
  return kept !== null && now - kept.at < FRESH_MS
}

/** Forget one key. */
export function forgetReading(key: string): void {
  store.delete(key)
}

/** Forget everything, or every key that names this database (`…:{id}` or `…:{id}:…`). */
export function forgetReadings(databaseId?: string): void {
  if (databaseId === undefined) {
    store.clear()
    return
  }
  for (const key of [...store.keys()]) {
    if (key.endsWith(`:${databaseId}`) || key.includes(`:${databaseId}:`)) store.delete(key)
  }
}

export function keptCount(): number {
  return store.size
}

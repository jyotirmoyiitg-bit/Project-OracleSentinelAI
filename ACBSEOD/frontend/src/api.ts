import type {
  BatchList, ConnectionCheck, CurrentEod, DatabaseList, EodRunHistory, ErrorLogTest, Registration, RegisteredDatabase, RunDateList,
  StepErrorLog, TnsAliasList,
} from './types'
import type { LicenseInfo } from './license'

export class ApiError extends Error {
  constructor(message: string, readonly status = 0) {
    super(message)
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) } })
  } catch (reason) {
    if (reason instanceof DOMException && reason.name === 'AbortError') throw reason
    throw new ApiError('The ACBS Sentinel backend could not be reached. Is it running on port 8020?')
  }
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null) as { detail?: unknown } | null
  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail
      : Array.isArray(body?.detail) ? 'The request was not valid.' : `Request failed (${response.status}).`
    throw new ApiError(detail, response.status)
  }
  return body as T
}

export const getDatabases = (signal?: AbortSignal) => request<DatabaseList>('/api/v1/databases', { signal })
export const getDatabase = (id: string, signal?: AbortSignal) => request<RegisteredDatabase>(`/api/v1/databases/${encodeURIComponent(id)}`, { signal })
export const getTnsAliases = (signal?: AbortSignal) => request<TnsAliasList>('/api/v1/databases/tns-aliases', { signal })
export const testConnection = (tnsAlias: string) => request<ConnectionCheck>('/api/v1/databases/test-connection', {
  method: 'POST', body: JSON.stringify({ tns_alias: tnsAlias }),
})
export const registerDatabase = (form: Registration) => request<RegisteredDatabase>('/api/v1/databases', {
  method: 'POST', body: JSON.stringify(form),
})
export const recheckDatabase = (id: string) => request<{ database: RegisteredDatabase; check: ConnectionCheck }>(
  `/api/v1/databases/${encodeURIComponent(id)}/check`, { method: 'POST' },
)
export const deleteDatabase = (id: string) => request<void>(`/api/v1/databases/${encodeURIComponent(id)}`, { method: 'DELETE' })
export const getBatches = (id: string, signal?: AbortSignal) => request<BatchList>(`/api/v1/databases/${encodeURIComponent(id)}/acbs/batches`, { signal })
export const getRunDates = (id: string, batch: string, signal?: AbortSignal) => request<RunDateList>(
  `/api/v1/databases/${encodeURIComponent(id)}/acbs/run-dates?batch=${encodeURIComponent(batch)}`, { signal },
)
export const getEodRunHistory = (id: string, batch: string, runDate: string, signal?: AbortSignal) => request<EodRunHistory>(
  `/api/v1/databases/${encodeURIComponent(id)}/acbs/eod-run-history?batch=${encodeURIComponent(batch)}&run_date=${encodeURIComponent(runDate)}`, { signal },
)

export type DownloadFormat = 'csv' | 'xlsx' | 'pdf'

/** The address of a download of the whole EOD run grid, in the order the page shows. */
export function eodRunDownloadUrl(id: string, batch: string, runDate: string, format: DownloadFormat, sort: string, direction: string): string {
  const query = new URLSearchParams({ batch, run_date: runDate, format, sort, direction })
  return `/api/v1/databases/${encodeURIComponent(id)}/acbs/eod-run-history/export?${query.toString()}`
}
export const getCurrentEod = (id: string, batch: string, signal?: AbortSignal) => request<CurrentEod>(
  `/api/v1/databases/${encodeURIComponent(id)}/acbs/current-eod?batch=${encodeURIComponent(batch)}`, { signal },
)
export const setErrorLogPath = (id: string, path: string) => request<RegisteredDatabase>(
  `/api/v1/databases/${encodeURIComponent(id)}/error-log`, { method: 'PUT', body: JSON.stringify({ path }) },
)
export const testErrorLog = (id: string) => request<ErrorLogTest>(`/api/v1/databases/${encodeURIComponent(id)}/error-log/test`, { method: 'POST' })
export function getStepErrorLog(
  id: string, batch: string, runDate: string, seq: string, step: string, margin: number, scope: 'step' | 'day', signal?: AbortSignal,
) {
  const query = new URLSearchParams({ batch, run_date: runDate, seq, step, margin: String(margin), scope })
  return request<StepErrorLog>(`/api/v1/databases/${encodeURIComponent(id)}/acbs/step-error-log?${query.toString()}`, { signal })
}

export const getLicense = (signal?: AbortSignal) => request<LicenseInfo>('/api/v1/license', { signal })
export const installLicense = (key: string) => request<LicenseInfo>('/api/v1/license', { method: 'PUT', body: JSON.stringify({ key }) })

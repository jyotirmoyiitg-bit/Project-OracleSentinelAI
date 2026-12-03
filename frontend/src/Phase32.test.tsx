import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { DatabaseView } from './components/DatabaseView'
import { FRESH_MS, MAX_ENTRIES, forgetReadings, isFresh, keepReading, keptCount, keptReading } from './readingCache'

const noop = () => {}

function database(id: string, name: string) {
  return {
    id, display_name: name, tns_alias: name.toLowerCase(), enabled: true, environment: 'production', engine: 'Oracle 19c',
    owner: 'DBA team', poll_profile: {}, capability_snapshot: {}, last_connection_at: null,
    last_health_status: 'healthy', created_at: '2026-11-13T00:00:00Z', updated_at: '2026-11-13T00:00:00Z',
    last_seen: null, monitoring_status: 'healthy', critical_incident_count: 0, trend_snapshots: [],
  }
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function installFetch() {
  const calls: string[] = []
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
    const url = String(input)
    calls.push(url)
    if (url.includes('/api/v1/auth/session')) return Promise.resolve(json({ required: true, authenticated: true, principal: 'sentinel', role: 'admin', method: 'local' }))
    if (url.includes('/api/v1/auth/logout')) return Promise.resolve(json({ authenticated: false }))
    if (url.includes('/portal-notifications')) return Promise.resolve(json({ items: [], total: 0, unread_count: 0, page: 1, page_size: 10 }))
    if (url.includes('/api/v1/databases?')) return Promise.resolve(json({ items: [database('target-1', 'FINANCE-PRD')], total: 1, page: 1, page_size: 100, environments: ['production'] }))
    if (/\/api\/v1\/databases\/target-1$/.test(url)) return Promise.resolve(json(database('target-1', 'FINANCE-PRD')))
    return Promise.resolve(json({ detail: 'Not found' }, 404))
  }))
  return calls
}

type Picture = { collected_at: string; value: string }

function view(load: (id: string, signal: AbortSignal) => Promise<Picture>, onRefreshStatus: (refreshing: boolean, callback: () => void) => void = noop) {
  return (
    <DatabaseView
      databaseId="target-1" eyebrow="TestDB" lead="A test section." load={load}
      onAskCopilot={noop} onOpenDatabase={noop} onRefreshStatus={onRefreshStatus}
    >
      {(picture) => <p>Reading {picture.value}</p>}
    </DatabaseView>
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

describe('Phase 32 kept readings', () => {
  it('opening a tab again within 30 s shows the kept reading and does not read Oracle', async () => {
    installFetch()
    let count = 0
    const load = vi.fn(async () => ({ collected_at: '2026-11-26T10:00:00Z', value: String(++count) }))
    render(view(load))
    expect(await screen.findByText('Reading 1')).toBeInTheDocument()
    cleanup()

    render(view(load))
    expect(screen.getByText('Reading 1')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('a kept reading older than 30 s is shown at once and read again in the background', async () => {
    installFetch()
    let count = 0
    const load = vi.fn(async () => ({ collected_at: '2026-11-26T10:00:00Z', value: String(++count) }))
    render(view(load))
    expect(await screen.findByText('Reading 1')).toBeInTheDocument()
    cleanup()

    const later = Date.now() + FRESH_MS + 1000
    vi.spyOn(Date, 'now').mockReturnValue(later)
    render(view(load))
    expect(screen.getByText('Reading 1')).toBeInTheDocument()
    expect(await screen.findByText('Reading 2')).toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('a refresh always reads Oracle, even when the kept reading is fresh', async () => {
    installFetch()
    let count = 0
    let refresh: () => void = noop
    const load = vi.fn(async () => ({ collected_at: '2026-11-26T10:00:00Z', value: String(++count) }))
    render(view(load, (_refreshing, callback) => { refresh = callback }))
    expect(await screen.findByText('Reading 1')).toBeInTheDocument()
    act(() => refresh())
    expect(await screen.findByText('Reading 2')).toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('a refused background reading replaces the kept picture with the refusal', async () => {
    installFetch()
    const { ApiError } = await import('./api')
    keepReading('TestDB:target-1', { collected_at: '2026-11-26T10:00:00Z', value: 'old' }, Date.now() - FRESH_MS - 1)
    keepReading('target:target-1', database('target-1', 'FINANCE-PRD'))
    const load = vi.fn(async () => { throw new ApiError('Forbidden', 403) })
    render(view(load))
    expect(screen.getByText('Reading old')).toBeInTheDocument()
    expect(await screen.findByText('TestDB is not available')).toBeInTheDocument()
    expect(keptReading('TestDB:target-1')).toBeNull()
  })

  it('keeps at most 40 readings and forgets the least recently used first', () => {
    for (let index = 0; index < MAX_ENTRIES; index += 1) keepReading(`TestDB:db-${index}`, index)
    keptReading('TestDB:db-0')
    keepReading('TestDB:db-new', 'new')
    expect(keptCount()).toBe(MAX_ENTRIES)
    expect(keptReading('TestDB:db-0')).not.toBeNull()
    expect(keptReading('TestDB:db-1')).toBeNull()
  })

  it('forgets one database, or everything', () => {
    keepReading('graph:a', 1)
    keepReading('acbs-eod-run:a:ACBSSTDEOD:20261124', 2)
    keepReading('graph:b', 3)
    forgetReadings('a')
    expect(keptReading('graph:a')).toBeNull()
    expect(keptReading('acbs-eod-run:a:ACBSSTDEOD:20261124')).toBeNull()
    expect(keptReading('graph:b')).not.toBeNull()
    expect(isFresh(keptReading('graph:b'))).toBe(true)
    forgetReadings()
    expect(keptCount()).toBe(0)
  })

  it('signing out forgets every kept reading', async () => {
    installFetch()
    keepReading('graph:target-1', { secret: 'kept' })
    window.location.hash = '#/'
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(keptCount()).toBe(0))
  })
})

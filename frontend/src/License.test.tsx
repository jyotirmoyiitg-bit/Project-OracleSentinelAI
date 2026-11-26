import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { getLicense } from './api'
import { testLicense } from './testLicense'

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const admin = { required: true, authenticated: true, principal: 'sentinel', role: 'admin', method: 'local' }
let calls: { url: string; init?: RequestInit }[] = []

beforeEach(() => {
  window.location.hash = ''
  window.localStorage.clear()
  calls = []
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    calls.push({ url, init })
    if (url.includes('/api/v1/auth/session')) return Promise.resolve(json(admin))
    if (url.endsWith('/api/v1/license') && init?.method === 'PUT') {
      const key = (JSON.parse(String(init.body)) as { key: string }).key
      return Promise.resolve(key.startsWith('OSK1.') ? json(testLicense()) : json({ detail: 'This is not an Oracle Sentinel license key.' }, 422))
    }
    if (url.includes('/portal-notifications')) return Promise.resolve(json({ items: [], total: 0, unread_count: 0, page: 1, page_size: 10 }))
    if (url.endsWith('/databases/summary')) return Promise.resolve(json({ total: 0, healthy: 0, warning: 0, critical: 0, offline: 0, unknown: 0, disabled: 0, scheduler_enabled: true }))
    if (url.includes('/databases?')) return Promise.resolve(json({ items: [], total: 0, page: 1, page_size: 25, environments: [] }))
    return Promise.resolve(json({ detail: 'Not found' }, 404))
  }))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.mocked(getLicense).mockReset()
  vi.mocked(getLicense).mockImplementation(() => Promise.resolve(testLicense()))
})

describe('license', () => {
  it('shows only the License page when the key leaves Oracle Sentinel out, and an installed key opens the fleet', async () => {
    vi.mocked(getLicense).mockResolvedValue(testLicense(null, undefined, { message: 'Licensed for ACBS Sentinel until 2027-11-24.' }))
    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Oracle Sentinel is not licensed' })).toBeInTheDocument()
    expect(screen.getByText('The license key does not include Oracle Sentinel.')).toBeInTheDocument()
    expect(calls.some((call) => call.url.includes('/databases'))).toBe(false)
    expect(screen.queryByRole('navigation', { name: 'Sections' })).toBeNull()
    await user.type(screen.getByRole('textbox', { name: 'License key' }), 'OSK1.k1.payload.signature')
    await user.click(screen.getByRole('button', { name: /Install key/ }))
    expect(await screen.findByRole('heading', { name: 'Database fleet' })).toBeInTheDocument()
  })

  it('says why an expired trial is locked', async () => {
    vi.mocked(getLicense).mockResolvedValue(testLicense(null, null, { status: 'expired', valid: false, trial: true, message: 'The trial ended on 2026-11-20.' }))
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Oracle Sentinel is not licensed' })).toBeInTheDocument()
    expect(within(screen.getByRole('alert')).getByText('The trial ended on 2026-11-20.')).toBeInTheDocument()
  })

  it('hides sections the key leaves out, and refuses their pages by address', async () => {
    vi.mocked(getLicense).mockResolvedValue(testLicense(['graphdb'], null, { trial: true, days_left: 12, expires: '2026-12-06' }))
    render(<App />)
    const nav = await screen.findByRole('navigation', { name: 'Sections' })
    expect(await within(nav).findByRole('button', { name: 'License' })).toBeInTheDocument()
    for (const name of ['Incidents', 'Copilot', 'Knowledge', 'Agents', 'Proposals']) {
      expect(within(nav).queryByRole('button', { name })).toBeNull()
    }
    expect(within(nav).getByRole('button', { name: 'Audit' })).toBeInTheDocument()
    expect(screen.getByText('12 days left')).toBeInTheDocument()
    cleanup()
    window.location.hash = '#/copilot'
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Not in the license' })).toBeInTheDocument()
    expect(screen.getByText('The license key does not include Copilot chat (fleet, database and incident).')).toBeInTheDocument()
  })

  it('lists both products on the License page and installs a key there', async () => {
    window.location.hash = '#/license'
    const user = userEvent.setup()
    render(<App />)
    const oracle = await screen.findByRole('region', { name: 'Oracle Sentinel license' })
    expect(within(oracle).getByText('All features')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'ACBS Sentinel license' })).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'License key' }), 'garbage-key-text')
    await user.click(screen.getByRole('button', { name: /Install key/ }))
    expect(await screen.findByText('This is not an Oracle Sentinel license key.')).toBeInTheDocument()
  })
})

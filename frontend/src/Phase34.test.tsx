import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AppDatabasePanel } from './AdminAppDatabase'

const SUMMARY = {
  ok: true, message: 'Connected.', server_version: '16.4', pgvector: 'not_available', search_mode: 'keywords',
  schema_version: '0013', schema_head: '0013', tables: 41, location: 'local', source: 'APP_DB_* settings',
  backend: 'postgresql', host: 'localhost', port: 5432, database: 'sentinel', user: 'sentinel_app',
  password_set: true, vectors_setting: 'auto', env_file: '.env', restart_needed: false,
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function installFetch() {
  const sent: { method: string; body: Record<string, unknown> }[] = []
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : {}
    if (url.endsWith('/api/v1/admin/app-database/test')) {
      sent.push({ method: 'TEST', body })
      return Promise.resolve(json({ ...SUMMARY, ok: false, message: 'Connection failed: password authentication failed' }))
    }
    if (url.endsWith('/api/v1/admin/app-database') && init?.method === 'PUT') {
      sent.push({ method: 'PUT', body })
      return Promise.resolve(json({ saved: true, tested: false, message: 'Saved to .env. Restart the API to use the new database settings.', backup: '.env.bak-20261203-101500', facts: SUMMARY }))
    }
    if (url.endsWith('/api/v1/admin/app-database')) return Promise.resolve(json(SUMMARY))
    return Promise.resolve(json({ detail: 'Not found' }, 404))
  }))
  return sent
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Phase 34 application database panel', () => {
  it('shows where the database runs and that search is keyword-only, never a password', async () => {
    installFetch()
    render(<AppDatabasePanel />)
    expect(await screen.findByText('Local PostgreSQL')).toBeInTheDocument()
    expect(screen.getByText('Keywords only (pgvector not in use)')).toBeInTheDocument()
    expect(screen.getByText('Not available on this server')).toBeInTheDocument()
    expect(screen.getByText('sentinel_app (password set)')).toBeInTheDocument()
  })

  it('tests the entered values, then saves anyway with a restart notice', async () => {
    const sent = installFetch()
    const user = userEvent.setup()
    render(<AppDatabasePanel />)
    await user.click(await screen.findByRole('button', { name: 'Change credentials' }))
    await user.type(screen.getByLabelText('Password'), 'Secret#1')
    await user.click(screen.getByRole('button', { name: 'Test connection' }))
    expect(await screen.findByText(/password authentication failed/)).toBeInTheDocument()
    await user.click(screen.getByLabelText(/Save anyway/))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText(/Restart the API to use the new database settings\. The previous file was kept as \.env\.bak-/)).toBeInTheDocument()
    await waitFor(() => expect(sent.map((item) => item.method)).toEqual(['TEST', 'PUT']))
    expect(sent[1].body).toMatchObject({ host: 'localhost', user: 'sentinel_app', password: 'Secret#1', force: true, location: 'local' })
    expect(screen.getByText(/Restart the API to use them/)).toBeInTheDocument()
  })
})

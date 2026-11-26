import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { getAcbsStatus, getLicense } from './api'
import { AcbsPage } from './acbs/AcbsPage'
import type { AcbsStatus, EodRunHistory } from './acbs/types'
import { forgetAcbsStatus } from './acbs/useAcbsTab'
import { LicenseProvider } from './license'
import { testLicense } from './testLicense'

const noop = () => {}

function database(id: string, name: string) {
  return {
    id, display_name: name, tns_alias: name.toLowerCase(), enabled: true, environment: 'dev', engine: 'Oracle 19c',
    owner: '', poll_profile: {}, capability_snapshot: {}, last_connection_at: null, last_health_status: 'healthy',
    created_at: '2026-11-20T00:00:00Z', updated_at: '2026-11-20T00:00:00Z', last_seen: null, monitoring_status: 'healthy',
    critical_incident_count: 0, trend_snapshots: [],
  }
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function acbsStatus(overrides: Partial<AcbsStatus> = {}): AcbsStatus {
  return {
    database_id: 'target-1', status: 'acbs', hosts_acbs: true, show_tab: true, message: 'ACBS V8.00.00.', version: 'V8.00.00',
    major_version: 'V8', minor_version: '00', service_pack: '00', build_number: '',
    readable_tables: ['J_CTDE', 'J_SYRB', 'J_SYRL', 'J_SYRS', 'J_SYSPF'], missing_tables: [],
    checked_at: '2026-11-26T08:00:00', check_error: null,
    error_log: { configured: false, path: '', roots: [String.raw`\\gryffindor\ACBSFILES\Temp`], can_set: true, changed_by: null },
    detail: true, ...overrides,
  }
}

const NO_GRANT = acbsStatus({
  status: 'no_access', hosts_acbs: false, show_tab: true, version: '', major_version: '', minor_version: '', service_pack: '',
  readable_tables: [], missing_tables: ['J_SYSPF', 'J_SYRB', 'J_SYRL', 'J_SYRS', 'J_CTDE'],
  message: 'The BSDTADLS schema is here, but GSYSTEM cannot read BSDTADLS.J_SYSPF. Run scripts/oracle/05_grant_acbs_gsystem.sql as SYSDBA in this PDB, then choose Check again.',
})

function run(): EodRunHistory {
  const step = (seq: string, name: string, status: string, ended: string | null, duration: string | null) => ({
    seq, step: `0000000${seq}0`.slice(-9), sequence_number: 4000 + Number(seq), stepname: name, runprocess: 'ACBSPDU', runfunction: 'PASTDUE',
    runstat: status, started: `2026-11-25 19:${seq}:00`, ended, duration, elapsed: duration,
  })
  return {
    database_id: 'target-1', batch: 'ACBSSTDEOD', run_date: '20261125', read_at: '2026-11-26T08:01:00', total: 2, capped: false,
    steps: [step('01', 'PRE-EOD CHECKS', 'Completed', '2026-11-25 19:03:00', '00:03:00'), step('02', 'PAST DUE PROCESSING', 'ABNORMAL COMPLETION', null, null)],
    statuses: { Completed: 1, 'ABNORMAL COMPLETION': 1 }, first_started: '2026-11-25 19:01:00', last_ended: '2026-11-25 19:03:00',
    span: '0:02:00', elapsed: '00:03:00', running: 1,
  }
}

function installFetch() {
  const calls: string[] = []
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
    const url = String(input)
    calls.push(url)
    if (url.includes('/api/v1/auth/session')) return Promise.resolve(json({ required: true, authenticated: true, principal: 'sentinel', role: 'admin', method: 'local' }))
    if (url.includes('/portal-notifications')) return Promise.resolve(json({ items: [], total: 0, unread_count: 0, page: 1, page_size: 10 }))
    if (url.includes('/acbs/batches')) return Promise.resolve(json({ database_id: 'target-1', batches: ['ACBSSTDBOD', 'ACBSSTDEOD', 'LXGLPOST'], total: 3, capped: false, read_at: '2026-11-26T08:01:00' }))
    if (url.includes('/acbs/run-dates')) {
      return Promise.resolve(json({
        database_id: 'target-1', batch: 'ACBSSTDEOD', pattern: 'ACBSSTDEOD%', total: 2, capped: false, latest: '20261125', earliest: '20261124',
        dates: [{ value: '20261125', date: '2026-11-25' }, { value: '20261124', date: '2026-11-24' }], read_at: '2026-11-26T08:01:00',
      }))
    }
    if (url.includes('/acbs/eod-run-history')) return Promise.resolve(json(run()))
    if (url.includes('/sessions')) {
      return Promise.resolve(json({
        groups: [], total: 0, active: 0, inactive: 0, programs: 0, capped: false, collected_at: '2026-11-26T08:00:00',
        limitation: null, detail: true, detail_note: null, caption: 'User sessions grouped by program.',
      }))
    }
    if (url.includes('/api/v1/databases?')) return Promise.resolve(json({ items: [database('target-1', 'ACBSPDB')], total: 1, page: 1, page_size: 100, environments: ['dev'] }))
    if (/\/api\/v1\/databases\/target-1$/.test(url)) return Promise.resolve(json(database('target-1', 'ACBSPDB')))
    return Promise.resolve(json({ detail: 'Not found' }, 404))
  }))
  return calls
}

const props = { databaseId: 'target-1', onAskCopilot: noop, onOpenDatabase: noop, onRefreshStatus: noop, onOpenLicense: noop }

beforeEach(() => {
  forgetAcbsStatus()
  vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus({ status: 'not_acbs', hosts_acbs: false, show_tab: false, message: 'No BSDTADLS schema.' }))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.mocked(getLicense).mockImplementation(() => Promise.resolve(testLicense()))
  vi.mocked(getAcbsStatus).mockReset()
  window.location.hash = ''
})

describe('Phase 31 ACBS EOD tab', () => {
  it('shows ACBS EOD after SessionDB on a database that hosts ACBS', async () => {
    installFetch()
    vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus())
    window.location.hash = '#/sessions/databases/target-1'
    render(<App />)
    const tabs = await screen.findByRole('tablist', { name: 'Database views' })
    const tab = await within(tabs).findByRole('tab', { name: 'ACBS EOD' })
    const names = within(tabs).getAllByRole('tab').map((item) => item.textContent)
    expect(names.indexOf('ACBS EOD')).toBe(names.indexOf('SessionDB') + 1)
    await userEvent.setup().click(tab)
    expect(window.location.hash).toBe('#/acbs/databases/target-1')
    expect(await screen.findByText('V8.00.00', { selector: 'dd' })).toBeInTheDocument()
  })

  it('has no ACBS EOD tab on a database without ACBS', async () => {
    installFetch()
    window.location.hash = '#/sessions/databases/target-1'
    render(<App />)
    const tabs = await screen.findByRole('tablist', { name: 'Database views' })
    await within(tabs).findByRole('tab', { name: 'SessionDB' })
    await vi.waitFor(() => expect(getAcbsStatus).toHaveBeenCalled())
    expect(within(tabs).queryByRole('tab', { name: 'ACBS EOD' })).not.toBeInTheDocument()
  })

  it('keeps the tab off with an Oracle-only key, even on an ACBS database', async () => {
    installFetch()
    vi.mocked(getLicense).mockResolvedValue(testLicense(undefined, null))
    vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus())
    window.location.hash = '#/sessions/databases/target-1'
    render(<App />)
    const tabs = await screen.findByRole('tablist', { name: 'Database views' })
    await within(tabs).findByRole('tab', { name: 'SessionDB' })
    expect(within(tabs).queryByRole('tab', { name: 'ACBS EOD' })).not.toBeInTheDocument()
    expect(getAcbsStatus).not.toHaveBeenCalled()
    window.location.hash = '#/acbs/databases/target-1'
    expect(await screen.findByText('The license key does not include ACBS Sentinel, so the ACBS EOD tab is off.')).toBeInTheDocument()
  })

  it('goes from the batch list to its run dates and to the steps of one run', async () => {
    const calls = installFetch()
    vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus())
    const user = userEvent.setup()
    render(<AcbsPage {...props} />)
    const views = await screen.findByRole('tablist', { name: 'ACBS EOD views' })
    expect(within(views).getAllByRole('tab').map((item) => item.textContent)).toEqual([
      'Overview', '1. Batch Job History', '2. Run Date History', '3. EOD Run History', '4. Current EOD',
    ])
    expect(screen.getByRole('list', { name: 'ACBS table access' }).querySelectorAll('[aria-label="Readable"]')).toHaveLength(5)

    await user.click(within(views).getByRole('tab', { name: '1. Batch Job History' }))
    await user.click(await screen.findByRole('button', { name: 'Run dates for ACBSSTDEOD' }))
    expect(await screen.findByRole('heading', { name: /2. List Run Date History: ACBSSTDEOD/ })).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'EOD run history for ACBSSTDEOD on 20261125' }))
    expect(await screen.findByRole('heading', { name: /3. List EOD Run History: ACBSSTDEOD on 20261125/ })).toBeInTheDocument()
    const failed = await screen.findByRole('row', { name: /PAST DUE PROCESSING/ })
    expect(failed).toHaveClass('acbs-row-bad')
    expect(within(failed).getByRole('button', { name: 'Error log for step 02' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /CSV/ })).toHaveAttribute('href', expect.stringContaining('/acbs/eod-run-history/export?batch=ACBSSTDEOD&run_date=20261125&format=csv'))
    expect(calls.some((url) => url.includes('/acbs/eod-run-history?batch=ACBSSTDEOD&run_date=20261125'))).toBe(true)

    await user.click(within(failed).getByRole('button', { name: 'Error log for step 02' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(/No error log is set for this database/)).toBeInTheDocument()
  })

  it('shows only the overview and the grant to run when GSYSTEM cannot read BSDTADLS', async () => {
    installFetch()
    vi.mocked(getAcbsStatus).mockResolvedValue(NO_GRANT)
    render(<AcbsPage {...props} />)
    const views = await screen.findByRole('tablist', { name: 'ACBS EOD views' })
    expect(within(views).getAllByRole('tab').map((item) => item.textContent)).toEqual(['Overview'])
    expect(screen.getByText(/05_grant_acbs_gsystem.sql as SYSDBA/)).toBeInTheDocument()
    expect(screen.getByText('Grant needed')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'ACBS table access' }).querySelectorAll('[aria-label="Not readable"]')).toHaveLength(5)
    expect(screen.queryByRole('region', { name: 'LANSA error log' })).not.toBeInTheDocument()
  })

  it('follows the ACBS features of the key: no downloads without exports', async () => {
    installFetch()
    vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus())
    const user = userEvent.setup()
    render(
      <LicenseProvider license={testLicense(undefined, ['eod_batches'])}>
        <AcbsPage {...props} />
      </LicenseProvider>,
    )
    expect(await screen.findByText('The LANSA error log is not in the license.')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: '3. EOD Run History' }))
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Batch name' }), 'ACBSSTDEOD')
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Run date' }), '20261125')
    expect(await screen.findByText('Downloads are not in the license')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Error log for step 02' })).not.toBeInTheDocument()
  })

  it('lets a non-administrator see that an error log is set, without its path', async () => {
    installFetch()
    vi.mocked(getAcbsStatus).mockResolvedValue(acbsStatus({
      detail: false, error_log: { configured: true, path: null, roots: null, can_set: false, changed_by: null },
    }))
    render(<AcbsPage {...props} />)
    const panel = await screen.findByRole('region', { name: 'LANSA error log' })
    expect(within(panel).getByText(/An error log is set for this database/)).toBeInTheDocument()
    expect(within(panel).getByText(/The path is shown to an administrator/)).toBeInTheDocument()
    expect(within(panel).queryByRole('textbox', { name: 'Error log path' })).not.toBeInTheDocument()
  })
})

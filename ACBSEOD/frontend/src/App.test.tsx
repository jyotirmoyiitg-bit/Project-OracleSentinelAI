import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App, { parseRoute, routeHash } from './App'
import { daysSincePrevious } from './pages/RunDatePage'
import { RUN_ORDER, durationSeconds, durationTone, nextSort, sortSteps } from './components/EodRunGrid'
import type { RegisteredDatabase } from './types'
import type { LicenseInfo } from './license'

const database: RegisteredDatabase = {
  id: 'db-1', display_name: 'ACBS test', tns_alias: 'ACBSDEMO', environment: 'dev', owner: '',
  created_at: '2026-11-24T09:00:00', checked_at: '2026-11-24T09:00:00',
  monitor_status: 'connected', monitor_message: 'Connected to ACBSPDB, Oracle 19.0.0.0.0',
  acbs_status: 'connected', acbs_message: 'BSDTADLS.J_SYRB readable',
  db_name: 'ACBSDEMO', container: 'ACBSPDB', instance_name: 'acbsdemo1', version: '19.0.0.0.0', open_mode: 'READ WRITE',
  error_log_path: String.raw`\\APPSRV01\ACBSFILES\Temp\X_ERR.LOG`,
}

const batches = { database_id: 'db-1', batches: ['ACBSSTDBOD', 'ACBSSTDEOD', 'LX_FEED_OUT'], total: 3, capped: false, statement: '-- Query01 LIST ACBS BATCH JOBS\nSELECT DISTINCT J_RRGI FROM bsdtadls.J_SYRB', read_at: '2026-11-24T09:01:00' }
const runDates = {
  database_id: 'db-1', batch: 'ACBSSTDEOD', pattern: 'ACBSSTDEOD%', total: 3, capped: false, latest: '20261123', earliest: '20261119',
  dates: [{ value: '20261123', date: '2026-11-23' }, { value: '20261120', date: '2026-11-20' }, { value: '20261119', date: '2026-11-19' }],
  statement: '-- Query02', read_at: '2026-11-24T09:02:00',
}

const step = (seq: string, name: string, runstat: string, ended: string | null, duration = '00:02:00') => ({
  seq, step: `0000000${seq}0`, sequence_number: 4000 + Number(seq), stepname: name, runprocess: 'ACBSINT', runfunction: 'ACCRUAL',
  runstat, started: '2026-11-23 19:00:00', ended, duration: ended ? duration : null, elapsed: '00:02:00',
})
const eodRun = {
  database_id: 'db-1', batch: 'ACBSSTDEOD', run_date: '20261123', total: 2, capped: false,
  steps: [step('01', 'ACCRUE INTEREST', 'COMPLETED NORMALLY', '2026-11-23 19:02:00', '00:00:12'), step('02', 'GL POSTING', 'COMPLETED ABNORMALLY', '2026-11-23 19:04:00', '00:02:00')],
  statuses: { 'COMPLETED NORMALLY': 1, 'COMPLETED ABNORMALLY': 1 }, first_started: '2026-11-23 19:00:00', last_ended: '2026-11-23 19:04:00',
  span: '0:04:00', elapsed: '00:04:00', running: 0, statement: '-- Query03', read_at: '2026-11-24T09:03:00',
}

const stepLog = {
  batch: 'ACBSSTDEOD', run_date: '20261123', step: eodRun.steps[1],
  log: { path: database.error_log_path, size: 4625, modified: '2026-11-23 19:05:00', whole_file: true, bytes_read: 4625, encoding: 'utf-8' },
  recognised: true, date_order: 'ymd',
  window: { from: '2026-11-23 18:55:00', to: '2026-11-23 19:09:00', margin_minutes: 5, whole_day: false, step_ended: true, ends_at: 'step end' },
  terms: ['ACBSINT', 'ACCRUAL', 'GL POSTING'], total: 2, capped: false, matching: 1, entries_read: 3, lines_read: 60,
  first_entry_at: '2026-11-19 23:54:18', last_entry_at: '2026-11-23 19:03:10', window_before_part_read: false, tail_lines: [],
  read_at: '2026-11-24 09:04:00',
  entries: [
    { at: '2026-11-23 19:03:10', line: 46, cut: false, matches: ['ACBSINT'],
      text: 'Mon Nov 23 19:03:10 2026\nProcess : ACBSINT\nMessage : (0042) - Unable to load/locate OBJECT ACCESS MODULE (OAM) FNPJCF.',
      fields: [{ label: 'Process', value: 'ACBSINT', note: 'Interest accrual' }, { label: 'Message', value: '(0042) - Unable to load/locate OBJECT ACCESS MODULE (OAM) FNPJCF.', note: '' }] },
    { at: '2026-11-23 19:08:00', line: 70, cut: false, matches: [], text: 'Mon Nov 23 19:08:00 2026\nMessage : ORA-12514', fields: [{ label: 'Message', value: 'ORA-12514', note: '' }] },
  ],
}

const ACBS_FEATURES = { eod_batches: 'EOD Batches', exports: 'Downloads', error_log: 'LANSA error log' }
const ORACLE_FEATURES = { graphdb: 'GraphDB', copilot: 'Copilot' }

function licenseFor(acbs: string[] | null, extra: Partial<LicenseInfo> = {}): LicenseInfo {
  const product = (name: string, labels: Record<string, string>, granted: string[] | null) => ({
    name, licensed: granted !== null, all_features: granted !== null && granted.length === Object.keys(labels).length,
    features: Object.fromEntries(Object.keys(labels).map((key) => [key, granted?.includes(key) ?? false])), feature_labels: labels,
  })
  return {
    status: 'valid', valid: true, message: 'Licensed for ACBS Sentinel until 2027-11-24.', license_id: 'L-1', customer: 'Bank',
    edition: 'Test', trial: false, issued: '2026-11-25', starts: '2026-11-25', expires: '2027-11-24', days_left: 365,
    source: 'D:\\sentinel.license', product: 'acbs_sentinel', can_install: true, set_in_env: false,
    products: { oracle_sentinel: product('Oracle Sentinel', ORACLE_FEATURES, null), acbs_sentinel: product('ACBS Sentinel', ACBS_FEATURES, acbs) },
    ...extra,
  }
}

let license: LicenseInfo = licenseFor(Object.keys(ACBS_FEATURES))

function reply(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

let calls: string[] = []
let currentReads = 0

beforeEach(() => {
  calls = []
  currentReads = 0
  license = licenseFor(Object.keys(ACBS_FEATURES))
  window.location.hash = ''
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    calls.push(url)
    if (url === '/api/v1/license' && init?.method === 'PUT') {
      const key = (JSON.parse(String(init.body)) as { key: string }).key
      if (!key.startsWith('OSK1.')) return reply({ detail: 'This is not an Oracle Sentinel license key.' }, 422)
      license = licenseFor(Object.keys(ACBS_FEATURES))
      return reply(license)
    }
    if (url === '/api/v1/license') return reply(license)
    if (!license.products.acbs_sentinel.licensed && url.startsWith('/api/v1/databases')) return reply({ detail: 'Not licensed' }, 403)
    if (url === '/api/v1/databases/tns-aliases') return reply({ items: [{ name: 'ACBSDEMO', registered: false }] })
    if (url === '/api/v1/databases/test-connection') {
      const account = (name: string, kind: string) => ({ account: kind, username: name, status: 'connected', message: 'ok', details: {} })
      return reply({ tns_alias: 'ACBSDEMO', monitor: account('GSYSTEM', 'monitor'), acbs: account('ACBSUSER', 'acbs'), identity: {}, can_register: true })
    }
    if (url === '/api/v1/databases' && init?.method === 'POST') return reply(database, 201)
    if (url === '/api/v1/health') return reply({ accounts: { monitor: 'GSYSTEM', acbs: 'ACBSUSER' }, synthetic: false, error_log: { roots: [String.raw`\\APPSRV01\ACBSFILES\Temp`], read_mb: 10 } })
    if (url === '/api/v1/databases') return reply({ items: [database], total: 1 })
    if (url.endsWith('/acbs/batches')) return reply(batches)
    if (url.includes('/acbs/run-dates')) return reply(runDates)
    if (url.includes('/acbs/eod-run-history')) return reply(eodRun)
    if (url.includes('/acbs/step-error-log')) return reply(stepLog)
    if (url.endsWith('/error-log') && init?.method === 'PUT') {
      const path = (JSON.parse(String(init.body)) as { path: string }).path
      return /\.log$/i.test(path) ? reply({ ...database, error_log_path: path }) : reply({ detail: 'Only a .log file can be read' }, 422)
    }
    if (url.endsWith('/error-log/test')) {
      return reply({ path: database.error_log_path, size: 4625, modified: '2026-11-24 12:31:56', bytes_read: 4625, whole_file: true, encoding: 'utf-8',
        lines_read: 66, entries_read: 3, date_order: 'ymd', first_entry_at: '2026-11-19 23:54:18', last_entry_at: '2026-11-24 12:31:56',
        last_entry: { at: '2026-11-24 12:31:56', fields: [{ label: 'Message', value: '(0042) - Unable to load', note: '' }] }, read_at: '2026-11-24 12:40:00' })
    }
    if (url.includes('/acbs/current-eod')) {
      currentReads += 1
      return reply({ ...eodRun, run_date: '20261124', current: true, database_time: '2026-11-24 19:30:00', running: 1,
        steps: [eodRun.steps[0], step('02', 'GL POSTING', 'RUNNING', null)], statuses: { 'COMPLETED NORMALLY': 1, RUNNING: 1 } })
    }
    return reply({ detail: 'not found' }, 404)
  }))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('routes', () => {
  it('round-trips every view, with the batch in the address', () => {
    expect(parseRoute('#/')).toEqual({ page: 'home' })
    expect(parseRoute('#/register')).toEqual({ page: 'register' })
    expect(parseRoute('#/databases/db-1')).toEqual({ page: 'database', id: 'db-1', view: 'overview', batch: '', runDate: '' })
    const route = { page: 'database' as const, id: 'db-1', view: 'run-date-history' as const, batch: 'LX FEED/OUT', runDate: '' }
    const run = { page: 'database' as const, id: 'db-1', view: 'eod-history' as const, batch: "JILL'S EOD", runDate: '20210710' }
    expect(parseRoute(routeHash(run))).toEqual(run)
    expect(parseRoute('#/databases/db-1/batches')).toMatchObject({ view: 'batch-history' })
    expect(parseRoute(routeHash(route))).toEqual(route)
    expect(parseRoute('#/databases/db-1/unknown')).toEqual({ page: 'home' })
  })

  it('reads durations and grades them against the longest step', () => {
    expect(durationSeconds('01:02:03')).toBe(3723)
    expect(durationSeconds(null)).toBeNull()
    expect(durationSeconds('n/a')).toBeNull()
    expect(durationTone(60, 120)).toBe('long')
    expect(durationTone(30, 120)).toBe('medium')
    expect(durationTone(5, 120)).toBe('short')
    expect(durationTone(null, 120)).toBe('none')
  })

  it('sorts by Seq or Duration, and Seq resets a Duration sort', () => {
    const byDuration = nextSort(RUN_ORDER, 'duration')
    expect(byDuration).toEqual({ key: 'duration', direction: 'desc' })
    expect(nextSort(byDuration, 'duration')).toEqual({ key: 'duration', direction: 'asc' })
    expect(nextSort(byDuration, 'seq')).toEqual(RUN_ORDER)
    expect(nextSort(RUN_ORDER, 'seq')).toEqual({ key: 'seq', direction: 'desc' })
    const rows = [{ index: 0, seconds: 5 }, { index: 1, seconds: null }, { index: 2, seconds: 60 }, { index: 3, seconds: 5 }]
    expect(sortSteps(rows, byDuration).map((row) => row.index)).toEqual([2, 0, 3, 1])
    expect(sortSteps(rows, { key: 'duration', direction: 'asc' }).map((row) => row.index)).toEqual([0, 3, 2, 1])
    expect(sortSteps(rows, { key: 'seq', direction: 'desc' }).map((row) => row.index)).toEqual([3, 2, 1, 0])
  })

  it('counts the days back to the previous run', () => {
    expect(daysSincePrevious(runDates.dates, 0)).toBe(3)
    expect(daysSincePrevious(runDates.dates, 1)).toBe(1)
    expect(daysSincePrevious(runDates.dates, 2)).toBeNull()
  })
})

describe('ACBS Sentinel', () => {
  it('lists the registered databases on the home page', async () => {
    render(<App />)
    const table = await screen.findByRole('table')
    expect(within(table).getByText('ACBS test')).toBeInTheDocument()
    expect(within(table).getByText('ACBSPDB')).toBeInTheDocument()
  })

  it('shows the connected database, and EOD Batches opens its four options when clicked', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1'
    render(<App />)
    const sidebar = await screen.findByRole('complementary', { name: 'Registered databases' })
    const connected = await within(sidebar).findByRole('region', { name: 'Connected database' })
    expect(within(connected).getByText('ACBSPDB')).toBeInTheDocument()
    expect(within(connected).getByText('GSYSTEM')).toBeInTheDocument()
    expect(within(connected).getByText('ACBSUSER')).toBeInTheDocument()
    const toggle = within(sidebar).getByRole('button', { name: /EOD Batches/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(within(sidebar).queryByRole('list', { name: 'EOD batch options' })).not.toBeInTheDocument()
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const options = within(sidebar).getByRole('list', { name: 'EOD batch options' })
    const names = within(options).getAllByRole('button').map((button) => button.textContent)
    expect(names).toEqual([
      '1List Batch Job History', '2List Run Date History for Batches', '3List EOD Run History', '4Current EOD',
    ])
    await user.click(within(options).getByRole('button', { name: /List Batch Job History/ }))
    expect(window.location.hash).toBe('#/databases/db-1/batch-history')
    expect(await screen.findByRole('heading', { name: 'List Batch Job History' })).toBeInTheDocument()
  })

  it('lists batches and opens the run dates of one', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/batch-history'
    render(<App />)
    expect(await screen.findByText('ACBSSTDEOD')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run dates for ACBSSTDEOD' }))
    expect((await screen.findAllByText('20261123')).length).toBeGreaterThan(0)
    expect(window.location.hash).toBe('#/databases/db-1/run-date-history/ACBSSTDEOD')
    expect(calls).toContain('/api/v1/databases/db-1/acbs/run-dates?batch=ACBSSTDEOD')
    expect((screen.getByRole('combobox', { name: 'Batch name' }) as HTMLSelectElement).value).toBe('ACBSSTDEOD')
  })

  it('fills the run-date drop-down from List Batch and reads the chosen batch', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/run-date-history'
    render(<App />)
    const select = await screen.findByRole('combobox', { name: 'Batch name' })
    await waitFor(() => expect(within(select).getByRole('option', { name: 'LX_FEED_OUT' })).toBeInTheDocument())
    expect(screen.getByText('Select a batch to list its run dates.')).toBeInTheDocument()
    await user.selectOptions(select, 'LX_FEED_OUT')
    await waitFor(() => expect(calls).toContain('/api/v1/databases/db-1/acbs/run-dates?batch=LX_FEED_OUT'))
  })

  it('opens the EOD run of a date from List Run Date History, and lists its steps', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/run-date-history/ACBSSTDEOD'
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'EOD run history for ACBSSTDEOD on 20261123' }))
    expect(window.location.hash).toBe('#/databases/db-1/eod-history/ACBSSTDEOD/20261123')
    expect(await screen.findByText('GL POSTING')).toBeInTheDocument()
    expect(calls).toContain('/api/v1/databases/db-1/acbs/eod-run-history?batch=ACBSSTDEOD&run_date=20261123')
    const table = screen.getByRole('table')
    expect(within(table).getByText('COMPLETED ABNORMALLY')).toHaveClass('acbs-state-bad')
    expect(within(table).getByText('COMPLETED NORMALLY')).toHaveClass('acbs-state-good')
    expect(screen.getByRole('button', { name: /EOD Batches/ })).toHaveAttribute('aria-expanded', 'true')
    // The duration shows as text with a bar behind it, sized against the longest step.
    const [short, long] = [...table.querySelectorAll<HTMLElement>('.acbs-duration')]
    expect(short).toHaveTextContent('00:00:12')
    expect(long).toHaveTextContent('00:02:00')
    expect(long).toHaveClass('acbs-duration-long')
    expect(short).toHaveClass('acbs-duration-short')
    expect((long.querySelector('.acbs-duration-bar') as HTMLElement).style.width).toBe('100%')
    expect((short.querySelector('.acbs-duration-bar') as HTMLElement).style.width).toBe('10%')
    expect(screen.getByText('Longest step').parentElement).toHaveTextContent('00:02:00 · GL POSTING')
    const order = () => within(table).getAllByRole('row').slice(1).map((row) => row.querySelector('.acbs-step-name')?.textContent)
    const durationHeading = within(table).getByRole('columnheader', { name: /Duration/ })
    const seqHeading = within(table).getByRole('columnheader', { name: /Seq$/ })
    expect(seqHeading).toHaveAttribute('aria-sort', 'ascending')
    const downloads = screen.getByRole('group', { name: 'Download the whole grid' })
    const csv = within(downloads).getByRole('link', { name: /CSV/ })
    expect(csv).toHaveAttribute('href', '/api/v1/databases/db-1/acbs/eod-run-history/export?batch=ACBSSTDEOD&run_date=20261123&format=csv&sort=seq&direction=asc')
    expect(csv).toHaveAttribute('download')
    expect(within(downloads).getByRole('link', { name: /Excel/ }).getAttribute('href')).toContain('format=xlsx')
    expect(within(downloads).getByRole('link', { name: /PDF/ }).getAttribute('href')).toContain('format=pdf')
    await user.click(within(durationHeading).getByRole('button'))
    expect(order()).toEqual(['GL POSTING', 'ACCRUE INTEREST'])
    expect(within(downloads).getByRole('link', { name: /PDF/ }).getAttribute('href')).toContain('sort=duration&direction=desc')
    expect(durationHeading).toHaveAttribute('aria-sort', 'descending')
    expect(seqHeading).toHaveAttribute('aria-sort', 'none')
    await user.click(within(durationHeading).getByRole('button'))
    expect(order()).toEqual(['ACCRUE INTEREST', 'GL POSTING'])
    expect(durationHeading).toHaveAttribute('aria-sort', 'ascending')
    await user.click(within(durationHeading).getByRole('button'))
    await user.click(within(seqHeading).getByRole('button'))
    expect(order()).toEqual(['ACCRUE INTEREST', 'GL POSTING'])
    expect(seqHeading).toHaveAttribute('aria-sort', 'ascending')
    expect(durationHeading).toHaveAttribute('aria-sort', 'none')
    await user.click(within(seqHeading).getByRole('button'))
    expect(order()).toEqual(['GL POSTING', 'ACCRUE INTEREST'])
  })

  it('fills the run-date list for the chosen batch on List EOD Run History', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/eod-history'
    render(<App />)
    const batch = await screen.findByRole('combobox', { name: 'Batch name' })
    await waitFor(() => expect(within(batch).getByRole('option', { name: 'ACBSSTDEOD' })).toBeInTheDocument())
    expect(screen.getByRole('combobox', { name: 'Run date' })).toBeDisabled()
    await user.selectOptions(batch, 'ACBSSTDEOD')
    const day = screen.getByRole('combobox', { name: 'Run date' })
    await waitFor(() => expect(within(day).getByRole('option', { name: '2026-11-23 (Mon)' })).toBeInTheDocument())
    await user.selectOptions(day, '20261123')
    expect(await screen.findByText('ACCRUE INTEREST')).toBeInTheDocument()
    expect(window.location.hash).toBe('#/databases/db-1/eod-history/ACBSSTDEOD/20261123')
  })

  it('follows today\'s run of an EOD job on Current EOD, EOD jobs listed first, and reads again on a timer', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/current-eod'
    render(<App />)
    const job = await screen.findByRole('combobox', { name: 'EOD job' })
    await waitFor(() => expect(within(job).getByRole('option', { name: 'ACBSSTDEOD' })).toBeInTheDocument())
    const groups = within(job).getAllByRole('group')
    expect(groups.map((group) => group.getAttribute('label'))).toEqual(['EOD jobs (1)', 'Other batches (2)'])
    expect(within(groups[0]).getAllByRole('option').map((option) => option.textContent)).toEqual(['ACBSSTDEOD'])
    expect(within(groups[1]).getAllByRole('option').map((option) => option.textContent)).toEqual(['ACBSSTDBOD', 'LX_FEED_OUT'])
    await user.selectOptions(job, 'ACBSSTDEOD')
    expect(window.location.hash).toBe('#/databases/db-1/current-eod/ACBSSTDEOD')
    expect(await screen.findByText('In progress: 1 step without an end')).toBeInTheDocument()
    expect(screen.getByText(/Run date 2026-11-24 \(20261124\), the database date at 19:30:00/)).toBeInTheDocument()
    expect(calls).toContain('/api/v1/databases/db-1/acbs/current-eod?batch=ACBSSTDEOD')
    expect(screen.getByText('no end yet')).toBeInTheDocument()
    const pdf = within(screen.getByRole('group', { name: 'Download the whole grid' })).getByRole('link', { name: /PDF/ })
    expect(pdf.getAttribute('href')).toContain('run_date=20261124')
    expect((screen.getByRole('combobox', { name: 'Read again' }) as HTMLSelectElement).value).toBe('30')
  })

  it('reads Current EOD again on the chosen timer', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      window.location.hash = '#/databases/db-1/current-eod/ACBSSTDEOD'
      render(<App />)
      await screen.findByText('In progress: 1 step without an end')
      const before = currentReads
      await vi.advanceTimersByTimeAsync(30_000)
      await waitFor(() => expect(currentReads).toBeGreaterThan(before))
    } finally {
      vi.useRealTimers()
    }
  })

  it('opens the error log of a step that did not complete normally, with the entries of its time window', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1/eod-history/ACBSSTDEOD/20261123'
    render(<App />)
    await screen.findByText('GL POSTING')
    // Only the abnormal step has the button.
    expect(screen.queryByRole('button', { name: 'Error log for step 01' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Error log for step 02' }))
    const dialog = await screen.findByRole('dialog', { name: /Error log for step 02: GL POSTING/ })
    expect(await within(dialog).findByText('(0042) - Unable to load/locate OBJECT ACCESS MODULE (OAM) FNPJCF.')).toBeInTheDocument()
    expect(within(dialog).getByText('Interest accrual')).toBeInTheDocument()
    expect(within(dialog).getByText('names ACBSINT')).toBeInTheDocument()
    expect(calls.some((url) => url.includes('/acbs/step-error-log?batch=ACBSSTDEOD&run_date=20261123&seq=02&step=0000000020&margin=5&scope=step'))).toBe(true)
    expect(within(dialog).getByText('ORA-12514')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('checkbox'))
    expect(within(dialog).queryByText('ORA-12514')).toBeNull()
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Time window' }), '15')
    await waitFor(() => expect(calls.some((url) => url.includes('margin=15&scope=step'))).toBe(true))
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Time window' }), 'Whole day of the run')
    await waitFor(() => expect(calls.some((url) => url.includes('margin=0&scope=day'))).toBe(true))
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('saves the error log path on the Connection page and reads it once to test it', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/databases/db-1'
    render(<App />)
    const input = await screen.findByRole('textbox', { name: 'Error log path' })
    expect(await screen.findByText(String.raw`\\APPSRV01\ACBSFILES\Temp`)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Test read/ }))
    expect(await screen.findByText('(0042) - Unable to load')).toBeInTheDocument()
    expect(screen.getAllByText('2026-11-24 12:31:56', { selector: 'dd' })).toHaveLength(2)
    await user.clear(input)
    await user.type(input, String.raw`\\APPSRV01\ACBSFILES\Temp\x.txt`)
    await user.click(screen.getByRole('button', { name: /Save/ }))
    expect(await screen.findByText('Only a .log file can be read')).toBeInTheDocument()
  })

  it('registers a database and opens it, in React development mode too', async () => {
    const user = userEvent.setup()
    window.location.hash = '#/register'
    render(<StrictMode><App /></StrictMode>)
    const alias = await screen.findByRole('combobox', { name: 'TNS alias' })
    await waitFor(() => expect(within(alias).getByRole('option', { name: 'ACBSDEMO' })).toBeInTheDocument())
    await user.selectOptions(alias, 'ACBSDEMO')
    await user.click(screen.getByRole('button', { name: 'Test connection' }))
    expect(await screen.findByRole('list', { name: 'Connection test' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Register database/ }))
    await waitFor(() => expect(window.location.hash).toBe('#/databases/db-1'))
    expect(await screen.findByRole('heading', { name: 'Database connection' })).toBeInTheDocument()
  })
})

describe('license', () => {
  it('shows only the License page when the key does not include ACBS Sentinel, and installing a key unlocks it', async () => {
    const user = userEvent.setup()
    license = licenseFor(null, { message: 'Licensed for Oracle Sentinel until 2027-11-24.' })
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'ACBS Sentinel is not licensed' })).toBeInTheDocument()
    expect(screen.getByText('The license key does not include ACBS Sentinel.')).toBeInTheDocument()
    expect(calls).not.toContain('/api/v1/databases')
    await user.type(screen.getByRole('textbox', { name: 'License key' }), 'not-a-key-at-all')
    await user.click(screen.getByRole('button', { name: /Install key/ }))
    expect(await screen.findByText('This is not an Oracle Sentinel license key.')).toBeInTheDocument()
    await user.clear(screen.getByRole('textbox', { name: 'License key' }))
    await user.type(screen.getByRole('textbox', { name: 'License key' }), 'OSK1.k1.payload.signature')
    await user.click(screen.getByRole('button', { name: /Install key/ }))
    expect((await screen.findAllByText('ACBS test')).length).toBeGreaterThan(0)
    expect(calls).toContain('/api/v1/databases')
  })

  it('hides what the key leaves out, and warns while a trial runs', async () => {
    license = licenseFor(['eod_batches'], { trial: true, days_left: 5, expires: '2026-11-29' })
    window.location.hash = '#/databases/db-1/eod-history/ACBSSTDEOD/20261123'
    render(<App />)
    expect(await screen.findByText('GL POSTING')).toBeInTheDocument()
    expect(screen.getByText('5 days left')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Download the whole grid' })).toBeNull()
    expect(screen.getByText('Downloads are not in the license')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Error log for step/ })).toBeNull()
  })

  it('lists both products and their features on the License page', async () => {
    window.location.hash = '#/license'
    render(<App />)
    const acbs = await screen.findByRole('region', { name: 'ACBS Sentinel license' })
    expect(within(acbs).getByText('All features')).toBeInTheDocument()
    const oracle = screen.getByRole('region', { name: 'Oracle Sentinel license' })
    expect(within(oracle).getByText('Off')).toBeInTheDocument()
  })
})
import { useEffect, useState } from 'react'
import { CalendarDays, ChevronDown, History, ListChecks, MonitorCheck } from 'lucide-react'
import { getAcbsBatches, getAcbsCurrentEod, getAcbsEodRun, getAcbsRunDates } from '../api'
import { clockTime } from '../components/DatabaseView'
import { EodRunGrid } from './EodRunGrid'
import type { RunDate } from './types'
import { useReading } from './useReading'

const DAY = 86_400_000

function weekday(item: RunDate): string {
  if (!item.date) return ''
  return new Date(`${item.date}T00:00:00`).toLocaleDateString('en-US', { weekday: 'short' })
}

/** Days from this run back to the run before it (3 across a weekend for a daily batch). */
export function daysSincePrevious(dates: RunDate[], index: number): number | null {
  const current = dates[index]?.date
  const previous = dates[index + 1]?.date
  if (!current || !previous) return null
  return Math.round((Date.parse(`${current}T00:00:00Z`) - Date.parse(`${previous}T00:00:00Z`)) / DAY)
}

function dateLabel(item: RunDate): string {
  return item.date ? `${item.date} (${weekday(item)})` : item.value
}

/** EOD job names first: every batch whose name holds EOD. The other batches follow, as some sites name EOD jobs differently. */
export function groupBatches(names: string[]): { eod: string[]; other: string[] } {
  const eod = names.filter((name) => /EOD/i.test(name))
  return { eod, other: names.filter((name) => !/EOD/i.test(name)) }
}

/** YYYYMMDD as YYYY-MM-DD. */
function isoDay(value: string): string {
  return /^\d{8}$/.test(value) ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6)}` : value
}

function ReadAt({ at }: { at: string | undefined }) {
  return at ? <span className="section-collected">Read {clockTime(at)}</span> : null
}

/** 1. List Batch Job History: Query01, the distinct batch names in BSDTADLS.J_SYRB. */
export function BatchListPanel({ databaseId, reloadKey, onOpenRunDates }: {
  databaseId: string
  reloadKey: number
  onOpenRunDates: (batch: string) => void
}) {
  const [filter, setFilter] = useState('')
  const { data, error, loading } = useReading((signal) => getAcbsBatches(databaseId, signal), [databaseId, reloadKey], `acbs-batches:${databaseId}`)
  const wanted = filter.trim().toLowerCase()
  const shown = data?.batches.filter((name) => name.toLowerCase().includes(wanted)) ?? []

  return (
    <section className="panel acbs-tab-panel" aria-labelledby="acbs-batch-list">
      <div className="panel-heading section-heading-wrap">
        <div>
          <h2 id="acbs-batch-list"><ListChecks size={18} /> 1. List Batch Job History</h2>
          <p>Every batch name recorded in BSDTADLS.J_SYRB (J_RRGI), read as GSYSTEM. Choose a batch to list the dates it ran.</p>
        </div>
        <div className="section-controls">
          <ReadAt at={data?.read_at} />
          {data && <span className="section-figure"><small>Batches</small>{data.total}</span>}
          <label className="section-search">
            <span className="sr-only">Filter batches</span>
            <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter by batch name" aria-label="Filter batches" />
          </label>
        </div>
      </div>
      {error && <p className="memory-note section-note" role="alert">{error}</p>}
      {loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the batch list…</div>}
      {data && (
        <>
          <p className="wait-caption section-caption">
            Showing {shown.length} of {data.total} batches.
            {data.capped ? ' The reading stops at 2,000 batch names, so some may be missing.' : ''}
          </p>
          <div className="table-scroll section-table-scroll section-table-tall">
            <table className="data-table section-table acbs-batch-table">
              <thead>
                <tr>
                  <th scope="col" className="section-number">#</th>
                  <th scope="col">Batch name (J_RRGI)</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {shown.map((name, index) => (
                  <tr key={name}>
                    <td className="section-number">{index + 1}</td>
                    <td><strong className="acbs-code">{name}</strong></td>
                    <td className="acbs-row-action">
                      <button type="button" className="button button-secondary" onClick={() => onOpenRunDates(name)} aria-label={`Run dates for ${name}`}>
                        <CalendarDays size={13} /> Run dates
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {shown.length === 0 && <p className="empty-inline">{data.total === 0 ? 'BSDTADLS.J_SYRB has no batch names.' : 'No batch matches.'}</p>}
        </>
      )}
    </section>
  )
}

function BatchSelect({ label, value, names, loading, onChange, eodFirst = false }: {
  label: string
  value: string
  names: string[]
  loading: boolean
  onChange: (batch: string) => void
  eodFirst?: boolean
}) {
  const unknown = value && !names.includes(value) ? [value] : []
  const { eod, other } = groupBatches(names)
  return (
    <label className="filter-control acbs-batch-select">
      <span className="sr-only">{label}</span>
      <select aria-label={label} value={value} disabled={loading} onChange={(event) => onChange(event.target.value)}>
        <option value="">{loading ? 'Loading batches…' : eodFirst ? 'Select an EOD job' : 'Select a batch'}</option>
        {unknown.map((name) => <option key={name} value={name}>{name}</option>)}
        {eodFirst ? (
          <>
            {eod.length > 0 && <optgroup label={`EOD jobs (${eod.length})`}>{eod.map((name) => <option key={name} value={name}>{name}</option>)}</optgroup>}
            {other.length > 0 && <optgroup label={`Other batches (${other.length})`}>{other.map((name) => <option key={name} value={name}>{name}</option>)}</optgroup>}
          </>
        ) : names.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
      <ChevronDown size={13} aria-hidden="true" />
    </label>
  )
}

/** 2. List Run Date History for Batches: Query02, the distinct J_DYA8 values for the batch chosen from Query01. */
export function RunDatePanel({ databaseId, reloadKey, batch, onChooseBatch, onOpenRun }: {
  databaseId: string
  reloadKey: number
  batch: string
  onChooseBatch: (batch: string) => void
  onOpenRun: (batch: string, runDate: string) => void
}) {
  const [filter, setFilter] = useState('')
  const batches = useReading((signal) => getAcbsBatches(databaseId, signal), [databaseId, reloadKey], `acbs-batches:${databaseId}`)
  const runDates = useReading(
    batch ? (signal) => getAcbsRunDates(databaseId, batch, signal) : null, [databaseId, batch, reloadKey],
    batch ? `acbs-run-dates:${databaseId}:${batch}` : null,
  )
  const data = runDates.data && runDates.data.batch === batch ? runDates.data : null
  const wanted = filter.trim().toLowerCase()
  const shown = data?.dates
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => !wanted || item.value.toLowerCase().includes(wanted) || weekday(item).toLowerCase().includes(wanted)) ?? []

  return (
    <section className="panel acbs-tab-panel" aria-labelledby="acbs-run-dates">
      <div className="panel-heading section-heading-wrap">
        <div>
          <h2 id="acbs-run-dates"><CalendarDays size={18} /> 2. List Run Date History{batch ? `: ${batch}` : ''}</h2>
          <p>{batch ? `J_DYA8 where J_RRGI LIKE '${batch}%', newest first` : 'Choose a batch from List Batch Job History'}</p>
        </div>
        <div className="section-controls">
          <ReadAt at={data?.read_at} />
          {data && (
            <>
              <span className="section-figure"><small>Run dates</small>{data.total}</span>
              <span className="section-figure"><small>Latest</small>{data.latest ?? '—'}</span>
              <span className="section-figure"><small>Earliest</small>{data.earliest ?? '—'}</span>
            </>
          )}
          <BatchSelect
            label="Batch name" value={batch} names={batches.data?.batches ?? []} loading={batches.loading && !batches.data}
            onChange={(next) => { setFilter(''); onChooseBatch(next) }}
          />
          {data && (
            <label className="section-search">
              <span className="sr-only">Filter run dates</span>
              <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter by date or day" aria-label="Filter run dates" />
            </label>
          )}
        </div>
      </div>
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      {!batch && <p className="empty-inline acbs-empty">Select a batch to list its run dates.</p>}
      {runDates.error && batch && <p className="memory-note section-note" role="alert">{runDates.error}</p>}
      {batch && runDates.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the run dates…</div>}
      {data && (
        <>
          <p className="wait-caption section-caption">
            Showing {shown.length} of {data.total} run dates.
            {data.capped ? ' The reading stops at 5,000 dates, so older ones may be missing.' : ''}
          </p>
          <div className="table-scroll section-table-scroll section-table-tall">
            <table className="data-table section-table acbs-date-table">
              <thead>
                <tr>
                  <th scope="col" className="section-number">#</th>
                  <th scope="col">Run date (J_DYA8)</th>
                  <th scope="col">Day</th>
                  <th scope="col" className="section-number">Days since the previous run</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ item, index }) => {
                  const gap = daysSincePrevious(data.dates, index)
                  return (
                    <tr key={`${item.value}:${index}`}>
                      <td className="section-number">{index + 1}</td>
                      <td><strong className="acbs-code">{item.value}</strong></td>
                      <td>{weekday(item) || <span className="section-muted">—</span>}</td>
                      <td className="section-number">{gap == null ? <span className="section-muted">—</span> : gap}</td>
                      <td className="acbs-row-action">
                        <button type="button" className="button button-secondary" onClick={() => onOpenRun(data.batch, item.value)} aria-label={`EOD run history for ${data.batch} on ${item.value}`}>
                          <History size={13} /> EOD run
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {shown.length === 0 && <p className="empty-inline">{data.total === 0 ? `No run date is recorded for ${batch}.` : 'No run date matches.'}</p>}
        </>
      )}
    </section>
  )
}

/** 3. List EOD Run History: Query03, the steps of one run, for a batch from Query01 and a run date from Query02. */
export function EodRunPanel({ databaseId, reloadKey, batch, runDate, errorLogSet, onChoose, onOpenOverview }: {
  databaseId: string
  reloadKey: number
  batch: string
  runDate: string
  errorLogSet: boolean
  onChoose: (batch: string, runDate: string) => void
  onOpenOverview: () => void
}) {
  const batches = useReading((signal) => getAcbsBatches(databaseId, signal), [databaseId, reloadKey], `acbs-batches:${databaseId}`)
  const dates = useReading(
    batch ? (signal) => getAcbsRunDates(databaseId, batch, signal) : null, [databaseId, batch, reloadKey],
    batch ? `acbs-run-dates:${databaseId}:${batch}` : null,
  )
  const run = useReading(
    batch && runDate ? (signal) => getAcbsEodRun(databaseId, batch, runDate, signal) : null,
    [databaseId, batch, runDate, reloadKey],
    batch && runDate ? `acbs-eod-run:${databaseId}:${batch}:${runDate}` : null,
  )
  const data = run.data && run.data.batch === batch && run.data.run_date === runDate ? run.data : null
  const dateList = dates.data && dates.data.batch === batch ? dates.data.dates : []
  const dateOptions = runDate && !dateList.some((item) => item.value === runDate) ? [{ value: runDate, date: null }, ...dateList] : dateList

  return (
    <section className="panel acbs-tab-panel" aria-labelledby="acbs-eod-run">
      <div className="panel-heading section-heading-wrap">
        <div>
          <h2 id="acbs-eod-run"><History size={18} /> 3. List EOD Run History{batch && runDate ? `: ${batch} on ${runDate}` : ''}</h2>
          <p>{batch && runDate ? 'The latest run (MAX J_DYII) of this batch on this date, step by step' : 'Choose a batch, then the date it ran'}</p>
        </div>
        <div className="section-controls">
          <ReadAt at={data?.read_at} />
          <BatchSelect
            label="Batch name" value={batch} names={batches.data?.batches ?? []} loading={batches.loading && !batches.data}
            onChange={(next) => onChoose(next, '')}
          />
          <label className="filter-control acbs-batch-select">
            <span className="sr-only">Run date</span>
            <select aria-label="Run date" value={runDate} disabled={!batch || (dates.loading && !dates.data)} onChange={(event) => onChoose(batch, event.target.value)}>
              <option value="">{!batch ? 'Select a batch first' : dates.loading && !dates.data ? 'Loading dates…' : 'Select a run date'}</option>
              {dateOptions.map((item) => <option key={item.value} value={item.value}>{dateLabel(item)}</option>)}
            </select>
            <ChevronDown size={13} aria-hidden="true" />
          </label>
        </div>
      </div>
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      {dates.error && batch && <p className="memory-note section-note" role="alert">The run dates could not be read: {dates.error}</p>}
      {(!batch || !runDate) && <p className="empty-inline acbs-empty">{!batch ? 'Select a batch, then a run date.' : 'Select a run date to list the steps of that run.'}</p>}
      {run.error && batch && runDate && <p className="memory-note section-note" role="alert">{run.error}</p>}
      {batch && runDate && run.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the EOD run…</div>}
      {data && (
        <EodRunGrid
          key={`${data.batch}:${data.run_date}`} databaseId={databaseId} data={data} errorLogSet={errorLogSet} onOpenOverview={onOpenOverview}
          emptyText={`No step with a start time is recorded for ${batch} on ${runDate}.`}
        />
      )}
    </section>
  )
}

const REFRESH = [
  [0, 'Refresh off'],
  [15, 'Every 15 sec'],
  [30, 'Every 30 sec'],
  [60, 'Every minute'],
] as const

/** 4. Current EOD: Query03 for today's run of a batch, today being the database's date. Reads again on its own timer. */
export function CurrentEodPanel({ databaseId, reloadKey, batch, errorLogSet, onChooseBatch, onOpenOverview }: {
  databaseId: string
  reloadKey: number
  batch: string
  errorLogSet: boolean
  onChooseBatch: (batch: string) => void
  onOpenOverview: () => void
}) {
  const [refreshSeconds, setRefreshSeconds] = useState<number>(30)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!batch || refreshSeconds === 0) return undefined
    const timer = window.setInterval(() => setTick((value) => value + 1), refreshSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [batch, refreshSeconds])

  const batches = useReading((signal) => getAcbsBatches(databaseId, signal), [databaseId, reloadKey], `acbs-batches:${databaseId}`)
  const run = useReading(batch ? (signal) => getAcbsCurrentEod(databaseId, batch, signal) : null, [databaseId, batch, reloadKey, tick])
  const data = run.data && run.data.batch === batch ? run.data : null
  const state = !data ? null : data.total === 0 ? 'none' : data.running > 0 ? 'running' : 'finished'

  return (
    <section className="panel acbs-tab-panel" aria-labelledby="acbs-current-eod">
      <div className="panel-heading section-heading-wrap">
        <div>
          <h2 id="acbs-current-eod"><MonitorCheck size={18} /> 4. Current EOD{batch ? `: ${batch} today` : ''}</h2>
          <p>
            {data
              ? `Run date ${isoDay(data.run_date)} (${data.run_date}), the database date at ${data.database_time.slice(11)} database time`
              : "Today's run of an EOD job. Today is the database's date, so the page follows the database server's clock"}
          </p>
        </div>
        <div className="section-controls">
          <ReadAt at={data?.read_at} />
          {state && (
            <span className={`section-state acbs-current-state acbs-state-${state === 'running' ? 'warn' : state === 'finished' ? 'good' : 'neutral'}`} role="status">
              {state === 'running' ? `In progress: ${data?.running} step${data?.running === 1 ? '' : 's'} without an end`
                : state === 'finished' ? `Finished at ${data?.last_ended}` : 'No run today yet'}
            </span>
          )}
          <BatchSelect
            label="EOD job" value={batch} names={batches.data?.batches ?? []} loading={batches.loading && !batches.data}
            onChange={onChooseBatch} eodFirst
          />
          <label className="filter-control acbs-batch-select">
            <span className="sr-only">Read again</span>
            <select aria-label="Read again" value={refreshSeconds} onChange={(event) => setRefreshSeconds(Number(event.target.value))}>
              {REFRESH.map(([seconds, label]) => <option key={seconds} value={seconds}>{label}</option>)}
            </select>
            <ChevronDown size={13} aria-hidden="true" />
          </label>
        </div>
      </div>
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      {!batch && <p className="empty-inline acbs-empty">Select an EOD job to follow today's run.</p>}
      {run.error && batch && <p className="memory-note section-note" role="alert">{run.error}{data ? ' The steps below are from the last successful read.' : ''}</p>}
      {batch && run.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading today's run…</div>}
      {data && (
        <EodRunGrid
          key={`${data.batch}:${data.run_date}`} databaseId={databaseId} data={data} errorLogSet={errorLogSet} onOpenOverview={onOpenOverview}
          emptyText={`No step of ${data.batch} has started today (${data.run_date}). The page reads again ${refreshSeconds ? `every ${refreshSeconds} seconds` : 'when you refresh it'}.`}
        />
      )}
    </section>
  )
}

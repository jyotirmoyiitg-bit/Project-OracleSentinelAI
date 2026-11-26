import { useState } from 'react'
import { CalendarDays, ChevronDown, History } from 'lucide-react'
import { getBatches, getRunDates } from '../api'
import { DatabaseFrame, StatementNote, clockTime } from '../components/DatabaseFrame'
import type { RegisteredDatabase, RunDate } from '../types'
import { useReading } from '../useReading'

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

/** 2. List Run Date History for Batches: Query02, the distinct J_DYA8 values for the batch chosen from Query01. */
export function RunDatePage({ database, acbsUser, reloadKey, batch, onChooseBatch, onOpenRun }: {
  database: RegisteredDatabase
  acbsUser: string
  reloadKey: number
  batch: string
  onChooseBatch: (batch: string) => void
  onOpenRun: (batch: string, runDate: string) => void
}) {
  const [filter, setFilter] = useState('')
  const batches = useReading((signal) => getBatches(database.id, signal), [database.id, reloadKey])
  const runDates = useReading(batch ? (signal) => getRunDates(database.id, batch, signal) : null, [database.id, batch, reloadKey])
  const data = runDates.data && runDates.data.batch === batch ? runDates.data : null
  const wanted = filter.trim().toLowerCase()
  const shown = data?.dates
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => !wanted || item.value.toLowerCase().includes(wanted) || weekday(item).toLowerCase().includes(wanted)) ?? []
  const names = batches.data?.batches ?? []
  const options = batch && !names.includes(batch) ? [batch, ...names] : names

  return (
    <DatabaseFrame
      database={database}
      eyebrow="EOD Batches / 2"
      title="List Run Date History for Batches"
      lead={`Choose a batch from List Batch Job History. The dates it ran are read from BSDTADLS.J_SYRB as ${acbsUser}, newest first.`}
      actions={data && <span className="section-collected">Read {clockTime(data.read_at)}</span>}
    >
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      <section className="panel" aria-labelledby="run-dates">
        <div className="panel-heading section-heading-wrap">
          <div>
            <h2 id="run-dates"><CalendarDays size={18} /> {batch ? batch : 'Choose a batch'}</h2>
            <p>{batch ? `J_DYA8 where J_RRGI LIKE '${batch}%'` : 'The list holds every batch name from List Batch Job History'}</p>
          </div>
          <div className="section-controls">
            {data && (
              <>
                <span className="section-figure"><small>Run dates</small>{data.total}</span>
                <span className="section-figure"><small>Latest</small>{data.latest ?? '—'}</span>
                <span className="section-figure"><small>Earliest</small>{data.earliest ?? '—'}</span>
              </>
            )}
            <label className="filter-control acbs-batch-select">
              <span className="sr-only">Batch name</span>
              <select aria-label="Batch name" value={batch} disabled={batches.loading && !batches.data} onChange={(event) => { setFilter(''); onChooseBatch(event.target.value) }}>
                <option value="">{batches.loading && !batches.data ? 'Loading batches…' : 'Select a batch'}</option>
                {options.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
            {data && (
              <label className="section-search">
                <span className="sr-only">Filter run dates</span>
                <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter by date or day" aria-label="Filter run dates" />
              </label>
            )}
          </div>
        </div>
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
                        <td className="section-number">
                          {gap == null ? <span className="section-muted">—</span> : gap}
                        </td>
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
            <StatementNote statement={data.statement} account={acbsUser} />
          </>
        )}
      </section>
    </DatabaseFrame>
  )
}

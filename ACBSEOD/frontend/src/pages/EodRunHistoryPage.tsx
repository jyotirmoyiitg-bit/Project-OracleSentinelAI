import { ChevronDown, History } from 'lucide-react'
import { getBatches, getEodRunHistory, getRunDates } from '../api'
import { DatabaseFrame, clockTime } from '../components/DatabaseFrame'
import { EodRunGrid } from '../components/EodRunGrid'
import type { RegisteredDatabase, RunDate } from '../types'
import { useReading } from '../useReading'

function dateLabel(item: RunDate): string {
  if (!item.date) return item.value
  const day = new Date(`${item.date}T00:00:00`).toLocaleDateString('en-US', { weekday: 'short' })
  return `${item.date} (${day})`
}

/** 3. List EOD Run History: Query03, the steps of one batch run, for a batch from Query01 and a run date from Query02. */
export function EodRunHistoryPage({ database, acbsUser, reloadKey, batch, runDate, onChoose, onOpenConnection }: {
  database: RegisteredDatabase
  acbsUser: string
  reloadKey: number
  batch: string
  runDate: string
  onChoose: (batch: string, runDate: string) => void
  onOpenConnection: () => void
}) {
  const batches = useReading((signal) => getBatches(database.id, signal), [database.id, reloadKey])
  const dates = useReading(batch ? (signal) => getRunDates(database.id, batch, signal) : null, [database.id, batch, reloadKey])
  const run = useReading(
    batch && runDate ? (signal) => getEodRunHistory(database.id, batch, runDate, signal) : null,
    [database.id, batch, runDate, reloadKey],
  )
  const data = run.data && run.data.batch === batch && run.data.run_date === runDate ? run.data : null
  const dateList = dates.data && dates.data.batch === batch ? dates.data.dates : []
  const names = batches.data?.batches ?? []
  const batchOptions = batch && !names.includes(batch) ? [batch, ...names] : names
  const dateOptions = runDate && !dateList.some((item) => item.value === runDate) ? [{ value: runDate, date: null }, ...dateList] : dateList
  const choose = (nextBatch: string, nextDate: string) => {
    onChoose(nextBatch, nextDate)
  }

  return (
    <DatabaseFrame
      database={database}
      eyebrow="EOD Batches / 3"
      title="List EOD Run History"
      wide
      lead={`Choose a batch, then the date it ran. Every step of that run is read as ${acbsUser}: its status, start, end, duration, and the running elapsed time.`}
      actions={data && <span className="section-collected">Read {clockTime(data.read_at)}</span>}
    >
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      {dates.error && batch && <p className="memory-note section-note" role="alert">The run dates could not be read: {dates.error}</p>}
      <section className="panel" aria-labelledby="eod-run">
        <div className="panel-heading section-heading-wrap">
          <div>
            <h2 id="eod-run"><History size={18} /> {batch && runDate ? `${batch} on ${runDate}` : 'Choose a batch and a run date'}</h2>
            <p>{batch && runDate ? 'The latest run (MAX J_DYII) of this batch on this date, step by step' : 'Batch names come from List Batch Job History; dates from List Run Date History'}</p>
          </div>
          <div className="section-controls">
            <label className="filter-control acbs-batch-select">
              <span className="sr-only">Batch name</span>
              <select aria-label="Batch name" value={batch} disabled={batches.loading && !batches.data} onChange={(event) => choose(event.target.value, '')}>
                <option value="">{batches.loading && !batches.data ? 'Loading batches…' : 'Select a batch'}</option>
                {batchOptions.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
            <label className="filter-control acbs-batch-select">
              <span className="sr-only">Run date</span>
              <select aria-label="Run date" value={runDate} disabled={!batch || (dates.loading && !dates.data)} onChange={(event) => choose(batch, event.target.value)}>
                <option value="">{!batch ? 'Select a batch first' : dates.loading && !dates.data ? 'Loading dates…' : 'Select a run date'}</option>
                {dateOptions.map((item) => <option key={item.value} value={item.value}>{dateLabel(item)}</option>)}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
          </div>
        </div>
        {(!batch || !runDate) && <p className="empty-inline acbs-empty">{!batch ? 'Select a batch, then a run date.' : 'Select a run date to list the steps of that run.'}</p>}
        {run.error && batch && runDate && <p className="memory-note section-note" role="alert">{run.error}</p>}
        {batch && runDate && run.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the EOD run…</div>}
        {data && (
          <EodRunGrid
            key={`${data.batch}:${data.run_date}`} databaseId={database.id} data={data} acbsUser={acbsUser}
            emptyText={`No step with a start time is recorded for ${batch} on ${runDate}.`}
            errorLogPath={database.error_log_path} onOpenConnection={onOpenConnection}
          />
        )}
      </section>
    </DatabaseFrame>
  )
}

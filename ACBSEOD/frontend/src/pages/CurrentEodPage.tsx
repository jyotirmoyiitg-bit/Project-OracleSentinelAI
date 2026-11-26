import { useEffect, useState } from 'react'
import { ChevronDown, MonitorCheck } from 'lucide-react'
import { getBatches, getCurrentEod } from '../api'
import { DatabaseFrame, clockTime } from '../components/DatabaseFrame'
import { EodRunGrid } from '../components/EodRunGrid'
import type { RegisteredDatabase } from '../types'
import { useReading } from '../useReading'

const REFRESH = [
  [0, 'Refresh off'],
  [15, 'Every 15 sec'],
  [30, 'Every 30 sec'],
  [60, 'Every minute'],
] as const

/** EOD job names first: every batch whose name holds EOD. The other batches follow, as some sites name EOD jobs differently. */
export function groupBatches(names: string[]): { eod: string[]; other: string[] } {
  const eod = names.filter((name) => /EOD/i.test(name))
  return { eod, other: names.filter((name) => !/EOD/i.test(name)) }
}

/** YYYYMMDD as YYYY-MM-DD. */
function isoDay(value: string): string {
  return /^\d{8}$/.test(value) ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6)}` : value
}

/** 4. Current EOD: Query03 for today's run of a batch, today being the database's date. Reads again on a timer. */
export function CurrentEodPage({ database, acbsUser, reloadKey, batch, onChooseBatch, onOpenConnection }: {
  database: RegisteredDatabase
  acbsUser: string
  reloadKey: number
  batch: string
  onChooseBatch: (batch: string) => void
  onOpenConnection: () => void
}) {
  const [refreshSeconds, setRefreshSeconds] = useState<number>(30)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!batch || refreshSeconds === 0) return undefined
    const timer = window.setInterval(() => setTick((value) => value + 1), refreshSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [batch, refreshSeconds])

  const batches = useReading((signal) => getBatches(database.id, signal), [database.id, reloadKey])
  const run = useReading(batch ? (signal) => getCurrentEod(database.id, batch, signal) : null, [database.id, batch, reloadKey, tick])
  const data = run.data && run.data.batch === batch ? run.data : null
  const names = batches.data?.batches ?? []
  const { eod, other } = groupBatches(names)
  const unknown = batch && !names.includes(batch) ? [batch] : []
  const state = !data ? null : data.total === 0 ? 'none' : data.running > 0 ? 'running' : 'finished'

  return (
    <DatabaseFrame
      database={database}
      eyebrow="EOD Batches / 4"
      title="Current EOD"
      wide
      lead={`Today's run of an EOD job, step by step, read as ${acbsUser}. Today is the database's date, so the page follows the database server's clock.`}
      actions={data && <span className="section-collected">Read {clockTime(data.read_at)}</span>}
    >
      {batches.error && <p className="memory-note section-note" role="alert">The batch list could not be read: {batches.error}</p>}
      <section className="panel" aria-labelledby="current-eod">
        <div className="panel-heading section-heading-wrap">
          <div>
            <h2 id="current-eod"><MonitorCheck size={18} /> {batch ? `${batch} today` : 'Choose an EOD job'}</h2>
            <p>
              {data
                ? `Run date ${isoDay(data.run_date)} (${data.run_date}), the database date at ${data.database_time.slice(11)} database time`
                : 'EOD jobs are listed first: batch names holding EOD, from List Batch Job History'}
            </p>
          </div>
          <div className="section-controls">
            {state && (
              <span className={`section-state acbs-current-state acbs-state-${state === 'running' ? 'warn' : state === 'finished' ? 'good' : 'neutral'}`} role="status">
                {state === 'running' ? `In progress: ${data?.running} step${data?.running === 1 ? '' : 's'} without an end`
                  : state === 'finished' ? `Finished at ${data?.last_ended}` : 'No run today yet'}
              </span>
            )}
            <label className="filter-control acbs-batch-select">
              <span className="sr-only">EOD job</span>
              <select aria-label="EOD job" value={batch} disabled={batches.loading && !batches.data} onChange={(event) => onChooseBatch(event.target.value)}>
                <option value="">{batches.loading && !batches.data ? 'Loading batches…' : 'Select an EOD job'}</option>
                {unknown.map((name) => <option key={name} value={name}>{name}</option>)}
                {eod.length > 0 && <optgroup label={`EOD jobs (${eod.length})`}>{eod.map((name) => <option key={name} value={name}>{name}</option>)}</optgroup>}
                {other.length > 0 && <optgroup label={`Other batches (${other.length})`}>{other.map((name) => <option key={name} value={name}>{name}</option>)}</optgroup>}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
            <label className="filter-control acbs-batch-select">
              <span className="sr-only">Read again</span>
              <select aria-label="Read again" value={refreshSeconds} onChange={(event) => setRefreshSeconds(Number(event.target.value))}>
                {REFRESH.map(([seconds, label]) => <option key={seconds} value={seconds}>{label}</option>)}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
          </div>
        </div>
        {!batch && <p className="empty-inline acbs-empty">Select an EOD job to follow today's run.</p>}
        {run.error && batch && <p className="memory-note section-note" role="alert">{run.error}{data ? ' The steps below are from the last successful read.' : ''}</p>}
        {batch && run.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading today's run…</div>}
        {data && (
          <EodRunGrid
            key={`${data.batch}:${data.run_date}`}
            databaseId={database.id}
            data={data}
            acbsUser={acbsUser}
            errorLogPath={database.error_log_path}
            onOpenConnection={onOpenConnection}
            emptyText={`No step of ${data.batch} has started today (${data.run_date}). The page reads again ${refreshSeconds ? `every ${refreshSeconds} seconds` : 'when you refresh it'}.`}
          />
        )}
      </section>
    </DatabaseFrame>
  )
}

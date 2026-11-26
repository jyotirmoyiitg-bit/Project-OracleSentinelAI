import { useState } from 'react'
import { CalendarDays, ListChecks } from 'lucide-react'
import { getBatches } from '../api'
import { DatabaseFrame, StatementNote, clockTime } from '../components/DatabaseFrame'
import type { RegisteredDatabase } from '../types'
import { useReading } from '../useReading'

/** 1. List Batch Job History: Query01, the distinct batch names in BSDTADLS.J_SYRB. */
export function BatchListPage({ database, acbsUser, reloadKey, onOpenRunDates }: {
  database: RegisteredDatabase
  acbsUser: string
  reloadKey: number
  onOpenRunDates: (batch: string) => void
}) {
  const [filter, setFilter] = useState('')
  const { data, error, loading } = useReading((signal) => getBatches(database.id, signal), [database.id, reloadKey])
  const wanted = filter.trim().toLowerCase()
  const shown = data?.batches.filter((name) => name.toLowerCase().includes(wanted)) ?? []

  return (
    <DatabaseFrame
      database={database}
      eyebrow="EOD Batches / 1"
      title="List Batch Job History"
      lead={`Every batch name recorded in BSDTADLS.J_SYRB, read as ${acbsUser}. Choose a batch to list the dates it ran.`}
      actions={data && <span className="section-collected">Read {clockTime(data.read_at)}</span>}
    >
      {error && <p className="memory-note section-note" role="alert">{error}</p>}
      {loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the batch list…</div>}
      {data && (
        <section className="panel" aria-labelledby="batch-list">
          <div className="panel-heading section-heading-wrap">
            <div>
              <h2 id="batch-list"><ListChecks size={18} /> Batches</h2>
              <p>J_RRGI, distinct, in name order</p>
            </div>
            <div className="section-controls">
              <span className="section-figure"><small>Batches</small>{data.total}</span>
              <label className="section-search">
                <span className="sr-only">Filter batches</span>
                <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter by batch name" aria-label="Filter batches" />
              </label>
            </div>
          </div>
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
          <StatementNote statement={data.statement} account={acbsUser} />
        </section>
      )}
    </DatabaseFrame>
  )
}

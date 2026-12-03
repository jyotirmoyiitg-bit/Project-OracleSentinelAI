import { useState } from 'react'
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, Download, FileSearch, FileSpreadsheet, FileText, Lock, Sheet } from 'lucide-react'
import { acbsDownloadUrl, type AcbsDownloadFormat } from '../api'
import { useAcbsLicensed } from './acbsLicense'
import type { EodRunHistory, EodStep } from './types'
import { StepLogDialog } from './StepLogDialog'

/** Colour for a RUNSTAT text from J_CTDE (T0590), such as COMPLETED NORMALLY. */
export function statusTone(status: string | null): 'good' | 'bad' | 'warn' | 'neutral' {
  const text = (status ?? '').toUpperCase()
  if (/ABNORMAL|FAIL|ERROR|ABORT|CANCEL|KILL/.test(text)) return 'bad'
  if (/NORMAL|COMPLETE|SUCCESS|DONE|OK\b/.test(text)) return 'good'
  if (/RUN|PROGRESS|ACTIVE|START|WAIT|HOLD|PEND/.test(text)) return 'warn'
  return 'neutral'
}

/** Completed steps are shaded light green, failed ones light red, steps without an end amber. */
const ROW_CLASS: Record<ReturnType<typeof statusTone>, string | undefined> = {
  good: 'acbs-row-good', bad: 'acbs-row-bad', warn: 'acbs-row-warn', neutral: undefined,
}

/** A DURATION or ELAPSED text, HH:MM:SS, as seconds. */
export function durationSeconds(text: string | null): number | null {
  const match = /^(\d+):(\d{2}):(\d{2})/.exec((text ?? '').trim())
  if (!match) return null
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3])
}

/** How long a step ran against the longest step of the run: long at half or more, medium at a fifth or more. */
export function durationTone(seconds: number | null, longest: number): 'long' | 'medium' | 'short' | 'none' {
  if (seconds == null || longest <= 0) return 'none'
  const share = seconds / longest
  if (share >= 0.5) return 'long'
  if (share >= 0.2) return 'medium'
  return 'short'
}

/** The duration as text, with a bar behind it as long as its share of the longest step. */
function DurationBar({ text, seconds, longest }: { text: string | null; seconds: number | null; longest: number }) {
  if (!text) return <>—</>
  const share = seconds != null && longest > 0 ? seconds / longest : 0
  const tone = durationTone(seconds, longest)
  return (
    <span className={`acbs-duration acbs-duration-${tone}`} title={seconds != null && longest > 0 ? `${Math.round(share * 100)}% of the longest step` : undefined}>
      <span className="acbs-duration-bar" style={{ width: `${Math.max(seconds ? 3 : 0, share * 100)}%` }} aria-hidden="true" />
      <span className="acbs-duration-text">{text}</span>
    </span>
  )
}

export type SortKey = 'seq' | 'duration'
export interface StepSort { key: SortKey; direction: 'asc' | 'desc' }

/** Run order (Seq ascending) is where every run starts. */
export const RUN_ORDER: StepSort = { key: 'seq', direction: 'asc' }

/**
 * The sort after a click on a column heading. Seq always resets any Duration sort: the first click goes back to
 * run order, a click on Seq while it is sorted reverses it. Duration starts with the longest step, then reverses.
 */
export function nextSort(current: StepSort, key: SortKey): StepSort {
  if (current.key !== key) return key === 'seq' ? RUN_ORDER : { key, direction: 'desc' }
  return { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
}

/** Rows in the chosen order. Steps without a duration go last; equal durations keep run order. */
export function sortSteps<T extends { index: number; seconds: number | null }>(rows: T[], sort: StepSort): T[] {
  const sign = sort.direction === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => {
    if (sort.key === 'seq') return sign * (a.index - b.index)
    if (a.seconds == null && b.seconds == null) return a.index - b.index
    if (a.seconds == null) return 1
    if (b.seconds == null) return -1
    return sign * (a.seconds - b.seconds) || a.index - b.index
  })
}

function SortHeading({ label, title, sortKey, sort, onSort, numeric = false }: {
  label: string
  title: string
  sortKey: SortKey
  sort: StepSort
  onSort: (key: SortKey) => void
  numeric?: boolean
}) {
  const active = sort.key === sortKey
  const Icon = !active ? ArrowUpDown : sort.direction === 'asc' ? ArrowUp : ArrowDown
  const state = active ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none'
  return (
    <th scope="col" aria-sort={state} className={numeric ? 'section-number' : undefined}>
      <button type="button" className={`acbs-sort${active ? ' acbs-sort-active' : ''}`} onClick={() => onSort(sortKey)} title={title}>
        {label}
        <Icon size={12} aria-hidden="true" />
      </button>
    </th>
  )
}

const DOWNLOADS: Array<{ format: AcbsDownloadFormat; label: string; icon: typeof Sheet }> = [
  { format: 'csv', label: 'CSV', icon: FileText },
  { format: 'xlsx', label: 'Excel', icon: FileSpreadsheet },
  { format: 'pdf', label: 'PDF', icon: Sheet },
]

/**
 * The steps of one EOD run (Query03): figures, status and text filters, downloads, and the table with duration bars and
 * sortable Seq and Duration. Used by List EOD Run History and Current EOD. Give it a key per run so filters reset.
 */
export function EodRunGrid({ databaseId, data, emptyText, errorLogSet, onOpenOverview }: {
  databaseId: string
  data: EodRunHistory
  emptyText: string
  /** An error log path is saved. Steps that did not complete normally get an Error log button either way. */
  errorLogSet: boolean
  onOpenOverview: () => void
}) {
  const [logStep, setLogStep] = useState<EodStep | null>(null)
  const allowExports = useAcbsLicensed('exports')
  const allowErrorLog = useAcbsLicensed('error_log')
  const [filter, setFilter] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState<StepSort>(RUN_ORDER)
  const wanted = filter.trim().toLowerCase()
  const seconds = data?.steps.map((step) => durationSeconds(step.duration)) ?? []
  // The bars share one scale: the longest step of the whole run, whatever the filters show.
  const longest = Math.max(0, ...seconds.map((value) => value ?? 0))
  const longestIndex = longest > 0 ? seconds.indexOf(longest) : -1
  const longestStep = longestIndex >= 0 && data ? data.steps[longestIndex] : null
  const filtered = data?.steps
    .map((step, index) => ({ step, index, seconds: seconds[index] }))
    .filter(({ step }) => (
      (!status || (step.runstat ?? 'No status') === status)
      && (!wanted || [step.seq, step.step, step.stepname, step.runprocess, step.runfunction, step.runstat]
        .join(' ').toLowerCase().includes(wanted))
    )) ?? []
  const shown = sortSteps(filtered, sort)

  if (data.total === 0) {
    // Nothing to sort, filter, or download: say so where the table would be.
    return (
      <p className="acbs-run-empty" role="status">{emptyText}</p>
    )
  }

  return (
    <>
      <div className="acbs-run-figures" aria-label="Run summary">
        <span className="section-figure"><small>Steps</small>{data.total}</span>
        <span className="section-figure"><small>Started</small>{data.first_started ?? '—'}</span>
        <span className="section-figure"><small>Ended</small>{data.last_ended ?? '—'}</span>
        <span className="section-figure" title="From the first start to the last end"><small>Start to end</small>{data.span ?? '—'}</span>
        <span className="section-figure" title="ELAPSED of the last step: the step durations added up"><small>Elapsed</small>{data.elapsed ?? '—'}</span>
        {longestStep && (
          <span className="section-figure acbs-longest" title={`Step ${longestStep.seq}: ${longestStep.stepname ?? ''}`}>
            <small>Longest step</small>{longestStep.duration} · {longestStep.stepname ?? `step ${longestStep.seq}`}
          </span>
        )}
        <span className="acbs-run-statuses">
          {Object.entries(data.statuses).map(([name, count]) => (
            <span key={name} className={`section-state acbs-state-${statusTone(name)}`}>{name}: {count}</span>
          ))}
          {data.running > 0 && <span className="section-state acbs-state-warn">Without an end: {data.running}</span>}
        </span>
      </div>
      <div className="acbs-run-filters">
        <label className="filter-control acbs-batch-select">
          <span className="sr-only">Status shown</span>
          <select aria-label="Status shown" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            {Object.keys(data.statuses).map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
          <ChevronDown size={13} aria-hidden="true" />
        </label>
        <label className="section-search">
          <span className="sr-only">Filter steps</span>
          <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter by step, name, process, or function" aria-label="Filter steps" />
        </label>
        {!allowExports ? (
          <span className="license-lock-note"><Lock size={13} aria-hidden="true" /> Downloads are not in the license</span>
        ) : (
        <div className="acbs-downloads" role="group" aria-label="Download the whole grid">
          <span className="acbs-downloads-label"><Download size={13} aria-hidden="true" /> Download</span>
          {DOWNLOADS.map(({ format, label, icon: Icon }) => (
            <a
              key={format}
              className="button button-secondary"
              href={acbsDownloadUrl(databaseId, data.batch, data.run_date, format, sort.key, sort.direction)}
              download
              title={`All ${data.total} steps as ${label}, in the order shown (filters are not applied)`}
            >
              <Icon size={13} aria-hidden="true" /> {label}
            </a>
          ))}
        </div>
        )}
      </div>
      <p className="wait-caption section-caption">
        Showing {shown.length} of {data.total} steps
        {sort.key === 'duration' ? `, ${sort.direction === 'desc' ? 'longest' : 'shortest'} first` : sort.direction === 'desc' ? ', last step first' : ''}.
        {data.capped ? ' The reading stops at 5,000 steps, so some may be missing.' : ''}
        {longest > 0 && (
          <span className="acbs-duration-legend">
            {' '}Duration bars are measured against the longest step ({longestStep?.duration}):
            <span className="acbs-legend-swatch acbs-duration-long" /> half of it or more
            <span className="acbs-legend-swatch acbs-duration-medium" /> a fifth or more
            <span className="acbs-legend-swatch acbs-duration-short" /> shorter
          </span>
        )}
      </p>
      <div className="acbs-eod-scroll" tabIndex={0} aria-label="EOD run steps, scrolls in both directions">
        <table className="data-table section-table acbs-eod-table">
          <thead>
            <tr>
              <SortHeading
                label="Seq" sortKey="seq" sort={sort} onSort={(key) => setSort((current) => nextSort(current, key))}
                title={sort.key === 'seq' ? 'Reverse the run order' : 'Back to run order (clears the Duration sort)'}
              />
              <th scope="col">Step</th>
              <th scope="col" className="section-number" title="Sequence number">Seq no.</th>
              <th scope="col">Step name</th>
              <th scope="col">Run process</th>
              <th scope="col">Run function</th>
              <th scope="col">Status</th>
              <th scope="col">Started</th>
              <th scope="col">Ended</th>
              <SortHeading
                label="Duration" sortKey="duration" sort={sort} onSort={(key) => setSort((current) => nextSort(current, key))}
                title={sort.key === 'duration' && sort.direction === 'desc' ? 'Shortest first' : 'Longest first'}
              />
              <th scope="col">Elapsed</th>
            </tr>
          </thead>
          <tbody>
            {shown.map(({ step, index, seconds: stepSeconds }) => (
              <tr key={`${step.seq}:${step.step}:${index}`} className={ROW_CLASS[statusTone(step.runstat)]}>
                <td className="acbs-code">{step.seq}</td>
                <td className="acbs-code">{step.step}</td>
                <td className="section-number">{step.sequence_number ?? '—'}</td>
                <td className="acbs-step-name"><strong title={step.stepname ?? undefined}>{step.stepname ?? '—'}</strong></td>
                <td className="acbs-code">{step.runprocess ?? '—'}</td>
                <td className="acbs-code">{step.runfunction ?? '—'}</td>
                <td className="acbs-status-cell">
                  <span className={`section-state acbs-state-${statusTone(step.runstat)}`}>{step.runstat ?? 'No status'}</span>
                  {allowErrorLog && statusTone(step.runstat) !== 'good' && (
                    <button
                      type="button" className="acbs-log-button" onClick={() => setLogStep(step)}
                      aria-label={`Error log for step ${step.seq ?? ''}`}
                      title={errorLogSet ? 'Entries written to x_Err.log on the app server while this step ran' : 'No error log path is saved yet; an administrator sets it on the Overview'}
                    >
                      <FileSearch size={12} aria-hidden="true" /> Error log
                    </button>
                  )}
                </td>
                <td>{step.started ?? '—'}</td>
                <td>{step.ended ?? <span className="section-muted">no end yet</span>}</td>
                <td className="acbs-code acbs-duration-cell"><DurationBar text={step.duration} seconds={stepSeconds} longest={longest} /></td>
                <td className="acbs-code acbs-time">{step.elapsed ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && <p className="empty-inline">{data.total === 0 ? emptyText : 'No step matches.'}</p>}
      {logStep && (
        <StepLogDialog
          databaseId={databaseId} batch={data.batch} runDate={data.run_date} step={logStep} errorLogSet={errorLogSet}
          onClose={() => setLogStep(null)} onOpenOverview={() => { setLogStep(null); onOpenOverview() }}
        />
      )}
    </>
  )
}

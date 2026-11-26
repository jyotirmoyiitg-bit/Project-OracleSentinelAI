import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Copy, FileWarning, X } from 'lucide-react'
import { getAcbsStepErrorLog } from '../api'
import type { EodStep, LogEntry } from './types'
import { useReading } from './useReading'

const MARGINS = [0, 2, 5, 15, 60] as const
/** The choice that reads the whole calendar day the step started, instead of its own times. */
const WHOLE_DAY = -1

const ENDS_AT: Record<string, string> = {
  'step end': "the step's end",
  'next step start': 'the start of the next step (this step has no end)',
  'end of day': 'midnight (this step has no end and no step followed it)',
  'whole day': 'the end of the day',
  'no start': '—',
}
const BAD_TEXT = /error|fatal|fail|abort|exception|unable|ORA-\d+/i

/** The text with each step term marked, so the lines naming the step stand out. */
function Marked({ text, terms }: { text: string; terms: string[] }) {
  const usable = terms.filter((term) => term.length >= 3)
  if (!usable.length) return <>{text}</>
  const pattern = new RegExp(`(${usable.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  return <>{text.split(pattern).map((part, index) => (index % 2 ? <mark key={index}>{part}</mark> : part))}</>
}

function size(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} bytes`
}

function EntryCard({ entry, terms }: { entry: LogEntry; terms: string[] }) {
  const message = entry.fields.find((field) => field.label.toLowerCase() === 'message')
  const bad = BAD_TEXT.test(message?.value ?? entry.text)
  return (
    <article className={`acbs-log-entry${bad ? ' acbs-log-entry-bad' : ''}${entry.matches.length ? ' acbs-log-entry-match' : ''}`}>
      <header>
        <strong className="acbs-code">{entry.at}</strong>
        <span className="acbs-sub">line {entry.line}</span>
        {entry.matches.length > 0
          ? entry.matches.map((term) => <span key={term} className="section-state acbs-state-warn">names {term}</span>)
          : <span className="section-state acbs-state-neutral">does not name this step</span>}
      </header>
      {entry.fields.length > 0 && (
        <dl className="acbs-log-fields">
          {entry.fields.map((field, index) => (
            <div key={`${field.label}:${index}`} className={field.label.toLowerCase() === 'message' ? 'acbs-log-message' : undefined}>
              <dt>{field.label}</dt>
              <dd><Marked text={field.value || '—'} terms={terms} />{field.note && <small>{field.note}</small>}</dd>
            </div>
          ))}
        </dl>
      )}
      {entry.text ? (
        <details open={entry.fields.length === 0}>
          <summary>Whole entry as written{entry.cut ? ' (cut at 8,000 characters)' : ''}</summary>
          <pre><Marked text={entry.text} terms={terms} /></pre>
        </details>
      ) : null}
    </article>
  )
}

/** The x_Err.log entries written on the app server while one step ran, with a few minutes either side. */
export function StepLogDialog({ databaseId, batch, runDate, step, errorLogSet, onClose, onOpenOverview }: {
  databaseId: string
  batch: string
  runDate: string
  step: EodStep
  errorLogSet: boolean
  onClose: () => void
  onOpenOverview: () => void
}) {
  const [margin, setMargin] = useState(5)
  const [onlyMatching, setOnlyMatching] = useState(false)
  const [copied, setCopied] = useState('')
  const close = useRef<HTMLButtonElement>(null)
  const log = useReading(
    errorLogSet
      ? (signal) => getAcbsStepErrorLog(databaseId, batch, runDate, step.seq ?? '', step.step ?? '', Math.max(margin, 0), margin === WHOLE_DAY ? 'day' : 'step', signal)
      : null,
    [databaseId, batch, runDate, step.seq, step.step, margin, errorLogSet],
  )
  const data = log.data
  const shown = data ? data.entries.filter((entry) => !onlyMatching || entry.matches.length > 0) : []

  useEffect(() => {
    close.current?.focus()
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const copy = () => {
    const text = shown.map((entry) => entry.text || [entry.at, ...entry.fields.map((field) => `${field.label}: ${field.value}`)].join('\n')).join('\n\n')
    navigator.clipboard.writeText(text).then(() => setCopied('Copied')).catch(() => setCopied('Copy was refused by the browser'))
  }

  return (
    <div className="dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="dialog-card acbs-log-dialog" role="dialog" aria-modal="true" aria-labelledby="step-log-title">
        <div className="dialog-head">
          <div>
            <h2 id="step-log-title"><FileWarning size={17} /> Error log for step {step.seq}: {step.stepname ?? 'no name'}</h2>
            <p className="acbs-log-sub">
              {batch} on {runDate} · {step.runprocess ?? '—'} / {step.runfunction ?? '—'} · {step.runstat ?? 'No status'} ·{' '}
              {step.started ?? '—'} to {step.ended ?? 'no end yet'}
            </p>
          </div>
          <button ref={close} type="button" className="icon-button" aria-label="Close" onClick={onClose}><X size={16} /></button>
        </div>

        {!errorLogSet ? (
          <div className="acbs-run-empty">
            No error log is set for this database. An administrator saves the path of x_Err.log on the app server, such as
            {' '}<code>{String.raw`\\APPSRV01\ACBSFILES\Temp\X_ERR.LOG`}</code>, on the ACBS EOD Overview.
            <div className="registration-actions"><button type="button" className="button button-primary" onClick={onOpenOverview}>Open Overview</button></div>
          </div>
        ) : (
          <>
            <div className="acbs-log-controls">
              <label className="filter-control acbs-batch-select">
                <span className="sr-only">Time window</span>
                <select aria-label="Time window" value={margin} onChange={(event) => setMargin(Number(event.target.value))}>
                  {MARGINS.map((value) => <option key={value} value={value}>{value ? `Step times, ${value} min either side` : 'Step times only'}</option>)}
                  <option value={WHOLE_DAY}>Whole day of the run</option>
                </select>
                <ChevronDown size={13} aria-hidden="true" />
              </label>
              <label className="acbs-log-check">
                <input type="checkbox" checked={onlyMatching} onChange={(event) => setOnlyMatching(event.target.checked)} />
                Only entries naming {data?.terms.length ? data.terms.join(', ') : 'this step'}
              </label>
              {shown.length > 0 && (
                <button type="button" className="button button-secondary" onClick={copy}><Copy size={13} /> Copy {shown.length === 1 ? 'entry' : `${shown.length} entries`}</button>
              )}
              {copied && <span className="acbs-sub" role="status">{copied}</span>}
            </div>
            {log.error && <p className="memory-note section-note" role="alert">{log.error}</p>}
            {log.loading && !data && <div className="loading-state" role="status"><span className="spinner" /> Reading the error log…</div>}
            {data && (
              <>
                <p className="wait-caption acbs-log-caption">
                  {data.total} entr{data.total === 1 ? 'y' : 'ies'} from {data.window.from ?? '—'} to {data.window.to ?? '—'}
                  {data.window.whole_day ? ', the whole day the step started' : `, up to ${ENDS_AT[data.window.ends_at] ?? data.window.ends_at}`}
                  {data.window.margin_minutes
                    ? ` (${data.window.margin_minutes} min before the start${data.window.ends_at === 'end of day' ? '' : ' and after the end'})`
                    : ''}
                  {data.matching ? `; ${data.matching} naming the step` : ''}.
                  {' '}Read {data.log.whole_file ? 'the whole file' : `the last ${size(data.log.bytes_read)}`} of {data.log.path ?? 'the error log'} ({size(data.log.size)}, changed {data.log.modified}).
                  {' '}Times are the app server's clock{data.first_entry_at ? `; the part read runs from ${data.first_entry_at} to ${data.last_entry_at}` : ''}.
                </p>
                {data.window_before_part_read && (
                  <p className="memory-note section-note">The step started before the oldest entry read. Earlier entries may be in the part of the file not read.</p>
                )}
                {data.capped && <p className="memory-note section-note">Only the first 300 entries are shown.</p>}
                {!data.detail && <p className="section-detail-note">The operating system user, the job number, and each entry as written are shown to an administrator.</p>}
                <div className="acbs-log-list">
                  {!data.recognised && (
                    <div>
                      <p className="acbs-run-empty">No entry times could be read from this log, so its last {data.tail_lines.length} lines are shown as written.</p>
                      <pre className="acbs-log-tail">{data.tail_lines.join('\n')}</pre>
                    </div>
                  )}
                  {data.recognised && shown.length === 0 && (
                    <p className="acbs-run-empty">
                      {data.total === 0
                        ? (margin === WHOLE_DAY ? 'Nothing was written to the error log on the day this step started.'
                          : `Nothing was written to the error log while this step ran${margin ? ` or within ${margin} minutes either side` : ''}. Try Whole day of the run.`)
                        : 'No entry names this step. Clear the tick to see every entry of the time window.'}
                    </p>
                  )}
                  {shown.map((entry) => <EntryCard key={`${entry.line}:${entry.at}`} entry={entry} terms={data.terms} />)}
                </div>
              </>
            )}
          </>
        )}
      </section>
    </div>
  )
}

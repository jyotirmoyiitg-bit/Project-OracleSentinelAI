import { useState } from 'react'
import { CircleCheck, CircleX, FileSearch, Lock, PackageCheck, RefreshCw, Save } from 'lucide-react'
import { ApiError, checkAcbs, setAcbsErrorLog, testAcbsErrorLog } from '../api'
import { clockTime } from '../components/DatabaseView'
import { useAcbsLicensed } from './acbsLicense'
import type { AcbsStatus, ErrorLogTest } from './types'

const STATUS_TEXT: Record<AcbsStatus['status'], string> = {
  acbs: 'Hosts ACBS',
  no_access: 'Grant needed',
  not_acbs: 'No ACBS',
  unknown: 'Not checked',
}

/** What each ACBS table is read for. */
const TABLE_USE: Record<string, string> = {
  J_SYSPF: 'ACBS version',
  J_SYRB: 'Batch runs: options 1 to 4',
  J_SYRL: 'Run steps: options 3 and 4',
  J_SYRS: 'Step definitions: options 3 and 4',
  J_CTDE: 'Status names (T0590): options 3 and 4',
}

function Fact({ label, value }: { label: string; value: string }) {
  return <div><dt>{label}</dt><dd>{value || '—'}</dd></div>
}

function size(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} bytes`
}

/** Where x_Err.log of the LANSA app server is, and a test read of it. An administrator sets the path. */
function ErrorLogPanel({ status, onChanged }: { status: AcbsStatus; onChanged: (next: AcbsStatus) => void }) {
  const saved = status.error_log.path ?? ''
  const [path, setPath] = useState(saved)
  const [busy, setBusy] = useState<'save' | 'test' | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [test, setTest] = useState<ErrorLogTest | null>(null)
  const changed = path.trim() !== saved
  const roots = status.error_log.roots ?? []

  async function save() {
    setBusy('save')
    setError('')
    setNote('')
    setTest(null)
    try {
      const next = await setAcbsErrorLog(status.database_id, path.trim())
      setPath(next.error_log.path ?? '')
      setNote(next.error_log.configured ? 'Saved.' : 'Cleared.')
      onChanged(next)
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'The path could not be saved.')
    } finally {
      setBusy(null)
    }
  }

  async function read() {
    setBusy('test')
    setError('')
    setNote('')
    try {
      setTest(await testAcbsErrorLog(status.database_id))
    } catch (reason) {
      setTest(null)
      setError(reason instanceof ApiError ? reason.message : 'The error log could not be read.')
    } finally {
      setBusy(null)
    }
  }

  const message = test?.last_entry?.fields.find((field) => field.label.toLowerCase() === 'message')
  return (
    <section className="panel acbs-errorlog-panel" aria-labelledby="acbs-error-log">
      <div className="panel-heading">
        <div>
          <h2 id="acbs-error-log"><FileSearch size={18} /> LANSA error log</h2>
          <p>x_Err.log on the ACBS app server, read over a Windows share, read only. The Error log button on an EOD step reads it.</p>
        </div>
        <span className={`acbs-status acbs-status-${status.error_log.configured ? 'set' : 'unknown'}`}>{status.error_log.configured ? 'set' : 'not set'}</span>
      </div>
      {status.error_log.can_set ? (
        <>
          <form className="acbs-errorlog-form" onSubmit={(event) => { event.preventDefault(); void save() }}>
            <label>
              <span>Path of x_Err.log (UNC)</span>
              <input
                value={path} onChange={(event) => setPath(event.target.value)} spellCheck={false} aria-label="Error log path"
                placeholder={roots[0] ? `${roots[0]}\\X_ERR.LOG` : String.raw`\\APPSRV01\ACBSFILES\Temp\X_ERR.LOG`}
              />
            </label>
            <button type="submit" className="button button-primary" disabled={busy != null || !changed}><Save size={14} /> {busy === 'save' ? 'Saving…' : 'Save'}</button>
            <button type="button" className="button button-secondary" disabled={busy != null || !saved || changed} onClick={() => { void read() }}>
              <FileSearch size={14} /> {busy === 'test' ? 'Reading…' : 'Test read'}
            </button>
          </form>
          <p className="operator-hint">
            {roots.length
              ? <>Allowed folders (acbs_error_log_roots, Admin, ACBS EOD section): {roots.map((root) => <code key={root}>{root}</code>)}.</>
              : <>No folder is allowed yet. Add the share to acbs_error_log_roots in the ACBS EOD section of the Admin page.</>}
            {' '}The Windows account running Oracle Sentinel needs read access to the share.
            {status.error_log.changed_by ? ` Last set by ${status.error_log.changed_by}.` : ''}
          </p>
        </>
      ) : (
        <p className="acbs-message">
          {status.error_log.configured
            ? 'An error log is set for this database. Steps that did not complete normally have an Error log button.'
            : 'No error log is set yet. An administrator saves its path here.'}
          {!status.detail ? ' The path is shown to an administrator.' : ''}
        </p>
      )}
      {error && <p className="memory-note section-note" role="alert">{error}</p>}
      {note && <p className="acbs-message" role="status">{note}</p>}
      {test && (
        <dl className="acbs-facts" aria-label="Error log test read">
          <Fact label="Size" value={`${size(test.size)}${test.whole_file ? '' : `, last ${size(test.bytes_read)} read`}`} />
          <Fact label="Last changed" value={test.modified} />
          <Fact label="Entries read" value={String(test.entries_read)} />
          <Fact label="First entry" value={test.first_entry_at ?? ''} />
          <Fact label="Last entry" value={test.last_entry_at ?? ''} />
          <Fact label="Last message" value={message?.value ?? ''} />
        </dl>
      )}
    </section>
  )
}

/** Overview of the tab: whether the database hosts ACBS, its version, what GSYSTEM can read, and the error log. */
export function AcbsOverview({ status, onChanged }: { status: AcbsStatus; onChanged: (next: AcbsStatus) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const allowErrorLog = useAcbsLicensed('error_log')

  async function check() {
    setBusy(true)
    setError('')
    try {
      onChanged(await checkAcbs(status.database_id))
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'The ACBS check could not run.')
    } finally {
      setBusy(false)
    }
  }

  const readable = new Set(status.readable_tables)
  return (
    <>
      <div className="acbs-overview-grid">
        <section className="panel" aria-labelledby="acbs-host">
          <div className="panel-heading">
            <div>
              <h2 id="acbs-host"><PackageCheck size={18} /> ACBS on this database</h2>
              <p>Read as GSYSTEM, the monitoring account. The version is in BSDTADLS.J_SYSPF.</p>
            </div>
            <span className={`acbs-status acbs-status-${status.status}`}>{STATUS_TEXT[status.status]}</span>
          </div>
          <dl className="acbs-facts">
            <Fact label="ACBS version" value={status.version} />
            <Fact label="Major (J_EAFI)" value={status.major_version} />
            <Fact label="Minor (J_EAGI)" value={status.minor_version} />
            <Fact label="Service pack (DSBLXI)" value={status.service_pack} />
            <Fact label="Build (DSBLYI)" value={status.build_number} />
            <Fact label="Checked" value={clockTime(status.checked_at ?? undefined)} />
          </dl>
          <p className="acbs-message">{status.message}</p>
          {status.check_error && <p className="memory-note section-note" role="alert">The last check could not read the database: {status.check_error}</p>}
          {error && <p className="memory-note section-note" role="alert">{error}</p>}
          <div className="registration-actions acbs-check-actions">
            <button className="button button-primary" type="button" disabled={busy} onClick={() => { void check() }}>
              <RefreshCw size={14} /> {busy ? 'Checking…' : 'Check again'}
            </button>
          </div>
        </section>
        <section className="panel" aria-labelledby="acbs-tables">
          <div className="panel-heading">
            <div>
              <h2 id="acbs-tables">Tables GSYSTEM can read</h2>
              <p>READ on five BSDTADLS tables and nothing else: scripts/oracle/05_grant_acbs_gsystem.sql</p>
            </div>
          </div>
          <ul className="acbs-table-access" aria-label="ACBS table access">
            {Object.entries(TABLE_USE).map(([table, use]) => (
              <li key={table}>
                {readable.has(table)
                  ? <CircleCheck size={15} className="acbs-access-yes" aria-label="Readable" />
                  : <CircleX size={15} className="acbs-access-no" aria-label="Not readable" />}
                <strong className="acbs-code">{table}</strong>
                <span>{use}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
      {status.hosts_acbs && (allowErrorLog
        ? <ErrorLogPanel status={status} onChanged={onChanged} />
        : <p className="license-lock-note"><Lock size={13} aria-hidden="true" /> The LANSA error log is not in the license.</p>)}
    </>
  )
}

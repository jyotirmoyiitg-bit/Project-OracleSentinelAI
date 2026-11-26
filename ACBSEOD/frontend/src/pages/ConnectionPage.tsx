import { useState } from 'react'
import { FileSearch, KeyRound, Lock, RefreshCw, Save, ServerCog, Trash2 } from 'lucide-react'
import { ApiError, deleteDatabase, recheckDatabase, setErrorLogPath, testErrorLog } from '../api'
import { useFeature } from '../license'
import { AccountDot } from '../components/AcbsSidebar'
import { DatabaseFrame, clockTime } from '../components/DatabaseFrame'
import type { ErrorLogTest, RegisteredDatabase } from '../types'

function Fact({ label, value }: { label: string; value: string }) {
  return <div><dt>{label}</dt><dd>{value || '—'}</dd></div>
}

function size(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} bytes`
}

/** Where x_Err.log of the LANSA app server is, as a UNC path, and a test read of it. */
function ErrorLogPanel({ database, roots, readMb, onSaved }: {
  database: RegisteredDatabase
  roots: string[]
  readMb: number
  onSaved: (database: RegisteredDatabase) => void
}) {
  const [path, setPath] = useState(database.error_log_path)
  const [busy, setBusy] = useState<'save' | 'test' | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [test, setTest] = useState<ErrorLogTest | null>(null)
  const changed = path.trim() !== database.error_log_path

  async function save() {
    setBusy('save')
    setError('')
    setSaved('')
    setTest(null)
    try {
      const next = await setErrorLogPath(database.id, path.trim())
      setPath(next.error_log_path)
      setSaved(next.error_log_path ? 'Saved.' : 'Cleared.')
      onSaved(next)
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'The path could not be saved.')
    } finally {
      setBusy(null)
    }
  }

  async function read() {
    setBusy('test')
    setError('')
    setSaved('')
    try {
      setTest(await testErrorLog(database.id))
    } catch (reason) {
      setTest(null)
      setError(reason instanceof ApiError ? reason.message : 'The error log could not be read.')
    } finally {
      setBusy(null)
    }
  }

  const message = test?.last_entry?.fields.find((field) => field.label.toLowerCase() === 'message')
  return (
    <section className="panel acbs-errorlog-panel" aria-labelledby="error-log">
      <div className="panel-heading">
        <div>
          <h2 id="error-log"><FileSearch size={18} /> LANSA error log</h2>
          <p>x_Err.log on the ACBS app server, read over a Windows share, read only. Error log buttons on EOD steps read it.</p>
        </div>
        <span className={`acbs-status acbs-status-${database.error_log_path ? 'connected' : 'unknown'}`}>{database.error_log_path ? 'set' : 'not set'}</span>
      </div>
      <form className="acbs-errorlog-form" onSubmit={(event) => { event.preventDefault(); void save() }}>
        <label>
          <span>Path of x_Err.log (UNC)</span>
          <input
            value={path} onChange={(event) => setPath(event.target.value)} spellCheck={false} aria-label="Error log path"
            placeholder={roots[0] ? `${roots[0]}\\X_ERR.LOG` : String.raw`\\APPSRV01\ACBSFILES\Temp\X_ERR.LOG`}
          />
        </label>
        <button type="submit" className="button button-primary" disabled={busy != null || !changed}><Save size={14} /> {busy === 'save' ? 'Saving…' : 'Save'}</button>
        <button type="button" className="button button-secondary" disabled={busy != null || !database.error_log_path || changed} onClick={() => { void read() }}>
          <FileSearch size={14} /> {busy === 'test' ? 'Reading…' : 'Test read'}
        </button>
      </form>
      <p className="operator-hint">
        {roots.length
          ? <>Allowed folders (ERROR_LOG_ROOTS in ACBSEOD/.env): {roots.map((root) => <code key={root}>{root}</code>)}. The last {readMb} MB of the file is read.</>
          : <>No folder is allowed yet. An administrator lists the share in ERROR_LOG_ROOTS in ACBSEOD/.env and restarts ACBS Sentinel.</>}
        {' '}The Windows account running ACBS Sentinel needs read access to the share.
      </p>
      {error && <p className="memory-note section-note" role="alert">{error}</p>}
      {saved && <p className="acbs-message" role="status">{saved}</p>}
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

/** Connection: which database the alias reaches, and whether each account connects. */
export function ConnectionPage({ database, monitorUser, acbsUser, errorLogRoots, errorLogReadMb, onSaved, onChanged, onRemoved }: {
  database: RegisteredDatabase
  monitorUser: string
  acbsUser: string
  errorLogRoots: string[]
  errorLogReadMb: number
  onSaved: (database: RegisteredDatabase) => void
  onChanged: () => void
  onRemoved: () => void
}) {
  const [busy, setBusy] = useState<'check' | 'remove' | null>(null)
  const allowErrorLog = useFeature('error_log')
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState('')

  async function check() {
    setBusy('check')
    setError('')
    try {
      await recheckDatabase(database.id)
      onChanged()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'The connection could not be checked.')
    } finally {
      setBusy(null)
    }
  }

  async function remove() {
    setBusy('remove')
    setError('')
    try {
      await deleteDatabase(database.id)
      onRemoved()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'The database could not be removed.')
      setBusy(null)
    }
  }

  return (
    <DatabaseFrame
      database={database}
      eyebrow="Connection"
      title="Database connection"
      lead={`${monitorUser} reads which database this is. ${acbsUser} reads the ACBS batch tables, read-only. Passwords stay in the backend's .env.`}
      actions={(
        <>
          {database.checked_at && <span className="section-collected">Checked {clockTime(database.checked_at)}</span>}
          <button className="button button-primary" type="button" disabled={busy != null} onClick={() => { void check() }}>
            <RefreshCw size={14} /> {busy === 'check' ? 'Checking…' : 'Check again'}
          </button>
        </>
      )}
    >
      {error && <p className="memory-note section-note" role="alert">{error}</p>}
      <div className="acbs-account-grid">
        <section className="panel" aria-labelledby="monitor-account">
          <div className="panel-heading">
            <div>
              <h2 id="monitor-account"><ServerCog size={18} /> {monitorUser}</h2>
              <p>Monitoring account: database identity only</p>
            </div>
            <span className={`acbs-status acbs-status-${database.monitor_status}`}><AccountDot status={database.monitor_status} />{database.monitor_status}</span>
          </div>
          <dl className="acbs-facts">
            <Fact label="Database" value={database.db_name} />
            <Fact label="Container" value={database.container} />
            <Fact label="Instance" value={database.instance_name} />
            <Fact label="Oracle version" value={database.version} />
            <Fact label="Open mode" value={database.open_mode} />
            <Fact label="TNS alias" value={database.tns_alias} />
          </dl>
          <p className="acbs-message">{database.monitor_message || 'Not checked yet.'}</p>
        </section>
        <section className="panel" aria-labelledby="acbs-account">
          <div className="panel-heading">
            <div>
              <h2 id="acbs-account"><KeyRound size={18} /> {acbsUser}</h2>
              <p>ACBS account: read-only on BSDTADLS and LX_DTA</p>
            </div>
            <span className={`acbs-status acbs-status-${database.acbs_status}`}><AccountDot status={database.acbs_status} />{database.acbs_status}</span>
          </div>
          <dl className="acbs-facts">
            <Fact label="Batch table" value="BSDTADLS.J_SYRB" />
            <Fact label="Used by" value="EOD Batches 1 and 2" />
            <Fact label="Session" value="SET TRANSACTION READ ONLY" />
          </dl>
          <p className="acbs-message">{database.acbs_message || 'Not checked yet.'}</p>
        </section>
      </div>
      {allowErrorLog
        ? <ErrorLogPanel database={database} roots={errorLogRoots} readMb={errorLogReadMb} onSaved={onSaved} />
        : <p className="license-lock-note"><Lock size={13} aria-hidden="true" /> The LANSA error log is not in the license.</p>}
      <section className="panel acbs-registration-facts" aria-labelledby="registration">
        <div className="panel-heading">
          <div>
            <h2 id="registration">Registration</h2>
            <p>Saved in the ACBS Sentinel store, not in Oracle</p>
          </div>
          {!confirming && (
            <button type="button" className="button heading-danger" disabled={busy != null} onClick={() => setConfirming(true)}>
              <Trash2 size={14} /> Remove database
            </button>
          )}
        </div>
        <dl className="acbs-facts">
          <Fact label="Display name" value={database.display_name} />
          <Fact label="Environment" value={database.environment} />
          <Fact label="Owner" value={database.owner} />
          <Fact label="Registered" value={clockTime(database.created_at)} />
        </dl>
        {confirming && (
          <div className="acbs-confirm" role="alert">
            <p>Remove {database.display_name} from ACBS Sentinel? Nothing in Oracle changes. You can register it again later.</p>
            <div className="registration-actions">
              <button type="button" className="button heading-danger" disabled={busy != null} onClick={() => { void remove() }}>
                <Trash2 size={14} /> {busy === 'remove' ? 'Removing…' : 'Remove'}
              </button>
              <button type="button" className="button button-secondary" disabled={busy != null} onClick={() => setConfirming(false)}>Keep it</button>
            </div>
          </div>
        )}
      </section>
    </DatabaseFrame>
  )
}

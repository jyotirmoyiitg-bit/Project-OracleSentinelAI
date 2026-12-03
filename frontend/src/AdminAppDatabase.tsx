import { useEffect, useState } from 'react'
import {
  ApiError, getAppDatabase, saveAppDatabase, testAppDatabase,
  type AppDatabaseFacts, type AppDatabaseSummary, type AppDatabaseValues,
} from './api'

/*
 * Phase 34: the application database (PostgreSQL). Its credentials are kept in .env, not in the database
 * they describe, so a saved change takes effect when the API restarts. The password is never shown.
 */

const PGVECTOR: Record<AppDatabaseFacts['pgvector'], string> = {
  in_use: 'In use',
  installed: 'Installed, not in use',
  available: 'Available on the server, not installed in this database',
  not_available: 'Not available on this server',
  unknown: 'Unknown',
}

function searchMode(facts: AppDatabaseFacts): string {
  if (facts.search_mode === 'vectors') return 'By meaning (pgvector) and keywords'
  if (facts.search_mode === 'keywords') return 'Keywords only (pgvector not in use)'
  return 'Unknown'
}

function valuesFrom(summary: AppDatabaseSummary): AppDatabaseValues {
  if (summary.backend !== 'postgresql') {
    // A test or preview database (SQLite) has no PostgreSQL parts to start from.
    return { location: 'local', host: 'localhost', port: 5432, database: 'sentinel', user: 'sentinel_app', password: '', vectors: 'auto' }
  }
  return {
    location: summary.location, host: summary.host || 'localhost', port: summary.port || 5432,
    database: summary.database || 'sentinel', user: summary.user || 'sentinel_app', password: '',
    vectors: summary.vectors_setting,
  }
}

export function AppDatabasePanel() {
  const [summary, setSummary] = useState<AppDatabaseSummary | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<AppDatabaseValues | null>(null)
  const [result, setResult] = useState<AppDatabaseFacts | null>(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [force, setForce] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    getAppDatabase(controller.signal).then(setSummary).catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setError(reason instanceof ApiError ? reason.message : 'Could not read the application database.')
    })
    return () => controller.abort()
  }, [])

  const problem = (candidate: AppDatabaseValues): string => {
    if (!candidate.host.trim() || candidate.host.length > 255) return 'Enter a host name of up to 255 characters.'
    if (!Number.isInteger(candidate.port) || candidate.port < 1 || candidate.port > 65535) return 'Enter a port from 1 to 65535.'
    if (!candidate.database.trim() || candidate.database.length > 63) return 'Enter a database name of up to 63 characters.'
    if (!candidate.user.trim() || candidate.user.length > 63) return 'Enter a user name of up to 63 characters.'
    return ''
  }

  const failure = (reason: unknown, fallback: string): string => {
    if (reason instanceof ApiError && reason.status === 422) return 'Check the values: host, port 1 to 65535, and database and user of up to 63 characters.'
    return reason instanceof Error ? reason.message : fallback
  }

  const change = (field: keyof AppDatabaseValues, value: string | number) => {
    setValues((current) => current ? { ...current, [field]: value } : current)
    setResult(null)
  }

  async function test() {
    if (!values) return
    const invalid = problem(values)
    if (invalid) { setError(invalid); return }
    setBusy('test'); setError(''); setNotice('')
    try {
      setResult(await testAppDatabase(values))
    } catch (reason: unknown) {
      setError(failure(reason, 'The test did not run.'))
    } finally {
      setBusy('')
    }
  }

  async function save() {
    if (!values) return
    const invalid = problem(values)
    if (invalid) { setError(invalid); return }
    setBusy('save'); setError(''); setNotice('')
    try {
      const saved = await saveAppDatabase({ ...values, force })
      setResult(saved.facts)
      setNotice(`${saved.message}${saved.backup ? ` The previous file was kept as ${saved.backup}.` : ''}`)
      setEditing(false)
      setSummary((current) => current ? { ...current, restart_needed: true } : current)
    } catch (reason: unknown) {
      setError(failure(reason, 'Could not save.'))
    } finally {
      setBusy('')
    }
  }

  return (
    <section className="appdb-panel" aria-labelledby="appdb-title">
      <div className="appdb-head">
        <h2 id="appdb-title">Application database (PostgreSQL)</h2>
        {summary && !editing && (
          <button className="button" type="button" onClick={() => { setValues(valuesFrom(summary)); setEditing(true); setResult(null); setNotice('') }}>
            Change credentials
          </button>
        )}
      </div>
      <p>Where Oracle Sentinel keeps its own data. The credentials are kept in <code>{summary?.env_file ?? '.env'}</code>, with the password encrypted, and a change is used after the API restarts.</p>
      {error && <div className="inline-error" role="alert">{error}</div>}
      {notice && <p className="appdb-notice" role="status">{notice}</p>}
      {summary?.restart_needed && <p className="appdb-warning" role="status">Saved settings differ from the running connection. Restart the API to use them.</p>}
      {summary && (
        <dl className="appdb-facts">
          <div><dt>Runs in</dt><dd>{summary.location === 'local' ? 'Local PostgreSQL' : 'Docker (docker-compose)'}</dd></div>
          <div><dt>Server</dt><dd>{summary.backend === 'postgresql' ? `${summary.host}:${summary.port} / ${summary.database}` : `${summary.backend} (test or preview database, not PostgreSQL)`}</dd></div>
          <div><dt>User</dt><dd>{summary.user} {summary.password_set ? '(password set)' : '(no password)'}</dd></div>
          <div><dt>Settings from</dt><dd>{summary.source}</dd></div>
          <div><dt>Version</dt><dd>{summary.ok ? summary.server_version || '—' : summary.message}</dd></div>
          <div><dt>pgvector</dt><dd>{PGVECTOR[summary.pgvector] ?? summary.pgvector}</dd></div>
          <div><dt>Knowledge search</dt><dd>{searchMode(summary)}</dd></div>
          <div><dt>Schema</dt><dd>{summary.schema_version || '—'}{summary.schema_version && summary.schema_version !== summary.schema_head ? ` (expected ${summary.schema_head})` : ''}, {summary.tables} tables</dd></div>
        </dl>
      )}
      {editing && values && (
        <form className="appdb-form" onSubmit={(event) => { event.preventDefault(); void save() }}>
          <label>Runs in
            <select value={values.location} onChange={(event) => change('location', event.target.value)}>
              <option value="local">Local PostgreSQL</option>
              <option value="docker">Docker (docker-compose)</option>
            </select>
          </label>
          <label>Host<input value={values.host} onChange={(event) => change('host', event.target.value)} required /></label>
          <label>Port<input type="number" min={1} max={65535} value={values.port} onChange={(event) => change('port', Number(event.target.value))} required /></label>
          <label>Database<input value={values.database} onChange={(event) => change('database', event.target.value)} required /></label>
          <label>User<input value={values.user} onChange={(event) => change('user', event.target.value)} required /></label>
          <label>Password<input type="password" autoComplete="new-password" placeholder="Leave blank to keep the saved password" value={values.password} onChange={(event) => change('password', event.target.value)} /></label>
          <label>Knowledge search
            <select value={values.vectors} onChange={(event) => change('vectors', event.target.value)}>
              <option value="auto">Use pgvector when the database has it</option>
              <option value="off">Keywords only</option>
            </select>
          </label>
          {result && (
            <p className={result.ok ? 'appdb-test appdb-test-ok' : 'appdb-test appdb-test-bad'} role="status">
              {result.ok
                ? `Connected: PostgreSQL ${result.server_version}. pgvector: ${PGVECTOR[result.pgvector]}. Schema ${result.schema_version || 'not created yet'}.`
                : result.message}
            </p>
          )}
          <label className="appdb-force"><input type="checkbox" checked={force} onChange={(event) => setForce(event.target.checked)} /> Save anyway if the test fails</label>
          <div className="appdb-actions">
            <button className="button" type="button" disabled={busy !== ''} onClick={() => { void test() }}>{busy === 'test' ? 'Testing…' : 'Test connection'}</button>
            <button className="button button-primary" type="submit" disabled={busy !== ''}>{busy === 'save' ? 'Saving…' : 'Save'}</button>
            <button className="button" type="button" disabled={busy !== ''} onClick={() => { setEditing(false); setResult(null) }}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  )
}

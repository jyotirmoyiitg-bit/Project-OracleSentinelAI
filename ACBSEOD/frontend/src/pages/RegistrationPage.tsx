import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, Database, Plus, RefreshCw } from 'lucide-react'
import { ApiError, getTnsAliases, registerDatabase, testConnection } from '../api'
import { AccountDot } from '../components/AcbsSidebar'
import type { ConnectionCheck, RegisteredDatabase, Registration, TnsAliasList } from '../types'

function CheckResult({ check }: { check: ConnectionCheck }) {
  return (
    <ul className="acbs-check" aria-label="Connection test">
      {[check.monitor, check.acbs].map((account) => (
        <li key={account.account}>
          <AccountDot status={account.status} />
          <strong>{account.username}</strong>
          <span>{account.status === 'connected' ? 'connected' : 'failed'}</span>
          <small>{account.message}</small>
        </li>
      ))}
    </ul>
  )
}

/** Add database: pick an alias from the backend's tnsnames.ora, test both accounts, and save. */
export function RegistrationPage({ monitorUser, acbsUser, onBack, onRegistered }: {
  monitorUser: string
  acbsUser: string
  onBack: () => void
  onRegistered: (database: RegisteredDatabase) => void
}) {
  const [aliases, setAliases] = useState<TnsAliasList | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const [busy, setBusy] = useState<'test' | 'register' | null>(null)
  const [error, setError] = useState('')
  const [check, setCheck] = useState<ConnectionCheck | null>(null)
  const [form, setForm] = useState<Registration>({ tns_alias: '', display_name: '', environment: 'dev', owner: '' })
  const mounted = useRef(true)
  // React's development mode mounts twice, so the page is marked open again on each mount.
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    getTnsAliases(controller.signal)
      .then((response) => { if (!controller.signal.aborted) setAliases(response) })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setLoadError(reason instanceof ApiError ? reason.message : 'Could not load TNS aliases.')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [retry])

  function update(field: keyof Registration, value: string) {
    setForm((current) => ({
      ...current, [field]: value,
      ...(field === 'tns_alias' && (!current.display_name || current.display_name === current.tns_alias) ? { display_name: value } : {}),
    }))
    setError('')
    if (field === 'tns_alias') setCheck(null)
  }

  async function execute(register: boolean) {
    setBusy(register ? 'register' : 'test')
    setError('')
    try {
      if (register) {
        const database = await registerDatabase(form)
        if (mounted.current) onRegistered(database)
      } else {
        const result = await testConnection(form.tns_alias)
        if (mounted.current) setCheck(result)
      }
    } catch (reason) {
      if (mounted.current) setError(reason instanceof ApiError ? reason.message : 'Could not complete the registration.')
    } finally {
      if (mounted.current) setBusy(null)
    }
  }

  const canSubmit = !loading && !loadError && !!form.tns_alias && !!form.display_name.trim() && busy == null
  const available = aliases?.items.filter((alias) => !alias.registered) ?? []
  return (
    <main className="page-shell registration-page">
      <button className="back-link" onClick={onBack}><ArrowLeft size={16} /> All databases</button>
      <section className="page-heading"><div><div className="eyebrow">DATABASE REGISTRY</div><h1>Add database</h1><p>Select an alias from the backend server's tnsnames.ora.</p></div></section>
      <section className="panel registration-panel">
        <div className="panel-heading"><div><h2><Database size={18} /> Oracle database with ACBS</h2><p>Registration is saved in the ACBS Sentinel store and survives restarts.</p></div></div>
        <p className="registration-note">
          Two accounts are used. {monitorUser} reads which database the alias reaches. {acbsUser} reads the ACBS batch tables in BSDTADLS and LX_DTA, read-only.
          Both passwords come from the backend's ACBSEOD/.env. No password is entered or stored in this browser.
        </p>
        {loading && <p className="registration-note" role="status">Loading TNS aliases...</p>}
        {loadError && <div className="registration-error" role="alert"><p>{loadError}</p><button className="button button-secondary" onClick={() => setRetry((value) => value + 1)}><RefreshCw size={14} /> Retry aliases</button></div>}
        {!loading && !loadError && aliases && available.length === 0 && <p className="registration-note">Every alias in tnsnames.ora is already registered.</p>}
        <form className="registration-form" onSubmit={(event: FormEvent) => { event.preventDefault(); if (canSubmit) void execute(true) }}>
          <fieldset disabled={busy != null || loading || !!loadError}>
            <label>TNS alias<select required aria-label="TNS alias" value={form.tns_alias} onChange={(event) => update('tns_alias', event.target.value)}>
              <option value="">Select a database alias</option>
              {aliases?.items.map((alias) => <option value={alias.name} key={alias.name} disabled={alias.registered}>{alias.name}{alias.registered ? ' (already registered)' : ''}</option>)}
            </select></label>
            <label>Display name<input required maxLength={255} value={form.display_name} onChange={(event) => update('display_name', event.target.value)} /></label>
            <label>Environment<select value={form.environment} onChange={(event) => update('environment', event.target.value)}>
              <option value="dev">Development</option><option value="test">Test</option><option value="staging">Staging</option><option value="production">Production</option>
            </select></label>
            <label>Owner (optional)<input maxLength={255} value={form.owner} onChange={(event) => update('owner', event.target.value)} /></label>
          </fieldset>
          {check && <CheckResult check={check} />}
          {check && !check.can_register && <div className="registration-error" role="alert">{monitorUser} must connect before the database can be registered.</div>}
          {check && check.can_register && check.acbs.status !== 'connected' && (
            <p className="registration-warning" role="status">The database can be registered, but the EOD Batches options need {acbsUser} to connect. Create it with the scripts in ACBSEOD/scripts/oracle.</p>
          )}
          {error && <div className="registration-error" role="alert">{error}</div>}
          <div className="registration-actions">
            <button type="button" className="button button-secondary" disabled={!canSubmit} onClick={() => { void execute(false) }}>{busy === 'test' ? 'Testing both accounts…' : 'Test connection'}</button>
            <button type="submit" className="button button-primary" disabled={!canSubmit}><Plus size={15} />{busy === 'register' ? 'Registering…' : 'Register database'}</button>
          </div>
          <p className="registration-note">Registration tests both accounts again before saving. If {monitorUser} cannot connect, the database is not registered.</p>
        </form>
      </section>
    </main>
  )
}

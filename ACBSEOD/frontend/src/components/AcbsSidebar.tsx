import { useEffect, useState } from 'react'
import { Activity, ChevronDown, ChevronRight, Database, LayoutDashboard, Lock, Plus, RefreshCw, Workflow } from 'lucide-react'
import type { ConnectionStatus, RegisteredDatabase } from '../types'
import { StorageCylinder } from './StorageCylinder'
import { useFeature } from '../license'

export type EodView = 'batch-history' | 'run-date-history' | 'eod-history' | 'current-eod'
export type DatabaseView = 'overview' | EodView

/** The options under EOD Batches, in the order the user numbered them. */
export const EOD_VIEWS: Array<{ id: EodView; number: number; label: string; soon?: boolean }> = [
  { id: 'batch-history', number: 1, label: 'List Batch Job History' },
  { id: 'run-date-history', number: 2, label: 'List Run Date History for Batches' },
  { id: 'eod-history', number: 3, label: 'List EOD Run History' },
  { id: 'current-eod', number: 4, label: 'Current EOD' },
]

export function isEodView(view: DatabaseView | null): view is EodView {
  return EOD_VIEWS.some((item) => item.id === view)
}

/** One dot for a database: green when both accounts connect, yellow when one does, red when neither does. */
export function databaseHealth(database: RegisteredDatabase): 'healthy' | 'warning' | 'critical' | 'unknown' {
  const states = [database.monitor_status, database.acbs_status]
  if (states.every((state) => state === 'connected')) return 'healthy'
  if (states.includes('connected')) return 'warning'
  if (states.every((state) => state === 'failed')) return 'critical'
  return 'unknown'
}

const HEALTH_LABEL = { healthy: 'Both accounts connect', warning: 'One account does not connect', critical: 'Not connected', unknown: 'Not checked' }

export function AccountDot({ status }: { status: ConnectionStatus }) {
  return <span className={`acbs-account-dot acbs-account-${status}`} aria-hidden="true" />
}

/** The database the app is connected to, with the two accounts it uses. */
function ConnectedTo({ database, monitorUser, acbsUser }: { database: RegisteredDatabase; monitorUser: string; acbsUser: string }) {
  return (
    <section className="acbs-connected" aria-label="Connected database">
      <span className="acbs-connected-caption">Connected to</span>
      <div className="acbs-connected-main">
        <span className="acbs-connected-mark" aria-hidden="true"><StorageCylinder percent={100} /></span>
        <span className="acbs-connected-text">
          <strong>{database.container || database.db_name || database.display_name}</strong>
          <small>{database.tns_alias}{database.version ? ` · Oracle ${database.version}` : ''}</small>
        </span>
      </div>
      <ul className="acbs-connected-accounts">
        <li title={database.monitor_message}><AccountDot status={database.monitor_status} />{monitorUser}<span>{database.monitor_status}</span></li>
        <li title={database.acbs_message}><AccountDot status={database.acbs_status} />{acbsUser}<span>{database.acbs_status}</span></li>
      </ul>
    </section>
  )
}

export function AcbsSidebar({ databases, selectedId, view, homeSelected, loading, error, monitorUser, acbsUser, onHome, onSelect, onOpen, onRegister, onRetry }: {
  databases: RegisteredDatabase[] | null
  selectedId: string | null
  view: DatabaseView | null
  homeSelected: boolean
  loading: boolean
  error: string
  monitorUser: string
  acbsUser: string
  onHome: () => void
  onSelect: (id: string) => void
  onOpen: (view: DatabaseView) => void
  onRegister: () => void
  onRetry: () => void
}) {
  const selected = databases?.find((database) => database.id === selectedId) ?? null
  // EOD Batches opens with a click, and stays open while one of its options is shown.
  const [eodOpen, setEodOpen] = useState(isEodView(view))
  const allowEod = useFeature('eod_batches')
  useEffect(() => {
    if (isEodView(view)) setEodOpen(true)
  }, [view])
  return (
    <aside className="database-sidebar acbs-sidebar" aria-label="Registered databases">
      {selected && <ConnectedTo database={selected} monitorUser={monitorUser} acbsUser={acbsUser} />}
      {selected && (
        <nav className="acbs-options" aria-label="Database options">
          <button
            type="button"
            className={`acbs-option ${view === 'overview' ? 'sidebar-selected' : ''}`}
            aria-current={view === 'overview' ? 'page' : undefined}
            onClick={() => onOpen('overview')}
          >
            <Activity size={15} /><span className="acbs-option-label">Connection</span>
          </button>
          {!allowEod && <p className="license-lock-note acbs-option"><Lock size={14} aria-hidden="true" /> EOD Batches are not in the license</p>}
          {allowEod && <button
            type="button"
            className="acbs-option acbs-group-toggle"
            aria-expanded={eodOpen}
            aria-controls="eod-batch-options"
            onClick={() => setEodOpen((open) => !open)}
          >
            <Workflow size={15} />
            <span className="acbs-option-label">EOD Batches</span>
            <span className="acbs-group-count">{EOD_VIEWS.length}</span>
            {eodOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
          </button>}
          {allowEod && eodOpen && (
            <ol id="eod-batch-options" className="acbs-group" aria-label="EOD batch options">
              {EOD_VIEWS.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`acbs-option acbs-suboption ${view === item.id ? 'sidebar-selected' : ''}`}
                    aria-current={view === item.id ? 'page' : undefined}
                    onClick={() => onOpen(item.id)}
                  >
                    <span className="acbs-option-number" aria-hidden="true">{item.number}</span>
                    <span className="acbs-option-label">{item.label}</span>
                    {item.soon && <span className="acbs-soon">Soon</span>}
                  </button>
                </li>
              ))}
            </ol>
          )}
        </nav>
      )}
      <div className="sidebar-heading"><h2>Databases</h2><span className="count-pill">{databases?.length ?? '-'}</span></div>
      <button className="button button-primary sidebar-add" onClick={onRegister}><Plus size={15} /> Add database</button>
      <nav aria-label="Database navigation">
        <button className={`sidebar-home ${homeSelected ? 'sidebar-selected' : ''}`} aria-current={homeSelected ? 'page' : undefined} onClick={onHome}>
          <LayoutDashboard size={17} /> All databases
        </button>
        {loading && !databases && <p className="sidebar-note" role="status">Loading databases...</p>}
        {error && (
          <div className="sidebar-error" role="alert">
            <p>{error}</p>
            <button className="button button-secondary" onClick={onRetry}><RefreshCw size={14} /> Retry database list</button>
          </div>
        )}
        {!error && databases?.length === 0 && <p className="sidebar-note">No databases registered.</p>}
        <ul className="sidebar-databases">
          {databases?.map((database) => {
            const health = databaseHealth(database)
            return (
              <li key={database.id}>
                <button
                  className={`sidebar-target ${selectedId === database.id ? 'sidebar-selected' : ''}`}
                  aria-label={`Select ${database.display_name}`}
                  aria-current={selectedId === database.id ? 'page' : undefined}
                  onClick={() => onSelect(database.id)}
                >
                  <Database size={16} aria-hidden="true" />
                  <span className="sidebar-target-name"><strong>{database.display_name}</strong><small>{database.tns_alias}</small></span>
                  <span className={`sidebar-health sidebar-health-${health}`} aria-label={`${database.display_name}: ${HEALTH_LABEL[health]}`} title={HEALTH_LABEL[health]} />
                </button>
              </li>
            )
          })}
        </ul>
      </nav>
      <p className="sidebar-note">Green: both accounts connect. Yellow: one does. Red: neither. Gray: not checked.</p>
      <p className="sidebar-note">Choosing another database keeps the option you are on.</p>
    </aside>
  )
}

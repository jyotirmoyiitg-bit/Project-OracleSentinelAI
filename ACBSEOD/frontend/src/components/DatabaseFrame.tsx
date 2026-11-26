import type { ReactNode } from 'react'
import type { RegisteredDatabase } from '../types'
import { databaseHealth } from './AcbsSidebar'
import { StorageCylinder } from './StorageCylinder'

const HEALTH_TEXT = { healthy: 'Connected', warning: 'Partly connected', critical: 'Not connected', unknown: 'Not checked' }

/** A time the backend stamped in UTC, in the browser's clock. */
export function clockTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(/(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso : `${iso}Z`)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString([], { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** The database a page is about: cylinder mark, name, alias, container, and connection state. */
export function ActiveDatabase({ database }: { database: RegisteredDatabase }) {
  const health = databaseHealth(database)
  return (
    <div className="graph-active" aria-label="Active database">
      <span className="graph-active-mark" aria-hidden="true"><StorageCylinder percent={100} /></span>
      <span className="graph-active-text">
        <span>Active database</span>
        <strong>{database.display_name}</strong>
        <small>{database.tns_alias} · {database.container || database.db_name || 'container unknown'} · {database.environment}</small>
      </span>
      <span className={`acbs-health acbs-health-${health}`}>{HEALTH_TEXT[health]}</span>
    </div>
  )
}

/** The heading every database option shares, like the database sections of Oracle Sentinel. */
export function DatabaseFrame({ database, eyebrow, title, lead, actions, wide = false, children }: {
  database: RegisteredDatabase
  eyebrow: string
  title: string
  lead: string
  actions?: ReactNode
  /** Use the whole width of the window, for wide tables. */
  wide?: boolean
  children: ReactNode
}) {
  return (
    <main className={`page-shell graph-page section-page${wide ? ' acbs-wide' : ''}`}>
      <section className="page-heading">
        <div>
          <div className="eyebrow">{eyebrow.toUpperCase()} <span className="eyebrow-dot">/</span> {database.display_name.toUpperCase()}</div>
          <h1>{title}</h1>
          <p>{lead}</p>
          <ActiveDatabase database={database} />
        </div>
        {actions && <div className="graph-actions">{actions}</div>}
      </section>
      {children}
    </main>
  )
}

/** The fixed statement a reading ran, folded away until asked for. */
export function StatementNote({ statement, account }: { statement: string; account: string }) {
  return (
    <details className="acbs-statement">
      <summary>Statement run as {account}</summary>
      <pre>{statement}</pre>
    </details>
  )
}

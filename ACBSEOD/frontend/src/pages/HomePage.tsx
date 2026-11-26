import { Database, Plus } from 'lucide-react'
import { AccountDot, databaseHealth } from '../components/AcbsSidebar'
import { clockTime } from '../components/DatabaseFrame'
import { MetricCard } from '../components/MetricCard'
import { StatePanel } from '../components/StatePanel'
import type { RegisteredDatabase } from '../types'

/** All databases: each registration with the state of its two accounts. */
export function HomePage({ databases, monitorUser, acbsUser, synthetic, onOpen, onRegister }: {
  databases: RegisteredDatabase[] | null
  monitorUser: string
  acbsUser: string
  synthetic: boolean
  onOpen: (id: string) => void
  onRegister: () => void
}) {
  const list = databases ?? []
  const connected = list.filter((database) => databaseHealth(database) === 'healthy').length
  return (
    <main className="page-shell">
      <section className="page-heading">
        <div>
          <div className="eyebrow">ACBS SENTINEL</div>
          <h1>ACBS databases</h1>
          <p>Choose a database to list its batches and the dates each batch ran.</p>
        </div>
        <button className="button button-primary" type="button" onClick={onRegister}><Plus size={15} /> Add database</button>
      </section>
      {synthetic && <p className="registration-warning" role="status">Demonstration mode: SYNTHETIC_MODE=true, so the data is made up and Oracle is not contacted.</p>}
      <section className="metric-grid" aria-label="Summary">
        <MetricCard label="Databases" value={databases ? list.length : '—'} detail="Registered in ACBS Sentinel" icon={<Database size={18} />} />
        <MetricCard label="Fully connected" value={databases ? connected : '—'} detail={`${monitorUser} and ${acbsUser} both connect`} icon={<Database size={18} />} tone={connected === list.length && list.length > 0 ? 'good' : 'default'} />
      </section>
      {databases && list.length === 0 ? (
        <StatePanel
          title="No database registered"
          message="Add a database from the backend's tnsnames.ora. The connection is checked before it is saved."
          icon={<Database size={23} />}
          action={<button className="button button-primary" type="button" onClick={onRegister}><Plus size={15} /> Add database</button>}
        />
      ) : (
        <section className="panel" aria-labelledby="all-databases">
          <div className="panel-heading"><div><h2 id="all-databases"><Database size={18} /> Databases</h2><p>Select a row to open the database</p></div></div>
          <div className="table-scroll">
            <table className="data-table section-table">
              <thead>
                <tr>
                  <th scope="col">Database</th>
                  <th scope="col">Container</th>
                  <th scope="col">Oracle</th>
                  <th scope="col">Environment</th>
                  <th scope="col">{monitorUser}</th>
                  <th scope="col">{acbsUser}</th>
                  <th scope="col">Checked</th>
                </tr>
              </thead>
              <tbody>
                {list.map((database) => (
                  <tr key={database.id} className="acbs-row-link" tabIndex={0} onClick={() => onOpen(database.id)} onKeyDown={(event) => { if (event.key === 'Enter') onOpen(database.id) }}>
                    <td><strong>{database.display_name}</strong><small className="acbs-sub">{database.tns_alias}</small></td>
                    <td>{database.container || '—'}</td>
                    <td>{database.version || '—'}</td>
                    <td>{database.environment}</td>
                    <td title={database.monitor_message}><AccountDot status={database.monitor_status} /> {database.monitor_status}</td>
                    <td title={database.acbs_message}><AccountDot status={database.acbs_status} /> {database.acbs_status}</td>
                    <td>{clockTime(database.checked_at) || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  )
}

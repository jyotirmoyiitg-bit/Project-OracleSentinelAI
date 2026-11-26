import { useEffect, useState } from 'react'
import { KeyRound, Lock, RefreshCw } from 'lucide-react'
import { getAcbsStatus } from '../api'
import { DatabaseView, SectionTabs } from '../components/DatabaseView'
import { StatePanel } from '../components/StatePanel'
import { useAcbsLicensed } from './acbsLicense'
import { AcbsOverview } from './AcbsOverview'
import { BatchListPanel, CurrentEodPanel, EodRunPanel, RunDatePanel } from './AcbsOptions'
import type { AcbsStatus } from './types'
import { rememberAcbsStatus } from './useAcbsTab'
import './acbs.css'

export type AcbsView = 'overview' | 'batches' | 'run-dates' | 'eod-run' | 'current'

const VIEWS: ReadonlyArray<readonly [AcbsView, string]> = [
  ['overview', 'Overview'],
  ['batches', '1. Batch Job History'],
  ['run-dates', '2. Run Date History'],
  ['eod-run', '3. EOD Run History'],
  ['current', '4. Current EOD'],
]

/** The tab's views, the batch and run date chosen, and the readings below them. */
function AcbsWorkspace({ picture }: { picture: AcbsStatus }) {
  const [status, setStatus] = useState(picture)
  const [view, setView] = useState<AcbsView>('overview')
  const [batch, setBatch] = useState('')
  const [runDate, setRunDate] = useState('')
  const [reloadKey, setReloadKey] = useState(0)
  const eodBatches = useAcbsLicensed('eod_batches')
  useEffect(() => {
    setStatus(picture)
    rememberAcbsStatus(picture)
  }, [picture])

  const changed = (next: AcbsStatus) => {
    setStatus(next)
    rememberAcbsStatus(next)
  }
  const options = status.hosts_acbs && eodBatches
  const shown = options ? VIEWS : VIEWS.slice(0, 1)
  const active = options ? view : 'overview'
  const databaseId = status.database_id
  const errorLogSet = status.error_log.configured
  const openOverview = () => setView('overview')

  return (
    <>
      <div className="acbs-view-bar">
        <SectionTabs label="ACBS EOD views" tabs={shown} active={active} onChange={setView} />
        {active !== 'overview' && (
          <button type="button" className="button button-secondary" onClick={() => setReloadKey((value) => value + 1)}>
            <RefreshCw size={14} /> Read again
          </button>
        )}
      </div>
      {status.hosts_acbs && !eodBatches && (
        <p className="license-lock-note acbs-lock-panel"><Lock size={13} aria-hidden="true" /> EOD Batches is not in the license, so only the overview is shown.</p>
      )}
      {active === 'overview' && <AcbsOverview status={status} onChanged={changed} />}
      {active === 'batches' && (
        <BatchListPanel databaseId={databaseId} reloadKey={reloadKey} onOpenRunDates={(name) => { setBatch(name); setRunDate(''); setView('run-dates') }} />
      )}
      {active === 'run-dates' && (
        <RunDatePanel
          databaseId={databaseId} reloadKey={reloadKey} batch={batch}
          onChooseBatch={(name) => { setBatch(name); setRunDate('') }}
          onOpenRun={(name, day) => { setBatch(name); setRunDate(day); setView('eod-run') }}
        />
      )}
      {active === 'eod-run' && (
        <EodRunPanel
          databaseId={databaseId} reloadKey={reloadKey} batch={batch} runDate={runDate} errorLogSet={errorLogSet}
          onChoose={(name, day) => { setBatch(name); setRunDate(day) }} onOpenOverview={openOverview}
        />
      )}
      {active === 'current' && (
        <CurrentEodPanel
          databaseId={databaseId} reloadKey={reloadKey} batch={batch} errorLogSet={errorLogSet}
          onChooseBatch={(name) => { setBatch(name); setRunDate('') }} onOpenOverview={openOverview}
        />
      )}
    </>
  )
}

/**
 * ACBS EOD: the ACBS batch and end-of-day pages of one database, read as GSYSTEM. The tab shows for a database that
 * hosts ACBS, and the license must include ACBS Sentinel. Nothing in Oracle can be changed from here.
 */
export function AcbsPage({ databaseId, onAskCopilot, onOpenDatabase, onRefreshStatus, onOpenLicense }: {
  databaseId: string
  onAskCopilot: (id: string) => void
  onOpenDatabase: (id: string) => void
  onRefreshStatus: (refreshing: boolean, callback: () => void) => void
  onOpenLicense: () => void
}) {
  const licensed = useAcbsLicensed()
  if (!licensed) {
    return (
      <main className="page-shell">
        <StatePanel
          tone="error" title="Not in the license" message="The license key does not include ACBS Sentinel, so the ACBS EOD tab is off."
          icon={<KeyRound size={23} />}
          action={<button className="button button-primary" type="button" onClick={onOpenLicense}>License</button>}
        />
      </main>
    )
  }
  return (
    <DatabaseView
      databaseId={databaseId}
      eyebrow="ACBS EOD"
      lead="ACBS batch and end-of-day runs of this database, read as GSYSTEM: the batch list, the dates each batch ran, every step of a run, and today's EOD. Nothing in Oracle is changed."
      load={getAcbsStatus}
      onAskCopilot={onAskCopilot}
      onOpenDatabase={onOpenDatabase}
      onRefreshStatus={onRefreshStatus}
    >
      {(picture) => <AcbsWorkspace picture={picture} />}
    </DatabaseView>
  )
}

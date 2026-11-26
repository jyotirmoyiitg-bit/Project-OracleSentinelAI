import { useCallback, useEffect, useRef, useState } from 'react'
import { CalendarClock, CircleAlert, Database, KeyRound, LayoutDashboard, RefreshCw } from 'lucide-react'
import { ApiError, getDatabases, getLicense, installLicense } from './api'
import { LicenseBanner, LicensePanel, LicenseProvider, productLicensed, type LicenseInfo } from './license'
import { AcbsSidebar, type DatabaseView } from './components/AcbsSidebar'
import { StatePanel } from './components/StatePanel'
import { BatchListPage } from './pages/BatchListPage'
import { EodRunHistoryPage } from './pages/EodRunHistoryPage'
import { ConnectionPage } from './pages/ConnectionPage'
import { HomePage } from './pages/HomePage'
import { CurrentEodPage } from './pages/CurrentEodPage'
import { RegistrationPage } from './pages/RegistrationPage'
import { RunDatePage } from './pages/RunDatePage'
import type { RegisteredDatabase } from './types'

export type Route =
  | { page: 'home' }
  | { page: 'register' }
  | { page: 'license' }
  | { page: 'database'; id: string; view: DatabaseView; batch: string; runDate: string }

// The first names are kept so older links still open the right option.
const VIEW_PATHS: Record<string, DatabaseView> = {
  '': 'overview',
  'batch-history': 'batch-history', batches: 'batch-history',
  'run-date-history': 'run-date-history', 'run-dates': 'run-date-history',
  'eod-history': 'eod-history', eod: 'eod-history',
  'current-eod': 'current-eod',
}

export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  if (parts[0] === 'register') return { page: 'register' }
  if (parts[0] === 'license') return { page: 'license' }
  if (parts[0] === 'databases' && parts[1]) {
    const view = VIEW_PATHS[parts[2] ?? '']
    if (view) {
      let batch = ''
      let runDate = ''
      try {
        if (view === 'run-date-history' || view === 'eod-history' || view === 'current-eod') batch = parts[3] ? decodeURIComponent(parts[3]) : ''
        if (view === 'eod-history' && batch) runDate = parts[4] ? decodeURIComponent(parts[4]) : ''
      } catch {
        batch = ''
        runDate = ''
      }
      return { page: 'database', id: decodeURIComponent(parts[1]), view, batch, runDate }
    }
  }
  return { page: 'home' }
}

export function routeHash(route: Route): string {
  if (route.page === 'register') return '#/register'
  if (route.page === 'license') return '#/license'
  if (route.page === 'home') return '#/'
  const base = `#/databases/${encodeURIComponent(route.id)}`
  if (route.view === 'overview') return base
  if (route.view === 'run-date-history' && route.batch) return `${base}/run-date-history/${encodeURIComponent(route.batch)}`
  if (route.view === 'current-eod' && route.batch) return `${base}/current-eod/${encodeURIComponent(route.batch)}`
  if (route.view === 'eod-history' && route.batch) {
    const day = route.runDate ? `/${encodeURIComponent(route.runDate)}` : ''
    return `${base}/eod-history/${encodeURIComponent(route.batch)}${day}`
  }
  return `${base}/${route.view}`
}

interface HealthInfo {
  accounts: { monitor: string; acbs: string }
  synthetic: boolean
  error_log?: { roots: string[]; read_mb: number }
}

function AppHeader({ onHome, onLicense, onRefresh, refreshing, current, page }: {
  onHome: () => void; onLicense: () => void; onRefresh: () => void; refreshing: boolean; current?: string; page: Route['page']
}) {
  return (
    <header className="topbar">
      <button className="brand" onClick={onHome} aria-label="ACBS Sentinel databases">
        <span className="brand-mark"><CalendarClock size={19} strokeWidth={2.5} /></span>
        <span className="brand-name">acbs<span>sentinel</span></span>
        <span className="brand-separator" />
        <span className="product-name">EOD batches</span>
      </button>
      <nav className="topbar-nav" aria-label="Sections">
        <button className="nav-link" aria-label="Databases" title="Databases" aria-current={page === 'home' ? 'page' : undefined} onClick={onHome}><LayoutDashboard size={15} /><span className="nav-label">Databases</span></button>
        <button className="nav-link" aria-label="License" title="License" aria-current={page === 'license' ? 'page' : undefined} onClick={onLicense}><KeyRound size={15} /><span className="nav-label">License</span></button>
      </nav>
      <div className="topbar-actions">
        {current && <span className="topbar-target"><Database size={15} />{current}</span>}
        <button className={`icon-button refresh-button ${refreshing ? 'is-refreshing' : ''}`} onClick={onRefresh} aria-label="Refresh data" title="Refresh data">
          <RefreshCw size={15} />
        </button>
      </div>
    </header>
  )
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash))
  const [databases, setDatabases] = useState<RegisteredDatabase[] | null>(null)
  const [listError, setListError] = useState('')
  const [listLoading, setListLoading] = useState(true)
  const [listKey, setListKey] = useState(0)
  const [reloadKey, setReloadKey] = useState(0)
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [license, setLicense] = useState<LicenseInfo | null>(null)
  const [licenseError, setLicenseError] = useState('')
  const [licenseKey, setLicenseKey] = useState(0)
  const licensed = productLicensed(license)

  useEffect(() => {
    const controller = new AbortController()
    setLicenseError('')
    getLicense(controller.signal)
      .then((body) => { if (!controller.signal.aborted) setLicense(body) })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setLicenseError(reason instanceof ApiError ? reason.message : 'Could not read the license.')
      })
    return () => controller.abort()
  }, [licenseKey])

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    fetch('/api/v1/health').then((response) => response.ok ? response.json() : null).then((body: HealthInfo | null) => {
      if (body) setHealth(body)
    }).catch(() => undefined)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    // Without a license the list is refused; the License page is shown instead.
    if (!licensed) return () => controller.abort()
    setListLoading(true)
    setListError('')
    getDatabases(controller.signal)
      .then((response) => { if (!controller.signal.aborted) setDatabases(response.items) })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setListError(reason instanceof ApiError ? reason.message : 'Could not load registered databases.')
      })
      .finally(() => { if (!controller.signal.aborted) setListLoading(false) })
    return () => controller.abort()
  }, [listKey, licensed])

  const navigate = useCallback((next: Route) => {
    const hash = routeHash(next)
    if (window.location.hash !== hash) window.location.hash = hash
    setRoute(next)
  }, [])

  const monitorUser = health?.accounts.monitor || 'GSYSTEM'
  const acbsUser = health?.accounts.acbs || 'ACBSUSER'
  const selectedId = route.page === 'database' ? route.id : null
  const selected = databases?.find((database) => database.id === selectedId) ?? null
  const reloadList = () => setListKey((value) => value + 1)

  // An address can name a database registered after the list was read, in another tab for example: read the list once more.
  const reread = useRef('')
  useEffect(() => {
    if (selectedId && databases && !selected && !listLoading && reread.current !== selectedId) {
      reread.current = selectedId
      setListKey((value) => value + 1)
    }
  }, [databases, listLoading, selected, selectedId])
  const open = (id: string, view: DatabaseView, batch = '', runDate = '') => navigate({ page: 'database', id, view, batch, runDate })

  const install = async (key: string) => {
    const next = await installLicense(key)
    setLicense(next)
    return next
  }
  const header = (
    <AppHeader
      onHome={() => navigate({ page: 'home' })}
      onLicense={() => navigate({ page: 'license' })}
      onRefresh={() => { reloadList(); setReloadKey((value) => value + 1); setLicenseKey((value) => value + 1) }}
      refreshing={listLoading && licensed}
      current={selected?.display_name}
      page={route.page}
    />
  )
  if (!license && !licenseError) {
    return <div className="app">{header}<main className="page-shell detail-loading"><div className="loading-state" role="status"><span className="spinner" /> Checking the license…</div></main></div>
  }
  if (!licensed) {
    // Only the License page works until a key that includes ACBS Sentinel is installed.
    return <div className="app">{header}<LicensePanel license={license} appName="ACBS Sentinel" locked error={licenseError} install={install} /></div>
  }

  let content
  if (route.page === 'license') {
    content = <LicensePanel license={license} appName="ACBS Sentinel" locked={false} install={install} />
  } else if (route.page === 'register') {
    content = (
      <RegistrationPage
        monitorUser={monitorUser} acbsUser={acbsUser} onBack={() => navigate({ page: 'home' })}
        onRegistered={(database) => {
          setDatabases((current) => [...(current ?? []).filter((item) => item.id !== database.id), database])
          reloadList()
          open(database.id, 'overview')
        }}
      />
    )
  } else if (route.page === 'home') {
    content = (
      <HomePage
        databases={databases} monitorUser={monitorUser} acbsUser={acbsUser} synthetic={health?.synthetic ?? false}
        onOpen={(id) => open(id, 'overview')} onRegister={() => navigate({ page: 'register' })}
      />
    )
  } else if (!selected) {
    content = listLoading && !databases
      ? <main className="page-shell detail-loading"><div className="loading-state" role="status"><span className="spinner" /> Loading the database…</div></main>
      : <main className="page-shell"><StatePanel tone="error" title="Could not load database" message={listError || 'This database is not registered.'} icon={<CircleAlert size={23} />} action={<button className="button button-primary" onClick={() => navigate({ page: 'home' })}>All databases</button>} /></main>
  } else if (route.view === 'batch-history') {
    content = <BatchListPage key={selected.id} database={selected} acbsUser={acbsUser} reloadKey={reloadKey} onOpenRunDates={(batch) => open(selected.id, 'run-date-history', batch)} />
  } else if (route.view === 'run-date-history') {
    content = (
      <RunDatePage
        key={selected.id} database={selected} acbsUser={acbsUser} reloadKey={reloadKey} batch={route.batch}
        onChooseBatch={(batch) => open(selected.id, 'run-date-history', batch)}
        onOpenRun={(batch, runDate) => open(selected.id, 'eod-history', batch, runDate)}
      />
    )
  } else if (route.view === 'eod-history') {
    content = (
      <EodRunHistoryPage
        key={selected.id} database={selected} acbsUser={acbsUser} reloadKey={reloadKey} batch={route.batch} runDate={route.runDate}
        onChoose={(batch, runDate) => open(selected.id, 'eod-history', batch, runDate)}
        onOpenConnection={() => open(selected.id, 'overview')}
      />
    )
  } else if (route.view === 'current-eod') {
    content = (
      <CurrentEodPage
        key={selected.id} database={selected} acbsUser={acbsUser} reloadKey={reloadKey} batch={route.batch}
        onChooseBatch={(batch) => open(selected.id, 'current-eod', batch)}
        onOpenConnection={() => open(selected.id, 'overview')}
      />
    )
  } else {
    content = (
      <ConnectionPage
        key={selected.id} database={selected} monitorUser={monitorUser} acbsUser={acbsUser}
        errorLogRoots={health?.error_log?.roots ?? []} errorLogReadMb={health?.error_log?.read_mb ?? 10}
        onSaved={(database) => setDatabases((current) => (current ?? []).map((item) => (item.id === database.id ? database : item)))}
        onChanged={reloadList}
        onRemoved={() => { reloadList(); navigate({ page: 'home' }) }}
      />
    )
  }

  return (
    <LicenseProvider license={license}>
    <div className="app">
      {header}
      <LicenseBanner license={license} onOpen={() => navigate({ page: 'license' })} />
      <div className="database-workspace">
        <AcbsSidebar
          databases={databases}
          selectedId={selectedId}
          view={route.page === 'database' ? route.view : null}
          homeSelected={route.page === 'home'}
          loading={listLoading}
          error={listError}
          monitorUser={monitorUser}
          acbsUser={acbsUser}
          onHome={() => navigate({ page: 'home' })}
          onSelect={(id) => open(id, route.page === 'database' ? route.view : 'overview')}
          onOpen={(view) => { if (selectedId) open(selectedId, view) }}
          onRegister={() => navigate({ page: 'register' })}
          onRetry={reloadList}
        />
        <div className="workspace-content">{content}</div>
      </div>
    </div>
    </LicenseProvider>
  )
}

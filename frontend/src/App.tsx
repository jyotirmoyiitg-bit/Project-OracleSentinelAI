import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Clock3,
  Palette,
  Database,
  FileText,
  HardDrive,
  Layers3,
  MessageSquare,
  Pause,
  Play,
  RefreshCw,
  Server,
  Trash2,
  ShieldCheck,
  UserRound,
  ClipboardList,
  ScrollText,
  Settings,
  KeyRound,
  LayoutDashboard,
  Plus,
  X,
  Bot,
} from 'lucide-react'
import { ApiError, checkFleetStatus, deleteDatabase, getFleet, getFleetSummary, getLicense, getMetricHistory, getSession, getTarget, installLicense, logout, type AuthSession } from './api'
import { forgetReadings } from './readingCache'
import { applyLook, effectiveLook, LOOKS, isLook, lookLabel, rememberDefault, rememberedDefault, setStoredLook, storedLook, type Look } from './look'
import { LicenseBanner, LicensePanel, LicenseProvider, productLicensed, useFeature, type LicenseInfo } from './license'
import { formatBytes, formatDate, formatMetric, relativeTime } from './format'
import { HealthBadge } from './components/HealthBadge'
import { MetricCard } from './components/MetricCard'
import { NotificationBell } from './components/NotificationBell'
import { DatabaseSidebar } from './components/DatabaseSidebar'
import { DatabaseTabs, type DatabaseTab } from './components/DatabaseTabs'
import { AcbsPage } from './acbs/AcbsPage'
import { PasswordDialog } from './components/PasswordDialog'
import { StatePanel } from './components/StatePanel'
import { TablespaceTable } from './components/TablespaceTable'
import { TimelineChart } from './components/TimelineChart'
import { ALL_SERIES, seriesFor, seriesNoun } from './series'
import { CompliancePanel } from './components/CompliancePanel'
import { ForecastPanel } from './components/ForecastPanel'
import { EventsPage } from './EventsPage'
import { IncidentCenterPage } from './IncidentCenter'
import { DatabaseRegistrationPage } from './DatabaseRegistrationPage'
import { KnowledgePage } from './KnowledgePage'
import { CopilotPage } from './CopilotPage'
import { LoginPage } from './LoginPage'
import { OperationsPage } from './OperationsPage'
import { AdminPage } from './AdminPage'
import { AgentsPage } from './AgentsPage'
import { SnapshotPanel } from './components/SnapshotPanel'
import { InvestigationPanel } from './components/InvestigationPanel'
import { AuditPage } from './AuditPage'
import { GraphPage } from './GraphPage'
import { AlertPage } from './AlertPage'
import { MemoryPage } from './MemoryPage'
import { ParameterPage } from './ParameterPage'
import { SessionPage } from './SessionPage'
import { StoragePage } from './StoragePage'
import { WaitPage } from './WaitPage'
import type { FleetHealthSummary, FleetResponse, Observation, Target, TargetDetails } from './types'

const PAGE_SIZE = 25
const REFRESH_OPTIONS = [0, 15, 30, 60]
const TIME_RANGES = {
  '1h': { label: 'Last hour', milliseconds: 60 * 60 * 1000 },
  '24h': { label: 'Last 24 hours', milliseconds: 24 * 60 * 60 * 1000 },
  '7d': { label: 'Last 7 days', milliseconds: 7 * 24 * 60 * 60 * 1000 },
} as const

type TimeRange = keyof typeof TIME_RANGES

type Route =
  | { page: 'fleet' }
  | { page: 'register' }
  | { page: 'license' }
  | { page: 'database'; id: string }
  | { page: 'database-events'; id: string }
  | { page: 'incidents' }
  | { page: 'incident'; id: string }
  | { page: 'knowledge' }
  | { page: 'copilot' }
  | { page: 'copilot-database'; id: string }
  | { page: 'copilot-incident'; id: string }
  | { page: 'operations' }
  | { page: 'admin' }
  | { page: 'agents' }
  | { page: 'audit' }
  | { page: 'graph' }
  | { page: 'graph-database'; id: string }
  | { page: 'wait' }
  | { page: 'wait-database'; id: string }
  | { page: 'memory-database'; id: string }
  | { page: 'storage-database'; id: string }
  | { page: 'parameters-database'; id: string }
  | { page: 'alerts-database'; id: string }
  | { page: 'sessions-database'; id: string }
  | { page: 'acbs-database'; id: string }

type SectionPage = 'memory-database' | 'storage-database' | 'parameters-database' | 'alerts-database' | 'sessions-database'
const SECTION_TAB: Record<SectionPage, DatabaseTab> = {
  'memory-database': 'memory',
  'storage-database': 'storage',
  'parameters-database': 'parameters',
  'alerts-database': 'alerts',
  'sessions-database': 'sessions',
}

function isSection(page: string): page is SectionPage {
  return page in SECTION_TAB
}

/** The license feature each page needs. Pages without one come with Oracle Sentinel itself. */
const PAGE_FEATURE: Partial<Record<Route['page'], string>> = {
  incidents: 'incidents', incident: 'incidents', knowledge: 'knowledge',
  copilot: 'copilot', 'copilot-database': 'copilot', 'copilot-incident': 'copilot',
  operations: 'operations', agents: 'agents',
  graph: 'graphdb', 'graph-database': 'graphdb', wait: 'graphdb', 'wait-database': 'graphdb',
  'memory-database': 'graphdb', 'storage-database': 'graphdb', 'parameters-database': 'graphdb',
  'alerts-database': 'graphdb', 'sessions-database': 'graphdb',
}

function parseHash(hash: string): Route {
  if (hash === '#/register') return { page: 'register' }
  if (hash === '#/license') return { page: 'license' }
  let match = hash.match(/^#\/databases\/([^/]+)\/events$/)
  if (match) return { page: 'database-events', id: decodeURIComponent(match[1]) }
  match = hash.match(/^#\/databases\/([^/]+)$/)
  if (match) return { page: 'database', id: decodeURIComponent(match[1]) }
  match = hash.match(/^#\/incidents\/([^/]+)$/)
  if (match) return { page: 'incident', id: decodeURIComponent(match[1]) }
  if (hash.match(/^#\/incidents\/?$/)) return { page: 'incidents' }
  if (hash.match(/^#\/knowledge\/?$/)) return { page: 'knowledge' }
  match = hash.match(/^#\/copilot\/databases\/([^/]+)$/)
  if (match) return { page: 'copilot-database', id: decodeURIComponent(match[1]) }
  match = hash.match(/^#\/copilot\/incidents\/([^/]+)$/)
  if (match) return { page: 'copilot-incident', id: decodeURIComponent(match[1]) }
  if (hash.match(/^#\/copilot\/?$/)) return { page: 'copilot' }
  if (hash.match(/^#\/operations\/?$/)) return { page: 'operations' }
  if (hash.match(/^#\/admin\/?$/)) return { page: 'admin' }
  if (hash.match(/^#\/agents\/?$/)) return { page: 'agents' }
  if (hash.match(/^#\/audit\/?$/)) return { page: 'audit' }
  match = hash.match(/^#\/graph\/databases\/([^/]+)$/)
  if (match) return { page: 'graph-database', id: decodeURIComponent(match[1]) }
  if (hash.match(/^#\/graph\/?$/)) return { page: 'graph' }
  match = hash.match(/^#\/wait\/databases\/([^/]+)$/)
  if (match) return { page: 'wait-database', id: decodeURIComponent(match[1]) }
  if (hash.match(/^#\/wait\/?$/)) return { page: 'wait' }
  // The four sections added beside GraphDB and WaitDB are always opened on one database.
  match = hash.match(/^#\/(memory|storage|parameters|alerts|sessions)\/databases\/([^/]+)$/)
  if (match) return { page: `${match[1]}-database` as SectionPage, id: decodeURIComponent(match[2]) }
  // Phase 31: ACBS EOD, on a database that hosts ACBS.
  match = hash.match(/^#\/acbs\/databases\/([^/]+)$/)
  if (match) return { page: 'acbs-database', id: decodeURIComponent(match[1]) }
  return { page: 'fleet' }
}

function usePageNavigation() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))
  useEffect(() => {
    const update = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', update)
    if (!window.location.hash) window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/`)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  const navigate = useCallback((hash: string) => {
    window.location.hash = hash
    setRoute(parseHash(hash))
  }, [])
  return {
    route,
    navigateHome: () => navigate('#/'),
    navigateToDatabase: (id: string) => navigate(`#/databases/${encodeURIComponent(id)}`),
    navigateToDatabaseEvents: (id: string) => navigate(`#/databases/${encodeURIComponent(id)}/events`),
    navigateToIncidents: () => navigate('#/incidents'),
    navigateToIncident: (id: string) => navigate(`#/incidents/${encodeURIComponent(id)}`),
    navigateToRegistration: () => navigate('#/register'),
    navigateToKnowledge: () => navigate('#/knowledge'),
    navigateToCopilot: () => navigate('#/copilot'),
    navigateToDatabaseCopilot: (id: string) => navigate(`#/copilot/databases/${encodeURIComponent(id)}`),
    navigateToIncidentCopilot: (id: string) => navigate(`#/copilot/incidents/${encodeURIComponent(id)}`),
    navigateToOperations: () => navigate('#/operations'),
    navigateToAdmin: () => navigate('#/admin'),
    navigateToAgents: () => navigate('#/agents'),
    navigateToAudit: () => navigate('#/audit'),
    navigateToLicense: () => navigate('#/license'),
    navigateToGraph: () => navigate('#/graph'),
    navigateToGraphDatabase: (id: string) => navigate(`#/graph/databases/${encodeURIComponent(id)}`),
    navigateToWait: () => navigate('#/wait'),
    navigateToWaitDatabase: (id: string) => navigate(`#/wait/databases/${encodeURIComponent(id)}`),
    navigateToSection: (section: 'memory' | 'storage' | 'parameters' | 'alerts' | 'sessions', id: string) => (
      navigate(`#/${section}/databases/${encodeURIComponent(id)}`)
    ),
    navigateToAcbs: (id: string) => navigate(`#/acbs/databases/${encodeURIComponent(id)}`),
  }
}

function useRefreshPreference() {
  const [seconds, setSeconds] = useState(() => {
    const saved = window.localStorage.getItem('oracle-sentinel-refresh')
    return saved !== null && REFRESH_OPTIONS.includes(Number(saved)) ? Number(saved) : 30
  })
  const update = (value: number) => {
    setSeconds(value)
    window.localStorage.setItem('oracle-sentinel-refresh', String(value))
  }
  return [seconds, update] as const
}

function roleLabel(role: string | undefined): string {
  if (role === 'admin' || role === 'platform_admin') return role === 'platform_admin' ? 'Platform admin' : 'Admin'
  if (role === 'dba') return 'DBA'
  if (role === 'auditor' || role === 'security_auditor') return role === 'security_auditor' ? 'Security auditor' : 'Auditor'
  if (role === 'viewer') return 'Viewer'
  if (role === 'operator') return 'Operator'
  return role ?? ''
}

function canReadProposals(role: string | undefined): boolean {
  return role === 'operator' || role === 'dba' || role === 'admin' || role === 'platform_admin' || role === 'auditor' || role === 'security_auditor'
}

function canReadAudit(role: string | undefined): boolean {
  return role === 'admin' || role === 'platform_admin' || role === 'auditor' || role === 'security_auditor'
}

function canAdminister(role: string | undefined): boolean {
  return role === 'admin' || role === 'platform_admin'
}

function AppHeader({
  currentPage,
  onHome,
  onOpenIncidents,
  onOpenKnowledge,
  onOpenCopilot,
  onOpenOperations,
  onOpenAdmin,
  onOpenAgents,
  onOpenAudit,
  onOpenLicense,
  showOperations,
  showAdmin,
  showAudit,
  onOpenIncident,
  notificationRefreshKey,
  refreshSeconds,
  onRefreshChange,
  onManualRefresh,
  refreshing,
  detailTitle,
  principal,
  role,
  onSignOut,
  onChangePassword,
  lookChoice,
  portalLook,
  onLookChange,
}: {
  currentPage: Route['page']
  onHome: () => void
  onOpenIncidents: () => void
  onOpenKnowledge: () => void
  onOpenCopilot: () => void
  onOpenOperations: () => void
  onOpenAdmin: () => void
  onOpenAgents: () => void
  onOpenAudit: () => void
  onOpenLicense: () => void
  showOperations: boolean
  showAdmin: boolean
  showAudit: boolean
  onOpenIncident: (id: string) => void
  notificationRefreshKey: number
  refreshSeconds: number
  onRefreshChange: (seconds: number) => void
  onManualRefresh: () => void
  refreshing: boolean
  detailTitle?: string
  principal?: string
  role?: string
  onSignOut?: () => void
  onChangePassword?: () => void
  lookChoice: Look | null
  portalLook: Look
  onLookChange: (look: Look | null) => void
}) {
  const incidents = useFeature('incidents')
  const copilot = useFeature('copilot')
  const knowledge = useFeature('knowledge')
  const agents = useFeature('agents')
  const operations = useFeature('operations')
  return (
    <header className="topbar">
      <button className="brand" onClick={onHome} aria-label="Oracle Sentinel fleet overview">
        <span className="brand-mark"><Activity size={19} strokeWidth={2.5} /></span>
        <span className="brand-name">oracle<span>sentinel</span></span>
        <span className="brand-separator" />
        <span className="product-name">Fleet health</span>
      </button>
      <nav className="topbar-nav" aria-label="Sections">
        <button className="nav-link" aria-label="Fleet" title="Fleet" aria-current={currentPage === 'fleet' ? 'page' : undefined} onClick={onHome}><LayoutDashboard size={15} /><span className="nav-label">Fleet</span></button>
        {incidents && <button className="nav-link" aria-label="Incidents" title="Incidents" aria-current={currentPage === 'incidents' || currentPage === 'incident' ? 'page' : undefined} onClick={onOpenIncidents}><ShieldCheck size={15} /><span className="nav-label">Incidents</span></button>}
        {copilot && <button className="nav-link" aria-label="Copilot" title="Copilot" aria-current={currentPage === 'copilot' || currentPage === 'copilot-database' || currentPage === 'copilot-incident' ? 'page' : undefined} onClick={onOpenCopilot}><MessageSquare size={15} /><span className="nav-label">Copilot</span></button>}
        {knowledge && <button className="nav-link" aria-label="Knowledge" title="Knowledge" aria-current={currentPage === 'knowledge' ? 'page' : undefined} onClick={onOpenKnowledge}><BookOpen size={15} /><span className="nav-label">Knowledge</span></button>}
        {agents && <button className="nav-link" aria-label="Agents" title="Agents" aria-current={currentPage === 'agents' ? 'page' : undefined} onClick={onOpenAgents}><Bot size={15} /><span className="nav-label">Agents</span></button>}
        <span className="nav-divider" aria-hidden="true" />
        {showOperations && operations && <button className="nav-link" aria-label="Proposals" title="Proposals" aria-current={currentPage === 'operations' ? 'page' : undefined} onClick={onOpenOperations}><ClipboardList size={15} /><span className="nav-label">Proposals</span></button>}
        {showAudit && <button className="nav-link" aria-label="Audit" title="Audit" aria-current={currentPage === 'audit' ? 'page' : undefined} onClick={onOpenAudit}><ScrollText size={15} /><span className="nav-label">Audit</span></button>}
        {showAdmin && <button className="nav-link" aria-label="Admin" title="Admin" aria-current={currentPage === 'admin' ? 'page' : undefined} onClick={onOpenAdmin}><Settings size={15} /><span className="nav-label">Admin</span></button>}
        <button className="nav-link" aria-label="License" title="License" aria-current={currentPage === 'license' ? 'page' : undefined} onClick={onOpenLicense}><KeyRound size={15} /><span className="nav-label">License</span></button>
      </nav>
      <div className="topbar-actions">
        {incidents && <NotificationBell onOpenIncident={onOpenIncident} refreshSeconds={refreshSeconds} refreshKey={notificationRefreshKey} />}
        {detailTitle && <span className="topbar-target"><Database size={15} />{detailTitle}</span>}
        <label className="refresh-select">
          <Clock3 size={15} aria-hidden="true" />
          <span className="sr-only">Auto refresh interval</span>
          <select value={refreshSeconds} onChange={(event) => onRefreshChange(Number(event.target.value))} aria-label="Auto refresh interval">
            <option value={0}>Refresh off</option>
            <option value={15}>Every 15 sec</option>
            <option value={30}>Every 30 sec</option>
            <option value={60}>Every minute</option>
          </select>
          <ChevronDown size={13} aria-hidden="true" />
        </label>
        <label className="refresh-select look-select" title="Portal look for this browser">
          <Palette size={15} aria-hidden="true" />
          <select value={lookChoice ?? 'default'} onChange={(event) => onLookChange(isLook(event.target.value) ? event.target.value : null)} aria-label="Portal look">
            <option value="default">Default ({lookLabel(portalLook)})</option>
            {LOOKS.map((look) => <option key={look.id} value={look.id}>{look.label}</option>)}
          </select>
          <ChevronDown size={13} aria-hidden="true" />
        </label>
        <button className={`icon-button refresh-button ${refreshing ? 'is-refreshing' : ''}`} onClick={onManualRefresh} aria-label="Refresh data" title="Refresh data">
          <RefreshCw size={17} />
        </button>
        {principal ? (
          <span className="signed-in" role="status" aria-label={`Signed in as ${principal}${roleLabel(role) ? `, ${roleLabel(role)}` : ''}`}>
            <span className="signed-in-face" aria-hidden="true"><UserRound size={16} strokeWidth={2.25} /></span>
            <span className="signed-in-identity">
              <strong>{principal}</strong>
              {roleLabel(role) && <small>{roleLabel(role)}</small>}
            </span>
            {onChangePassword && <button className="icon-button" type="button" aria-label="Change password" title="Change password" onClick={onChangePassword}><KeyRound size={15} /></button>}
            <button className="nav-link" type="button" onClick={onSignOut}>Sign out</button>
          </span>
        ) : <span className="user-avatar" aria-label="Oracle Sentinel monitoring">OS</span>}
      </div>
    </header>
  )
}

function canManageFleet(role: string | undefined): boolean {
  return role === 'admin' || role === 'platform_admin' || role === 'dba'
}

function FleetPage({
  onOpenTarget,
  onOpenIncidents,
  refreshSeconds,
  onRefreshStatus,
  role,
  onChanged,
  onRegister,
}: {
  onOpenTarget: (target: Target) => void
  onOpenIncidents: () => void
  refreshSeconds: number
  onRefreshStatus: (refreshing: boolean, callback: () => void) => void
  role?: string
  onChanged: () => void
  onRegister: () => void
}) {
  const [fleet, setFleet] = useState<FleetResponse | null>(null)
  const [summary, setSummary] = useState<FleetHealthSummary | null>(null)
  const [summaryError, setSummaryError] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [environment, setEnvironment] = useState('')
  const [health, setHealth] = useState('')
  const [page, setPage] = useState(1)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [checkNote, setCheckNote] = useState('')
  const inFlight = useRef(false)
  const manageFleet = canManageFleet(role)
  const query = useMemo(() => ({ page, pageSize: PAGE_SIZE, environment, healthStatus: health }), [page, environment, health])

  const refresh = useCallback(async (initial = false) => {
    if (inFlight.current) return
    inFlight.current = true
    if (initial) setLoading(true)
    setError('')
    setSummaryError('')
    const controller = new AbortController()
    try {
      const [result, overview] = await Promise.allSettled([
        getFleet(query, controller.signal), getFleetSummary(controller.signal),
      ])
      if (overview.status === 'fulfilled') setSummary(overview.value)
      else setSummaryError(overview.reason instanceof ApiError ? overview.reason.message : 'Could not load fleet health summary.')
      if (result.status === 'rejected') throw result.reason
      setFleet(result.value)
      setLastUpdated(new Date().toISOString())
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setError(reason instanceof ApiError ? reason.message : 'Unexpected error while loading databases.')
    } finally {
      inFlight.current = false
      setLoading(false)
    }
  }, [query])

  useEffect(() => {
    void refresh(true)
  }, [refresh])
  useEffect(() => {
    onRefreshStatus(loading, () => { void refresh(false) })
  }, [loading, onRefreshStatus, refresh])
  useEffect(() => {
    if (refreshSeconds === 0) return
    const timer = window.setInterval(() => { void refresh(false) }, refreshSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [refresh, refreshSeconds])

  const items = fleet?.items ?? []
  const pageCount = Math.max(1, Math.ceil((fleet?.total ?? 0) / PAGE_SIZE))
  const attentionCount = summary ? summary.warning + summary.critical + summary.offline : 0

  function changeEnvironment(value: string) {
    setEnvironment(value)
    setPage(1)
  }
  function changeHealth(value: string) {
    setHealth(value)
    setPage(1)
  }

  async function checkFleet() {
    setChecking(true)
    setCheckNote('')
    setError('')
    try {
      const result = await checkFleetStatus()
      const count = result.checked
      setCheckNote(count === 1 ? 'Checked 1 database.' : `Checked ${count} databases.`)
      onChanged()
      await refresh(false)
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setError(reason instanceof ApiError ? reason.message : 'Could not check fleet status.')
    } finally {
      setChecking(false)
    }
  }

  async function removeTarget(target: Target) {
    const confirmed = window.confirm(
      `Remove ${target.display_name} from the fleet? This deregisters the database. Oracle is not changed.`,
    )
    if (!confirmed) return
    setError('')
    try {
      await deleteDatabase(target.id)
      forgetReadings(target.id)
      onChanged()
      await refresh(false)
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setError(reason instanceof ApiError ? reason.message : 'Could not remove the database.')
    }
  }

  return (
    <main className="page-shell">
      <section className="page-heading">
        <div>
          <div className="eyebrow"><span className="live-dot" /> LIVE MONITORING</div>
          <h1>Database fleet</h1>
          <p>Health and telemetry across your Oracle estate.</p>
        </div>
        <div className="heading-meta">
          {manageFleet && (
            <div className="heading-buttons">
              <button type="button" className="button button-secondary heading-action" onClick={onRegister}>
                <Plus size={14} /> Add database
              </button>
              <button type="button" className="button button-primary heading-action" disabled={checking} onClick={() => { void checkFleet() }}>
                <RefreshCw size={14} /> {checking ? 'Checking fleet…' : 'Check fleet status'}
              </button>
            </div>
          )}
          <span className="updated-note"><RefreshCw size={13} /> {lastUpdated ? `Updated ${relativeTime(lastUpdated)}` : 'Waiting for data'}</span>
          <span className={`auto-state ${refreshSeconds ? 'auto-on' : ''}`}>{refreshSeconds ? <Play size={11} fill="currentColor" /> : <Pause size={11} fill="currentColor" />}{refreshSeconds ? `Auto · ${refreshSeconds}s` : 'Auto refresh off'}</span>
        </div>
      </section>

      <section className="metric-grid" aria-label="Fleet summary">
        <MetricCard label="Registered databases" value={!summaryError ? summary?.total ?? '—' : '—'} detail="Across all environments" icon={<Database size={18} />} />
        <MetricCard label="Healthy databases" value={!summaryError ? summary?.healthy ?? '—' : '—'} detail="Entire registered fleet" icon={<CheckCircle2 size={18} />} tone="good" />
        <MetricCard label="Needs attention" value={summary && !summaryError ? attentionCount : '—'} detail="Warning, critical or down" icon={<CircleAlert size={18} />} tone={attentionCount ? 'warning' : 'default'} />
        <div
          className="metric-card-link"
          role="link"
          tabIndex={0}
          onClick={onOpenIncidents}
          onKeyDown={(event) => { if (event.key === 'Enter') onOpenIncidents() }}
        >
          <MetricCard label="Critical incidents" value="View incidents" detail="Open the incident center" icon={<ShieldCheck size={18} />} />
        </div>
      </section>
      {summaryError && <div className="inline-error" role="alert">Fleet summary unavailable: {summaryError}</div>}
      {summary && !summaryError && (
        <section className="fleet-health-breakdown" aria-label="Fleet health breakdown">
          <span>Healthy <strong>{summary.healthy}</strong></span>
          <span>Warning <strong>{summary.warning}</strong></span>
          <span>Critical <strong>{summary.critical}</strong></span>
          <span>Down <strong>{summary.offline}</strong></span>
          <span>Unknown / stale <strong>{summary.unknown}</strong></span>
          <span>Disabled <strong>{summary.disabled}</strong></span>
        </section>
      )}
      {summary && !summary.scheduler_enabled && <p className="monitoring-warning">Automatic monitoring is off, so status is not being collected. An administrator can turn the scheduler on in Admin, Collection.</p>}
      {checkNote && <p className="fleet-check-note" role="status">{checkNote} Status is refreshed from the monitoring account.</p>}

      <section className="panel fleet-panel" aria-labelledby="fleet-table-title">
        <div className="panel-heading fleet-panel-heading">
          <div>
            <h2 id="fleet-table-title">All databases <span className="count-pill">{fleet?.total ?? '—'}</span></h2>
            <p>Current status from the latest collected telemetry</p>
          </div>
          <div className="filters">
            <label className="filter-control">
              <span className="sr-only">Filter by environment</span>
              <select aria-label="Filter by environment" value={environment} onChange={(event) => changeEnvironment(event.target.value)}>
                <option value="">All environments</option>
                {(fleet?.environments ?? []).map((item) => <option value={item} key={item}>{item}</option>)}
              </select>
              <ChevronDown size={14} aria-hidden="true" />
            </label>
            <label className="filter-control">
              <span className="sr-only">Filter by health status</span>
              <select aria-label="Filter by health status" value={health} onChange={(event) => changeHealth(event.target.value)}>
                <option value="">All health states</option>
                <option value="healthy">Healthy</option>
                <option value="warning">Warning</option>
                <option value="critical">Critical</option>
                <option value="unknown">Unknown</option>
                <option value="offline">Offline</option>
                <option value="disabled">Disabled</option>
              </select>
              <ChevronDown size={14} aria-hidden="true" />
            </label>
            {(environment || health) && (
              <button className="clear-filters" onClick={() => { changeEnvironment(''); changeHealth('') }}>
                <X size={13} /> Clear
              </button>
            )}
          </div>
        </div>
        {error ? (
          <StatePanel
            tone="error"
            title="Could not load fleet data"
            message={error}
            icon={<CircleAlert size={23} />}
            action={<button className="button button-primary" onClick={() => { void refresh(false) }}><RefreshCw size={15} /> Try again</button>}
          />
        ) : loading && !fleet ? (
          <div className="loading-state" role="status"><span className="spinner" /> Loading registered databases…</div>
        ) : items.length === 0 ? (
          <StatePanel
            title={environment || health ? 'No databases match these filters' : 'No databases registered'}
            message={environment || health ? 'Try another environment or health status.' : manageFleet ? 'Use Add database to register a TNS database alias.' : 'Ask a DBA or an administrator to register a database.'}
            icon={<Database size={24} />}
            action={(environment || health) ? <button className="button button-secondary" onClick={() => { changeEnvironment(''); changeHealth('') }}>Clear filters</button> : undefined}
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table fleet-table">
                <thead>
                  <tr>
                    <th scope="col">Database</th>
                    <th scope="col">Environment</th>
                    <th scope="col">Health status</th>
                    <th scope="col">Last seen</th>
                    <th scope="col">Critical incidents</th>
                    {manageFleet && <th scope="col">Registry</th>}
                    <th scope="col"><span className="sr-only">Details</span></th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((target) => (
                    <tr key={target.id} className="fleet-row" onClick={() => onOpenTarget(target)}>
                      <td>
                        <button className="database-link" onClick={(event) => { event.stopPropagation(); onOpenTarget(target) }}>
                          <span className="database-icon"><Database size={16} /></span>
                          <span><strong>{target.display_name}</strong><small>{target.tns_alias || target.engine || 'Oracle database'}</small></span>
                        </button>
                      </td>
                      <td><span className={`environment-tag env-${target.environment.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}>{target.environment || 'Unspecified'}</span></td>
                      <td><HealthBadge status={target.enabled ? target.last_health_status : 'disabled'} /></td>
                      <td><span className="last-seen">{relativeTime(target.last_seen)}</span>{target.last_seen && <small className="timestamp-sub">{formatDate(target.last_seen)}</small>}</td>
                      <td>{target.critical_incident_count == null ? <span className="unavailable-tag" title="The incident count was not returned">Not available</span> : <span className="incident-count">{target.critical_incident_count}</span>}</td>
                      {manageFleet && (
                        <td>
                          <button
                            type="button"
                            className="row-remove"
                            aria-label={`Remove ${target.display_name} from the fleet`}
                            onClick={(event) => { event.stopPropagation(); void removeTarget(target) }}
                          >
                            <Trash2 size={13} /> Remove
                          </button>
                        </td>
                      )}
                      <td><button className="row-action" aria-label={`View ${target.display_name} details`} onClick={(event) => { event.stopPropagation(); onOpenTarget(target) }}><ArrowRight size={17} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="table-footer">
              <span>Showing <strong>{(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, fleet?.total ?? 0)}</strong> of <strong>{fleet?.total ?? 0}</strong> databases</span>
              <div className="pagination">
                <button aria-label="Previous page" className="page-button" disabled={page <= 1} onClick={() => setPage((current) => Math.max(1, current - 1))}><ArrowLeft size={15} /> Previous</button>
                <span>Page {page} of {pageCount}</span>
                <button aria-label="Next page" className="page-button" disabled={page >= pageCount} onClick={() => setPage((current) => Math.min(pageCount, current + 1))}>Next <ArrowRight size={15} /></button>
              </div>
            </div>
          </>
        )}
      </section>
      <footer className="page-footer"><span>Oracle Sentinel</span><span>Monitoring without guesswork.</span></footer>
    </main>
  )
}

function latestForMetric(observations: Observation[], metric: string): Observation | undefined {
  return [...observations].filter((item) => item.metric_name === metric).sort((a, b) => b.timestamp.localeCompare(a.timestamp))[0]
}

function readableMetricName(metric: string): string {
  return metric.split('.').slice(-2).join(' ').replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function FraGauge({ detail }: { detail: TargetDetails }) {
  const percentage = detail.fra.used_pct
  const clamped = percentage == null ? 0 : Math.min(100, Math.max(0, percentage))
  return (
    <div className="fra-layout">
      <div className={`fra-gauge ${percentage != null && percentage >= 90 ? 'fra-high' : percentage != null && percentage >= 75 ? 'fra-mid' : ''}`} style={{ '--gauge-value': `${clamped}%` } as CSSProperties} role="img" aria-label={percentage == null ? 'Recovery area usage unavailable' : `Recovery area ${percentage.toFixed(1)} percent used`}>
        <div className="fra-gauge-inner"><strong>{percentage == null ? '—' : `${percentage.toFixed(0)}%`}</strong><span>used</span></div>
      </div>
      <div className="fra-stats">
        <div><span>Used space</span><strong>{formatBytes(detail.fra.used_bytes)}</strong></div>
        <div><span>Total capacity</span><strong>{formatBytes(detail.fra.size_bytes)}</strong></div>
        <div><span>Free space</span><strong>{detail.fra.size_bytes != null && detail.fra.used_bytes != null ? formatBytes(Math.max(0, detail.fra.size_bytes - detail.fra.used_bytes)) : 'Unavailable'}</strong></div>
      </div>
    </div>
  )
}

function DetailPage({
  targetId,
  onBack,
  onOpenEvents,
  onAskCopilot,
  onRefreshStatus,
}: {
  targetId: string
  onBack: () => void
  onOpenEvents: (id: string) => void
  onAskCopilot: (id: string) => void
  onRefreshStatus: (refreshing: boolean, callback: () => void) => void
}) {
  const [detail, setDetail] = useState<TargetDetails | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [timeRange, setTimeRange] = useState<TimeRange>('24h')
  const [selectedMetric, setSelectedMetric] = useState('storage.tablespace.used_pct')
  // '' follows the fullest series, such as the fullest tablespace, until a person picks one.
  const [selectedSeries, setSelectedSeries] = useState('')
  const [history, setHistory] = useState<Observation[]>([])
  const [historyError, setHistoryError] = useState('')
  const [historyLoading, setHistoryLoading] = useState(false)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)
  const [phase4RefreshKey, setPhase4RefreshKey] = useState(0)
  const inFlight = useRef(false)
  const agentsOn = useFeature("agents")
  const complianceOn = useFeature("compliance")

  const refresh = useCallback(async (initial = false) => {
    if (inFlight.current) return
    inFlight.current = true
    if (initial) setLoading(true)
    setError('')
    try {
      const result = await getTarget(targetId)
      setDetail(result)
      setPhase4RefreshKey((value) => value + 1)
      setLastUpdated(new Date().toISOString())
      const availableMetrics = [...new Set(result.latest_observations.filter((item) => item.value != null).map((item) => item.metric_name))]
      if (availableMetrics.length && !availableMetrics.includes(selectedMetric)) setSelectedMetric(availableMetrics[0])
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unexpected error while loading database details.')
    } finally {
      inFlight.current = false
      setLoading(false)
    }
  }, [targetId, selectedMetric])

  useEffect(() => {
    void refresh(true)
  }, [refresh])
  useEffect(() => {
    onRefreshStatus(loading, () => { void refresh(false) })
  }, [loading, onRefreshStatus, refresh])

  const metricSeries = useMemo(
    () => (detail ? seriesFor(detail.latest_observations, selectedMetric) : []),
    [detail, selectedMetric],
  )
  const activeSeries = selectedSeries === ALL_SERIES || metricSeries.some((item) => item.key === selectedSeries)
    ? selectedSeries
    : metricSeries[0]?.key ?? ''

  useEffect(() => {
    if (!detail) return
    let active = true
    setHistoryLoading(true)
    setHistoryError('')
    const range = TIME_RANGES[timeRange]
    const end = new Date()
    const start = new Date(end.getTime() - range.milliseconds)
    const labels = activeSeries && activeSeries !== ALL_SERIES ? JSON.parse(activeSeries) as Record<string, string> : {}
    getMetricHistory(targetId, selectedMetric, start, end, labels)
      .then((result) => { if (active) setHistory(result) })
      .catch((reason: unknown) => {
        if (active) {
          setHistory([])
          setHistoryError(reason instanceof ApiError ? reason.message : 'Could not load metric history.')
        }
      })
      .finally(() => { if (active) setHistoryLoading(false) })
    return () => { active = false }
  }, [targetId, selectedMetric, activeSeries, timeRange, detail])

  useEffect(() => {
    onRefreshStatus(loading || historyLoading, () => { void refresh(false) })
  }, [historyLoading, loading, onRefreshStatus, refresh])

  if (loading && !detail) {
    return <main className="page-shell detail-loading"><div className="loading-state" role="status"><span className="spinner" /> Loading database details…</div></main>
  }
  if (error && !detail) {
    return (
      <main className="page-shell">
        <button className="back-link" onClick={onBack}><ArrowLeft size={16} /> Back to fleet</button>
        <StatePanel tone="error" title="Could not load database" message={error} icon={<CircleAlert size={23} />} action={<button className="button button-primary" onClick={() => { void refresh(false) }}><RefreshCw size={15} /> Try again</button>} />
      </main>
    )
  }
  if (!detail) return null

  const numericMetrics = [...new Map(detail.latest_observations.filter((item) => item.value != null).map((item) => [item.metric_name, item])).values()]
  // The card shows the fullest tablespace, not whichever row happened to come first.
  const tablespaceSeries = seriesFor(detail.latest_observations, 'storage.tablespace.used_pct')
  const fullestTablespace = tablespaceSeries[0]
  const storageMetric = fullestTablespace?.observation ?? latestForMetric(detail.latest_observations, 'storage.tablespace.used_pct')
  const storageDetail = storageMetric
    ? fullestTablespace && tablespaceSeries.length > 1
      ? `${fullestTablespace.name}, the fullest of ${tablespaceSeries.length} · Updated ${relativeTime(storageMetric.timestamp)}`
      : fullestTablespace
        ? `${fullestTablespace.name} · Updated ${relativeTime(storageMetric.timestamp)}`
        : `Updated ${relativeTime(storageMetric.timestamp)}`
    : 'No current measurement'
  const seen = detail.last_seen
  const chartUnit = latestForMetric(detail.latest_observations, selectedMetric)?.unit ?? history.find((item) => item.unit)?.unit ?? null
  const chartSeries = metricSeries.find((item) => item.key === activeSeries)
  const chartLabel = chartSeries ? `${readableMetricName(selectedMetric)} · ${chartSeries.name}` : readableMetricName(selectedMetric)
  const archiveErrors = detail.archive.destinations.filter((item) => item.quality.toLowerCase() === 'error' || (item.value_str ?? '').toLowerCase().includes('error'))
  const status = detail.last_health_status.toLowerCase()
  const staleTelemetry = detail.monitoring_status.toLowerCase().includes('stale')
    || detail.latest_observations.some((item) => item.quality.toLowerCase() === 'stale')
  const telemetryNotice = status === 'offline'
    ? 'This database is offline. Telemetry may be unavailable until connectivity is restored.'
    : status === 'unknown' || staleTelemetry
      ? 'Telemetry is stale or insufficient to confirm health. This database is not being reported as healthy.'
      : ''

  return (
    <main className="page-shell detail-shell">
      <button className="back-link" onClick={onBack}><ArrowLeft size={16} /> Fleet overview</button>
      <section className="detail-heading">
        <div className="detail-title">
          <span className="detail-database-icon"><Database size={23} /></span>
          <div>
            <div className="eyebrow">DATABASE OVERVIEW <span className="eyebrow-dot">/</span> {detail.environment.toUpperCase() || 'ENVIRONMENT UNSPECIFIED'}</div>
            <h1>{detail.display_name}</h1>
            <div className="detail-subtitle"><span>{detail.tns_alias || 'TNS alias unavailable'}</span><span className="bullet">·</span><span>{detail.engine || 'Oracle engine details unavailable'}</span></div>
          </div>
        </div>
        <div className="detail-status">
          <HealthBadge status={detail.last_health_status} />
          <span className="updated-note">Last seen {relativeTime(seen)}</span>
          <button className="button button-secondary events-link" onClick={() => onOpenEvents(targetId)}><FileText size={14} /> Logs &amp; events</button>
          <button className="button button-secondary" type="button" onClick={() => onAskCopilot(targetId)}><MessageSquare size={14} /> Ask copilot</button>
        </div>
      </section>

      {error && <div className="inline-error" role="alert"><CircleAlert size={16} /> Details could not be refreshed: {error}<button onClick={() => { void refresh(false) }}>Retry</button></div>}
      {telemetryNotice && <div className={`telemetry-notice ${status === 'offline' ? 'telemetry-offline' : ''}`} role="status"><CircleAlert size={16} /><span><strong>{status === 'offline' ? 'Target offline' : 'Telemetry status requires attention'}</strong>{telemetryNotice}</span></div>}

      <section className="metric-grid detail-metric-grid" aria-label="Latest measurements">
        <MetricCard label="Health status" value={detail.last_health_status.replaceAll('_', ' ')} detail={`Monitoring ${detail.monitoring_status || 'status unavailable'}`} icon={<Activity size={18} />} tone={detail.last_health_status === 'healthy' ? 'good' : 'warning'} />
        <MetricCard label="Tablespace usage" value={storageMetric ? formatMetric(storageMetric.value, storageMetric.unit) : 'Unavailable'} detail={storageDetail} icon={<Layers3 size={18} />} tone={storageMetric?.value != null && storageMetric.value >= 85 ? 'warning' : 'default'} />
        <MetricCard label="Compliance checks" value={detail.compliance.pass + detail.compliance.fail + detail.compliance.unknown} detail={`${detail.compliance.pass} pass · ${detail.compliance.fail} fail · ${detail.compliance.unknown} unknown`} icon={<ShieldCheck size={18} />} tone={detail.compliance.fail ? 'warning' : 'default'} />
        <MetricCard label="Critical incidents" value={detail.critical_incident_count ?? '—'} detail={detail.critical_incident_count == null ? 'The incident count was not returned' : 'Open critical incidents'} icon={<CircleAlert size={18} />} tone="default" />
      </section>

      {agentsOn && <SnapshotPanel targetId={detail.id} />}
      {agentsOn && <InvestigationPanel targetId={detail.id} />}

      <section className="panel tablespace-panel">
        <div className="panel-heading">
          <div><h2><Layers3 size={18} /> Tablespaces</h2><p>Usage and storage configuration by tablespace</p></div>
          <span className="count-pill">{detail.tablespaces.length}</span>
        </div>
        <TablespaceTable tablespaces={detail.tablespaces} />
      </section>

      <div className="detail-grid">
        <section className="panel history-panel">
          <div className="panel-heading detail-panel-heading">
            <div><h2><Activity size={18} /> Metric timeline</h2><p>{chartLabel} · chronological observations</p></div>
            <div className="chart-controls">
              {numericMetrics.length > 0 && (
                <label className="chart-select">
                  <span className="sr-only">Timeline metric</span>
                  <select value={selectedMetric} onChange={(event) => { setSelectedMetric(event.target.value); setSelectedSeries('') }} aria-label="Timeline metric">
                    {[...new Set(numericMetrics.map((item) => item.metric_name))].map((metric) => <option key={metric} value={metric}>{readableMetricName(metric)}</option>)}
                  </select><ChevronDown size={13} aria-hidden="true" />
                </label>
              )}
              {metricSeries.length > 1 && (
                <label className="chart-select">
                  <span className="sr-only">Timeline series</span>
                  <select value={activeSeries} onChange={(event) => setSelectedSeries(event.target.value)} aria-label="Timeline series">
                    {metricSeries.map((item) => <option key={item.key} value={item.key}>{item.name}{item.value == null ? '' : ` (${item.unit === 'percent' || item.unit === '%' ? `${item.value.toFixed(1)}%` : formatMetric(item.value, item.unit)})`}</option>)}
                    <option value={ALL_SERIES}>All {seriesNoun(metricSeries)}</option>
                  </select><ChevronDown size={13} aria-hidden="true" />
                </label>
              )}
              <label className="chart-select range-select">
                <CalendarClock size={14} aria-hidden="true" />
                <span className="sr-only">Timeline time range</span>
                <select value={timeRange} onChange={(event) => setTimeRange(event.target.value as TimeRange)} aria-label="Timeline time range">
                  {Object.entries(TIME_RANGES).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
                </select><ChevronDown size={13} aria-hidden="true" />
              </label>
            </div>
          </div>
          {historyError ? <div className="chart-error" role="alert"><CircleAlert size={16} /><span>{historyError}</span></div> : historyLoading ? <div className="chart-loading" role="status"><span className="spinner" /> Loading metric history…</div> : <TimelineChart observations={history} unit={chartUnit} label={chartLabel} />}
          <div className="chart-footnote"><span><span className="legend-dot" /> Measured values</span><span>{history.length ? `${history.length} observations` : 'Bounded metric history'}</span></div>
        </section>

        <section className="panel fra-panel">
          <div className="panel-heading"><div><h2><HardDrive size={18} /> Recovery area</h2><p>Fast Recovery Area capacity</p></div><span className="section-icon"><HardDrive size={16} /></span></div>
          <FraGauge detail={detail} />
          <div className="fra-footer"><span>Recovery destination breakdown</span><span>{detail.fra.breakdown.length} observations</span></div>
        </section>
      </div>

      {complianceOn && <CompliancePanel targetId={targetId} refreshKey={phase4RefreshKey} />}
      {complianceOn && <ForecastPanel targetId={targetId} refreshKey={phase4RefreshKey} />}

      <div className="detail-grid lower-grid">
        <section className="panel archive-panel">
          <div className="panel-heading"><div><h2><Server size={18} /> Archive log</h2><p>Archive mode and destination health</p></div></div>
          <div className="archive-mode"><div className="archive-mode-icon"><Database size={17} /></div><div><span>Log mode</span><strong>{detail.archive.log_mode || 'Unavailable'}</strong></div></div>
          {detail.archive.destinations.length ? (
            <ul className="destination-list">
              {detail.archive.destinations.map((destination) => {
                const failed = destination.quality.toLowerCase() === 'error' || (destination.value_str ?? '').toLowerCase().includes('error')
                return <li key={destination.id}><span className={`destination-status ${failed ? 'destination-error' : ''}`}><span />{failed ? 'Attention' : 'Reported'}</span><span>{destination.labels.destination ?? destination.labels.name ?? destination.metric_name}</span><strong>{destination.value_str ?? formatMetric(destination.value, destination.unit)}</strong></li>
              })}
            </ul>
          ) : <p className="empty-inline">No archive destination observations available.</p>}
          {archiveErrors.length > 0 && <p className="archive-alert"><CircleAlert size={14} /> {archiveErrors.length} destination observation{archiveErrors.length === 1 ? '' : 's'} reported an error.</p>}
        </section>
        <section className="panel poll-panel">
          <div className="panel-heading"><div><h2><Activity size={18} /> Probe activity</h2><p>Latest collection results by probe</p></div></div>
          {detail.poll_status.length ? (
            <ul className="probe-list">
              {detail.poll_status.map((probe) => (
                <li key={probe.probe_type}>
                  <span className={`probe-dot probe-${probe.status.toLowerCase()}`} aria-hidden="true" />
                  <span className="probe-name">{probe.probe_type.replaceAll('_', ' ')}</span>
                  <span className={`probe-state probe-${probe.status.toLowerCase()}`}>{probe.status.replaceAll('_', ' ')}</span>
                  <span className="probe-time">{formatDate(probe.last_success_at ?? probe.last_attempt_at)}</span>
                  {probe.error_class && <span className="probe-error">{probe.error_class}</span>}
                </li>
              ))}
            </ul>
          ) : <p className="empty-inline">No probe status is available.</p>}
        </section>
      </div>

      <section className="panel observation-panel">
        <div className="panel-heading"><div><h2><Activity size={18} /> Latest observations</h2><p>Recent telemetry evidence from collection</p></div><span className="count-pill">{detail.latest_observations.length}</span></div>
        {detail.latest_observations.length ? (
          <div className="table-scroll">
            <table className="data-table observation-table">
              <thead><tr><th scope="col">Metric</th><th scope="col">Value</th><th scope="col">Quality</th><th scope="col">Source</th><th scope="col">Timestamp</th></tr></thead>
              <tbody>{detail.latest_observations.slice(0, 12).map((observation) => <tr key={observation.id}><td className="primary-cell">{observation.metric_name}</td><td>{observation.value_str ?? formatMetric(observation.value, observation.unit)}</td><td><span className={`quality-tag quality-${observation.quality.toLowerCase()}`}>{observation.quality}</span></td><td>{observation.source}</td><td className="muted">{formatDate(observation.timestamp)}</td></tr>)}</tbody>
            </table>
          </div>
        ) : <p className="empty-inline observation-empty">No observations have been collected for this database.</p>}
      </section>

      <footer className="page-footer"><span>Last detail refresh: {lastUpdated ? formatDate(lastUpdated) : '—'}</span><span>Telemetry timestamps are UTC.</span></footer>
    </main>
  )
}

export default function App() {
  const {
    route,
    navigateHome,
    navigateToDatabase,
    navigateToDatabaseEvents,
    navigateToIncidents,
    navigateToIncident,
    navigateToRegistration,
    navigateToKnowledge,
    navigateToCopilot,
    navigateToDatabaseCopilot,
    navigateToIncidentCopilot,
    navigateToOperations,
    navigateToAdmin,
    navigateToAgents,
    navigateToAudit,
    navigateToGraph,
    navigateToGraphDatabase,
    navigateToWait,
    navigateToWaitDatabase,
    navigateToSection,
    navigateToAcbs,
    navigateToLicense,
  } = usePageNavigation()
  const [refreshSeconds, setRefreshSeconds] = useRefreshPreference()
  const [refreshing, setRefreshing] = useState(false)
  const [notificationRefreshKey, setNotificationRefreshKey] = useState(0)
  const refreshAction = useRef<() => void>(() => undefined)
  const registerRefresh = useCallback((pending: boolean, action: () => void) => {
    setRefreshing(pending)
    refreshAction.current = action
  }, [])
  const onManualRefresh = useCallback(() => {
    refreshAction.current()
    setNotificationRefreshKey((value) => value + 1)
  }, [])
  const [session, setSession] = useState<AuthSession | null>(null)
  const [sessionError, setSessionError] = useState('')
  const [sessionAttempt, setSessionAttempt] = useState(0)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [license, setLicense] = useState<LicenseInfo | null>(null)
  const [licenseError, setLicenseError] = useState('')
  const signedIn = session !== null && (!session.required || session.authenticated)
  // Phase 33: the administrator's default look, and this browser's own choice (null = follow the default).
  const [portalLook, setPortalLook] = useState<Look>(() => rememberedDefault())
  const [lookChoice, setLookChoice] = useState<Look | null>(() => storedLook())
  useEffect(() => {
    if (!session?.look) return
    setPortalLook(session.look)
  }, [session?.look])
  useEffect(() => {
    rememberDefault(portalLook)
    applyLook(effectiveLook(lookChoice, portalLook))
  }, [portalLook, lookChoice])
  const changeLook = useCallback((look: Look | null) => {
    setStoredLook(look)
    setLookChoice(look)
  }, [])
  useEffect(() => {
    if (!signedIn) return
    const controller = new AbortController()
    setLicenseError('')
    getLicense(controller.signal).then(setLicense).catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setLicenseError(reason instanceof ApiError ? reason.message : 'Could not read the license.')
    })
    return () => controller.abort()
  }, [signedIn, notificationRefreshKey])
  useEffect(() => {
    const controller = new AbortController()
    setSessionError('')
    getSession(controller.signal).then(setSession).catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      // An unreachable API is shown as an error. It is never treated as a signed-in operator.
      setSessionError(reason instanceof ApiError ? reason.message : 'Could not reach the Oracle Sentinel API.')
    })
    return () => controller.abort()
  }, [sessionAttempt])
  const inWorkspace = route.page === 'database' || route.page === 'database-events' || route.page === 'copilot-database'
    || route.page === 'graph-database' || route.page === 'wait-database' || isSection(route.page) || route.page === 'acbs-database'
  const databaseId = inWorkspace && 'id' in route ? route.id : null
  const activeTab: DatabaseTab = route.page === 'graph-database' ? 'graph' : route.page === 'wait-database' ? 'wait'
    : isSection(route.page) ? SECTION_TAB[route.page] : route.page === 'acbs-database' ? 'acbs'
    : route.page === 'database-events' ? 'events' : route.page === 'copilot-database' ? 'copilot' : 'overview'
  const openTab = (tab: DatabaseTab, id: string) => {
    if (tab === 'graph') navigateToGraphDatabase(id)
    else if (tab === 'wait') navigateToWaitDatabase(id)
    else if (tab === 'memory' || tab === 'storage' || tab === 'parameters' || tab === 'alerts' || tab === 'sessions') navigateToSection(tab, id)
    else if (tab === 'acbs') navigateToAcbs(id)
    else if (tab === 'events') navigateToDatabaseEvents(id)
    else if (tab === 'copilot') navigateToDatabaseCopilot(id)
    else navigateToDatabase(id)
  }
  useEffect(() => {
    if (route.page === 'fleet' || route.page === 'register' || route.page.startsWith('copilot') || refreshSeconds === 0) return
    const timer = window.setInterval(() => refreshAction.current(), refreshSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [route.page, refreshSeconds])

  if (!session && sessionError) {
    return (
      <main className="page-shell">
        <StatePanel
          tone="error"
          title="Oracle Sentinel is not reachable"
          message={sessionError}
          icon={<CircleAlert size={23} />}
          action={<button className="button button-primary" type="button" onClick={() => setSessionAttempt((value) => value + 1)}><RefreshCw size={15} /> Try again</button>}
        />
      </main>
    )
  }
  if (!session) {
    return <main className="page-shell detail-loading"><div className="loading-state" role="status"><span className="spinner" /> Checking sign-in…</div></main>
  }
  if (session.required && !session.authenticated) {
    return (
      <LoginPage
        oidcEnabled={session.oidc_enabled === true}
        directoryEnabled={session.directory_enabled === true}
        onSuccess={(next) => setSession({ ...session, ...next })}
      />
    )
  }

  const install = async (key: string) => {
    const next = await installLicense(key)
    setLicense(next)
    return next
  }
  const signOut = () => {
    // Phase 32: kept readings never outlive the sign-in.
    forgetReadings()
    void logout().finally(() => { setLicense(null); setSession({ ...session, authenticated: false, principal: '', role: '', method: '' }) })
  }
  if (!license && !licenseError) {
    return <main className="page-shell detail-loading"><div className="loading-state" role="status"><span className="spinner" /> Checking the license…</div></main>
  }
  if (!productLicensed(license, 'oracle_sentinel')) {
    // Without a key that includes Oracle Sentinel only the License page opens. Sign-out stays available.
    return (
      <div className="app">
        <header className="topbar">
          <span className="brand"><span className="brand-mark"><Activity size={19} strokeWidth={2.5} /></span><span className="brand-name">oracle<span>sentinel</span></span></span>
          <div className="topbar-actions">
            {session.required && session.principal && <span className="signed-in"><span className="signed-in-identity"><strong>{session.principal}</strong></span><button className="nav-link" type="button" onClick={signOut}>Sign out</button></span>}
          </div>
        </header>
        <LicensePanel license={license} appName="Oracle Sentinel" locked error={licenseError} install={install} />
      </div>
    )
  }
  const needed = PAGE_FEATURE[route.page]
  const pageAllowed = !needed || license?.products.oracle_sentinel.features[needed] === true

  return (
    <LicenseProvider license={license}>
    <div className="app">
      <AppHeader
        currentPage={route.page}
        onHome={navigateHome}
        onOpenIncidents={navigateToIncidents}
        onOpenKnowledge={navigateToKnowledge}
        onOpenCopilot={navigateToCopilot}
        onOpenOperations={navigateToOperations}
        onOpenAdmin={navigateToAdmin}
        onOpenAgents={navigateToAgents}
        onOpenAudit={navigateToAudit}
        onOpenLicense={navigateToLicense}
        showOperations={canReadProposals(session.role)}
        showAdmin={canAdminister(session.role)}
        showAudit={canReadAudit(session.role)}
        onOpenIncident={navigateToIncident}
        notificationRefreshKey={notificationRefreshKey}
        refreshSeconds={refreshSeconds}
        onRefreshChange={setRefreshSeconds}
        onManualRefresh={onManualRefresh}
        refreshing={refreshing}
        principal={session.required ? session.principal : undefined}
        role={session.required ? session.role : undefined}
        onSignOut={signOut}
        onChangePassword={session.required && session.method === 'local' ? () => setPasswordOpen(true) : undefined}
        lookChoice={lookChoice}
        portalLook={portalLook}
        onLookChange={changeLook}
      />
      {passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
      <LicenseBanner license={license} onOpen={navigateToLicense} />
      <div className={databaseId ? 'database-workspace' : 'database-workspace database-workspace-wide'}>
      {databaseId && (
        <DatabaseSidebar
          selectedId={databaseId}
          homeSelected={false}
          onHome={navigateHome}
          onSelect={(id) => openTab(activeTab, id)}
          onRegister={navigateToRegistration}
          canRegister={canManageFleet(session.role)}
          refreshSeconds={refreshSeconds}
          refreshKey={notificationRefreshKey}
        />
      )}
      <div className="workspace-content">
      {databaseId && <DatabaseTabs active={activeTab} databaseId={databaseId} onOpen={(tab) => openTab(tab, databaseId)} />}
      {route.page === 'license' ? (
        <LicensePanel license={license} appName="Oracle Sentinel" locked={false} install={install} />
      ) : !pageAllowed ? (
        <main className="page-shell"><StatePanel tone="error" title="Not in the license" message={`The license key does not include ${license?.products.oracle_sentinel.feature_labels[needed ?? ''] ?? needed}.`} icon={<KeyRound size={23} />} action={<button className="button button-primary" type="button" onClick={navigateToLicense}>License</button>} /></main>
      ) : route.page === 'register' ? (
        <DatabaseRegistrationPage onBack={navigateHome} onRefreshStatus={registerRefresh} onRegistered={(target) => {
          setNotificationRefreshKey((value) => value + 1)
          navigateToDatabase(target.id)
        }} />
      ) : route.page === 'database' ? (
        <DetailPage key={route.id} targetId={route.id} onBack={navigateHome} onOpenEvents={navigateToDatabaseEvents} onAskCopilot={navigateToDatabaseCopilot} onRefreshStatus={registerRefresh} />
      ) : route.page === 'database-events' ? (
        <EventsPage
          key={route.id}
          targetId={route.id}
          onBack={() => navigateToDatabase(route.id)}
          onOpenIncident={navigateToIncident}
          refreshSeconds={refreshSeconds}
          onRefreshStatus={registerRefresh}
        />
      ) : route.page === 'incidents' ? (
        <IncidentCenterPage
          incidentId={null}
          onOpenIncident={navigateToIncident}
          onBack={navigateToIncidents}
          onOpenTarget={navigateToDatabase}
          refreshSeconds={refreshSeconds}
          onRefreshStatus={registerRefresh}
          role={session.role}
          onCleared={() => setNotificationRefreshKey((value) => value + 1)}
        />
      ) : route.page === 'incident' ? (
        <IncidentCenterPage
          key={route.id}
          incidentId={route.id}
          onOpenIncident={navigateToIncident}
          onBack={navigateToIncidents}
          onOpenTarget={navigateToDatabase}
          onAskCopilot={navigateToIncidentCopilot}
          refreshSeconds={refreshSeconds}
          onRefreshStatus={registerRefresh}
          role={session.role}
          onCleared={() => setNotificationRefreshKey((value) => value + 1)}
        />
      ) : route.page === 'operations' ? (
        <OperationsPage role={session.role} principal={session.principal} onRefreshStatus={registerRefresh} />
      ) : route.page === 'admin' ? (
        <AdminPage onOpenRegistry={navigateToRegistration} onRefreshStatus={registerRefresh} currentUser={session.principal} portalLook={portalLook} onPortalLookSaved={setPortalLook} />
      ) : route.page === 'audit' ? (
        <AuditPage onRefreshStatus={registerRefresh} />
      ) : route.page === 'agents' ? (
        <AgentsPage onOpenIncident={navigateToIncident} onOpenTarget={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'graph' || route.page === 'graph-database' ? (
        <GraphPage
          key={route.page === 'graph-database' ? route.id : 'choose'}
          databaseId={route.page === 'graph-database' ? route.id : null}
          onChoose={navigateToGraphDatabase}
          onBack={navigateToGraph}
          onAskCopilot={navigateToDatabaseCopilot}
          onOpenDatabase={navigateToDatabase}
          onRefreshStatus={registerRefresh}
        />
      ) : route.page === 'wait' || route.page === 'wait-database' ? (
        <WaitPage
          key={route.page === 'wait-database' ? route.id : 'choose'}
          databaseId={route.page === 'wait-database' ? route.id : null}
          onChoose={navigateToWaitDatabase}
          onBack={navigateToWait}
          onAskCopilot={navigateToDatabaseCopilot}
          onOpenDatabase={navigateToDatabase}
          onRefreshStatus={registerRefresh}
        />
      ) : route.page === 'memory-database' ? (
        <MemoryPage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'storage-database' ? (
        <StoragePage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'parameters-database' ? (
        <ParameterPage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'alerts-database' ? (
        <AlertPage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'sessions-database' ? (
        <SessionPage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} />
      ) : route.page === 'acbs-database' ? (
        <AcbsPage key={route.id} databaseId={route.id} onAskCopilot={navigateToDatabaseCopilot} onOpenDatabase={navigateToDatabase} onRefreshStatus={registerRefresh} onOpenLicense={navigateToLicense} />
      ) : route.page === 'knowledge' ? (
        <KnowledgePage refreshSeconds={refreshSeconds} onRefreshStatus={registerRefresh} role={session.role} />
      ) : route.page === 'copilot' || route.page === 'copilot-database' || route.page === 'copilot-incident' ? (
        <CopilotPage
          key={`${route.page}:${'id' in route ? route.id : 'fleet'}`}
          scopeType={route.page === 'copilot-database' ? 'database' : route.page === 'copilot-incident' ? 'incident' : 'fleet'}
          scopeId={'id' in route ? route.id : null}
          onChooseScope={(id) => { if (id) navigateToDatabaseCopilot(id); else navigateToCopilot() }}
          onRefreshStatus={registerRefresh}
        />
      ) : (
        <FleetPage
          onOpenTarget={(target) => navigateToDatabase(target.id)}
          onOpenIncidents={navigateToIncidents}
          refreshSeconds={refreshSeconds}
          onRefreshStatus={registerRefresh}
          role={session.role}
          onChanged={() => setNotificationRefreshKey((value) => value + 1)}
          onRegister={navigateToRegistration}
        />
      )}
      </div>
      </div>
    </div>
    </LicenseProvider>
  )
}

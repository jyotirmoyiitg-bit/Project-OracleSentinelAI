import { Activity, BellRing, CalendarClock, Cpu, FileText, HardDrive, Hourglass, MessageSquare, Network, SlidersHorizontal, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { useFeature } from '../license'
import { useAcbsTab } from '../acbs/useAcbsTab'

export type DatabaseTab = 'overview' | 'graph' | 'wait' | 'sessions' | 'acbs' | 'memory' | 'storage' | 'parameters' | 'alerts' | 'events' | 'copilot'

const TABS: { id: DatabaseTab; label: string; icon: ReactNode }[] = [
  { id: 'overview', label: 'Overview', icon: <Activity size={14} /> },
  { id: 'graph', label: 'GraphDB', icon: <Network size={14} /> },
  { id: 'wait', label: 'WaitDB', icon: <Hourglass size={14} /> },
  { id: 'sessions', label: 'SessionDB', icon: <Users size={14} /> },
  { id: 'acbs', label: 'ACBS EOD', icon: <CalendarClock size={14} /> },
  { id: 'memory', label: 'MemoryDB', icon: <Cpu size={14} /> },
  { id: 'storage', label: 'StorageDB', icon: <HardDrive size={14} /> },
  { id: 'parameters', label: 'ParameterDB', icon: <SlidersHorizontal size={14} /> },
  { id: 'alerts', label: 'AlertDB', icon: <BellRing size={14} /> },
  { id: 'events', label: 'Events', icon: <FileText size={14} /> },
  { id: 'copilot', label: 'Copilot', icon: <MessageSquare size={14} /> },
]

/** The license feature each view needs. Views without one come with Oracle Sentinel itself. */
export const TAB_FEATURE: Partial<Record<DatabaseTab, string>> = {
  graph: 'graphdb', wait: 'graphdb', sessions: 'graphdb', memory: 'graphdb', storage: 'graphdb', parameters: 'graphdb', alerts: 'graphdb',
  copilot: 'copilot',
}

/**
 * The views of one database. Choosing a view keeps the database; choosing a database keeps the view.
 * ACBS EOD shows only for a database that hosts ACBS, and only when the key includes ACBS Sentinel.
 */
export function DatabaseTabs({ active, onOpen, databaseId }: { active: DatabaseTab; onOpen: (tab: DatabaseTab) => void; databaseId?: string }) {
  const graph = useFeature('graphdb')
  const copilot = useFeature('copilot')
  const acbs = useAcbsTab(databaseId) || active === 'acbs'
  const allowed = (tab: DatabaseTab) => (tab === 'acbs' ? acbs
    : TAB_FEATURE[tab] === undefined || (TAB_FEATURE[tab] === 'graphdb' ? graph : copilot))
  return (
    <div className="workspace-tabs" role="tablist" aria-label="Database views">
      {TABS.filter((tab) => allowed(tab.id)).map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={tab.id === active}
          className={tab.id === active ? 'workspace-tab workspace-tab-active' : 'workspace-tab'}
          onClick={() => { if (tab.id !== active) onOpen(tab.id) }}
        >
          {tab.icon}
          {tab.label}
        </button>
      ))}
    </div>
  )
}

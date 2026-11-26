/** The ACBS EOD database tab (Phase 31). Shapes returned by /api/v1/databases/{id}/acbs/... */

export type AcbsHostStatus = 'acbs' | 'no_access' | 'not_acbs' | 'unknown'

export interface AcbsStatus {
  database_id: string
  status: AcbsHostStatus
  hosts_acbs: boolean
  /** True for a database with the BSDTADLS schema, even before GSYSTEM is granted its tables. */
  show_tab: boolean
  message: string
  version: string
  major_version: string
  minor_version: string
  service_pack: string
  build_number: string
  readable_tables: string[]
  missing_tables: string[]
  checked_at: string | null
  check_error: string | null
  error_log: {
    configured: boolean
    /** Shown to an administrator only. */
    path: string | null
    roots: string[] | null
    can_set: boolean
    changed_by: string | null
  }
  /** The caller is an administrator: paths and operating system users are shown. */
  detail: boolean
  /** Not sent: the database frame shows it when a reading has one. */
  collected_at?: string
}

interface Reading {
  database_id: string
  read_at: string
  total: number
  capped: boolean
}

export interface BatchList extends Reading {
  batches: string[]
}

export interface RunDate {
  value: string
  date: string | null
}

export interface RunDateList extends Reading {
  batch: string
  pattern: string
  dates: RunDate[]
  latest: string | null
  earliest: string | null
}

/** One step of Query03, in the query's column order. */
export interface EodStep {
  seq: string | null
  step: string | null
  sequence_number: number | string | null
  stepname: string | null
  runprocess: string | null
  runfunction: string | null
  runstat: string | null
  started: string | null
  ended: string | null
  duration: string | null
  elapsed: string | null
}

export interface EodRunHistory extends Reading {
  batch: string
  run_date: string
  steps: EodStep[]
  statuses: Record<string, number>
  first_started: string | null
  last_ended: string | null
  span: string | null
  elapsed: string | null
  running: number
}

export interface CurrentEod extends EodRunHistory {
  current: true
  database_time: string
}

export interface LogField {
  label: string
  value: string
  note: string
}

export interface LogEntry {
  at: string
  line: number
  /** Empty for a role other than administrator. */
  text: string
  cut: boolean
  fields: LogField[]
  matches: string[]
}

export interface StepErrorLog {
  batch: string
  run_date: string
  step: EodStep
  detail: boolean
  log: { path: string | null; size: number; modified: string; whole_file: boolean; bytes_read: number; encoding: string }
  recognised: boolean
  date_order: string | null
  window: {
    from: string | null
    to: string | null
    margin_minutes: number
    whole_day: boolean
    step_ended: boolean
    ends_at: 'step end' | 'next step start' | 'end of day' | 'whole day' | 'no start'
  }
  terms: string[]
  entries: LogEntry[]
  total: number
  capped: boolean
  matching: number
  entries_read: number
  lines_read: number
  first_entry_at: string | null
  last_entry_at: string | null
  window_before_part_read: boolean
  tail_lines: string[]
  read_at: string
}

export interface ErrorLogTest {
  path: string
  size: number
  modified: string
  bytes_read: number
  whole_file: boolean
  encoding: string
  lines_read: number
  entries_read: number
  date_order: string | null
  first_entry_at: string | null
  last_entry_at: string | null
  last_entry: { at: string | null; fields: LogField[] } | null
  read_at: string
}

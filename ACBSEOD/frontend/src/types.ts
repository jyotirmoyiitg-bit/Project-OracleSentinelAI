export type ConnectionStatus = 'connected' | 'failed' | 'unknown'

export interface RegisteredDatabase {
  id: string
  display_name: string
  tns_alias: string
  environment: string
  owner: string
  created_at: string
  checked_at: string | null
  monitor_status: ConnectionStatus
  monitor_message: string
  acbs_status: ConnectionStatus
  acbs_message: string
  db_name: string
  container: string
  instance_name: string
  version: string
  open_mode: string
  /** x_Err.log on the app server, as a UNC path. Empty: not set. */
  error_log_path: string
}

export interface DatabaseList {
  items: RegisteredDatabase[]
  total: number
}

export interface TnsAliasList {
  items: Array<{ name: string; registered: boolean }>
}

export interface AccountCheck {
  account: 'monitor' | 'acbs'
  username: string
  status: 'connected' | 'failed'
  message: string
  details: Record<string, string | number>
}

export interface ConnectionCheck {
  tns_alias: string
  monitor: AccountCheck
  acbs: AccountCheck
  identity: Record<string, string>
  can_register: boolean
}

export interface Registration {
  tns_alias: string
  display_name: string
  environment: string
  owner: string
}

interface Reading {
  database_id: string
  statement: string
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

/** Query03 for today's run, today being the database's date. */
export interface CurrentEod extends EodRunHistory {
  current: true
  database_time: string
}

/** A "Name : value" line of a LANSA error log entry, with the indented line after it as a note. */
export interface LogField {
  label: string
  value: string
  note: string
}

export interface LogEntry {
  at: string
  line: number
  text: string
  cut: boolean
  fields: LogField[]
  matches: string[]
}

/** The error log entries written while one step ran, read from x_Err.log on the app server. */
export interface StepErrorLog {
  batch: string
  run_date: string
  step: EodStep
  log: { path: string; size: number; modified: string; whole_file: boolean; bytes_read: number; encoding: string }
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

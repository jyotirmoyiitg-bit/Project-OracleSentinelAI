import type { LicenseInfo, ProductId } from './license'

const ORACLE_FEATURES: Record<string, string> = {
  graphdb: 'GraphDB, WaitDB, SessionDB, MemoryDB, StorageDB, ParameterDB, AlertDB and graph history',
  incidents: 'Alert evaluation, incidents and notifications',
  compliance: 'Compliance checks and forecasting',
  knowledge: 'Knowledge library and search',
  copilot: 'Copilot chat (fleet, database and incident)',
  agents: 'Agents, evidence snapshots and findings',
  operations: 'Proposals and privileged operations',
}
const ACBS_FEATURES: Record<string, string> = {
  eod_batches: 'EOD Batches: batch list, run dates, EOD run history and Current EOD',
  exports: 'CSV, Excel and PDF downloads of an EOD run',
  error_log: 'LANSA error log (x_Err.log) for a step',
}

/** A license for tests. oracle and acbs list the features on, or null for a product that is off. */
export function testLicense(
  oracle: string[] | null = Object.keys(ORACLE_FEATURES),
  acbs: string[] | null = Object.keys(ACBS_FEATURES),
  extra: Partial<LicenseInfo> = {},
): LicenseInfo {
  const product = (name: string, labels: Record<string, string>, granted: string[] | null) => ({
    name,
    licensed: granted !== null,
    all_features: granted !== null && granted.length === Object.keys(labels).length,
    features: Object.fromEntries(Object.keys(labels).map((key) => [key, granted?.includes(key) ?? false])),
    feature_labels: labels,
  })
  const products: Record<ProductId, ReturnType<typeof product>> = {
    oracle_sentinel: product('Oracle Sentinel', ORACLE_FEATURES, oracle),
    acbs_sentinel: product('ACBS Sentinel', ACBS_FEATURES, acbs),
  }
  return {
    status: 'valid', valid: true, message: 'Licensed for Oracle Sentinel and ACBS Sentinel, with no end date.',
    license_id: 'test', customer: 'Test', edition: 'Test', trial: false, issued: '2026-11-25', starts: '2026-11-25',
    expires: null, days_left: null, source: 'sentinel.license', product: 'oracle_sentinel', can_install: true, set_in_env: false,
    products, ...extra,
  }
}

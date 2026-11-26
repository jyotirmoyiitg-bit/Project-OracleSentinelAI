import { useLicense } from '../license'

export type AcbsFeature = 'eod_batches' | 'exports' | 'error_log'

/**
 * Whether the key includes ACBS Sentinel, or one of its features. The tab needs ACBS Sentinel as well as Oracle
 * Sentinel, so an Oracle-only key keeps it off. Outside a license provider (component tests) everything is allowed;
 * the backend refuses unlicensed calls whatever the portal shows.
 */
export function useAcbsLicensed(feature?: AcbsFeature): boolean {
  const license = useLicense()
  if (!license) return true
  const product = license.products.acbs_sentinel
  if (!product?.licensed) return false
  return feature ? product.features[feature] === true : true
}

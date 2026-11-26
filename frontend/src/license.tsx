/**
 * License state for the portal: a context that sections read to show or lock themselves, the License page, and the
 * banner shown while a trial or a license is near its end.
 *
 * This file and license.css are kept identical in Oracle Sentinel (frontend/src) and ACBS Sentinel (ACBSEOD/frontend/src).
 */
import { createContext, useContext, useState, type ReactNode } from 'react'
import { BadgeCheck, CircleAlert, KeyRound, Lock } from 'lucide-react'
import './license.css'

export type ProductId = 'oracle_sentinel' | 'acbs_sentinel'

export interface LicenseProduct {
  name: string
  licensed: boolean
  all_features: boolean
  features: Record<string, boolean>
  feature_labels: Record<string, string>
}

export interface LicenseInfo {
  status: 'valid' | 'expired' | 'not_yet_valid' | 'missing' | 'invalid'
  valid: boolean
  message: string
  license_id: string
  customer: string
  edition: string
  trial: boolean
  issued: string
  starts: string
  expires: string | null
  days_left: number | null
  source: string
  product: ProductId
  can_install: boolean
  set_in_env: boolean
  products: Record<ProductId, LicenseProduct>
}

/** Days before the end when the banner starts to show. A trial shows it the whole time. */
export const WARN_DAYS = 14

const LicenseContext = createContext<LicenseInfo | null>(null)

export function LicenseProvider({ license, children }: { license: LicenseInfo | null; children: ReactNode }) {
  return <LicenseContext.Provider value={license}>{children}</LicenseContext.Provider>
}

export function productLicensed(license: LicenseInfo | null | undefined, product?: ProductId): boolean {
  if (!license) return false
  return license.products[product ?? license.product]?.licensed === true
}

/**
 * Whether this app's license includes a feature. Outside a provider (component tests) everything is allowed: the
 * backend refuses unlicensed calls whatever the portal shows.
 */
export function useFeature(feature: string): boolean {
  const license = useContext(LicenseContext)
  if (!license) return true
  return license.products[license.product]?.features[feature] === true
}

export function useLicense(): LicenseInfo | null {
  return useContext(LicenseContext)
}

const STATUS_TEXT: Record<LicenseInfo['status'], string> = {
  valid: 'Valid',
  expired: 'Ended',
  not_yet_valid: 'Not started',
  missing: 'No key',
  invalid: 'Not valid',
}

/** Shown above the page while a trial runs, or in the last WARN_DAYS days of a license. */
export function LicenseBanner({ license, onOpen }: { license: LicenseInfo | null; onOpen: () => void }) {
  if (!license?.valid || license.days_left == null) return null
  if (!license.trial && license.days_left > WARN_DAYS) return null
  const days = `${license.days_left} day${license.days_left === 1 ? '' : 's'} left`
  return (
    <div className={`license-banner${license.days_left <= 7 ? ' license-banner-urgent' : ''}`} role="status">
      <KeyRound size={14} aria-hidden="true" />
      <span>{license.trial ? 'Trial' : 'License'}: <strong>{days}</strong>, ends {license.expires}.</span>
      <button type="button" className="license-banner-link" onClick={onOpen}>License</button>
    </div>
  )
}

/** The License page: what the key allows, and a box to install a new key. Locked shows why nothing else opens. */
export function LicensePanel({ license, appName, locked, error, install }: {
  license: LicenseInfo | null
  appName: string
  locked: boolean
  error?: string
  install: (key: string) => Promise<LicenseInfo>
}) {
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')

  const submit = async () => {
    setBusy(true)
    setProblem('')
    setDone('')
    try {
      const next = await install(key)
      setKey('')
      setDone(next.message)
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : 'The key could not be installed.')
    } finally {
      setBusy(false)
    }
  }

  const products = license ? Object.entries(license.products) as Array<[ProductId, LicenseProduct]> : []
  return (
    <main className="page-shell license-page">
      {locked && (
        <div className="license-locked" role="alert">
          <Lock size={20} aria-hidden="true" />
          <div>
            <h1>{appName} is not licensed</h1>
            <p>{license ? (productLicensed(license) || !license.valid ? license.message : `The license key does not include ${appName}.`) : error}</p>
            <p>{license?.can_install ? 'Install a license key below.' : 'Ask an administrator to install a license key.'}</p>
          </div>
        </div>
      )}
      {error && !locked && <p className="memory-note section-note" role="alert">{error}</p>}
      {license && (
        <section className="panel" aria-labelledby="license-heading">
          <div className="panel-heading">
            <div>
              <h2 id="license-heading"><KeyRound size={16} /> License</h2>
              <p>{license.message}</p>
            </div>
            <span className={`section-state ${license.valid ? 'section-state-good' : 'section-state-warn'}`}>{STATUS_TEXT[license.status]}</span>
          </div>
          <dl className="license-facts">
            <div><dt>Edition</dt><dd>{license.edition || '—'}{license.trial ? ' (trial)' : ''}</dd></div>
            <div><dt>Customer</dt><dd>{license.customer || '—'}</dd></div>
            <div><dt>Starts</dt><dd>{license.starts || license.issued || '—'}</dd></div>
            <div><dt>Ends</dt><dd>{license.expires ?? (license.status === 'valid' ? 'No end date' : '—')}</dd></div>
            <div><dt>Days left</dt><dd>{license.days_left ?? '—'}</dd></div>
            <div><dt>License id</dt><dd className="license-code">{license.license_id || '—'}</dd></div>
            <div className="license-wide"><dt>Read from</dt><dd className="license-code">{license.source || '—'}</dd></div>
          </dl>
          <div className="license-products">
            {products.map(([id, product]) => (
              <section key={id} className={`license-product${product.licensed ? '' : ' license-product-off'}`} aria-label={`${product.name} license`}>
                <header>
                  {product.licensed ? <BadgeCheck size={16} aria-hidden="true" /> : <Lock size={15} aria-hidden="true" />}
                  <strong>{product.name}</strong>
                  <span className={`section-state ${product.licensed ? 'section-state-good' : ''}`}>
                    {product.licensed ? (product.all_features ? 'All features' : 'Some features') : 'Off'}
                  </span>
                </header>
                <ul>
                  {Object.entries(product.feature_labels).map(([feature, label]) => (
                    <li key={feature} className={product.features[feature] ? 'license-on' : 'license-off'}>
                      <span aria-hidden="true">{product.features[feature] ? '✓' : '–'}</span>
                      {label}
                      <span className="sr-only">{product.features[feature] ? ' (on)' : ' (off)'}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </section>
      )}
      {license && (
        <section className="panel" aria-labelledby="license-install">
          <div className="panel-heading">
            <div>
              <h2 id="license-install"><KeyRound size={16} /> Install a license key</h2>
              <p>One key serves Oracle Sentinel and ACBS Sentinel. It is checked here before it replaces the installed key.</p>
            </div>
          </div>
          {license.set_in_env ? (
            <p className="operator-hint">The key is set by LICENSE_KEY in .env. Change it there and restart.</p>
          ) : !license.can_install ? (
            <p className="operator-hint">Only an administrator can install a key.</p>
          ) : (
            <form className="license-form" onSubmit={(event) => { event.preventDefault(); void submit() }}>
              <label htmlFor="license-key">License key</label>
              <textarea
                id="license-key" value={key} rows={4} spellCheck={false} autoComplete="off" placeholder="OSK1.k1.…"
                onChange={(event) => setKey(event.target.value)}
              />
              <div className="registration-actions">
                <button type="submit" className="button button-primary" disabled={busy || key.trim().length < 10}>
                  <KeyRound size={14} /> {busy ? 'Checking…' : 'Install key'}
                </button>
              </div>
            </form>
          )}
          {problem && <p className="memory-note section-note license-message" role="alert"><CircleAlert size={14} /> {problem}</p>}
          {done && <p className="license-message license-done" role="status"><BadgeCheck size={14} /> Installed. {done}</p>}
        </section>
      )}
    </main>
  )
}

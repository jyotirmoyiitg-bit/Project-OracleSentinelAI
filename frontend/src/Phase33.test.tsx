/// <reference types="vite/client" />
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { AdminPage } from './AdminPage'
import { applyLook, effectiveLook, setStoredLook, storedLook, type Look } from './look'

// Every portal source as text (tests excluded), keyed like './acbs/acbs.css'.
const FILES = Object.fromEntries(Object.entries(import.meta.glob<string>(['./**/*.{ts,tsx,css}', '!./**/*.test.*'], {
  query: '?raw', import: 'default', eager: true,
})))
// license.css is shared byte for byte with ACBS Sentinel, so looks.css colours it instead (tested below).
const STYLESHEETS = ['styles.css', 'acbs/acbs.css']
const WRAPPED = /var\(--c-[a-z0-9-]+,\s*(?:rgba?\([^)]*\)|#[0-9a-fA-F]{3,8})\s*\)/g
const COLOUR = /#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)/g

function read(name: string): string {
  const text = FILES[`./${name}`]
  expect(text, `${name} was not found`).toBeTypeOf('string')
  return text
}

/** Colours written in a declaration (not a selector) outside a var(--c-…, <colour>) fallback. */
function bareColours(css: string): string[] {
  const work = css.replace(WRAPPED, '')
  const found: string[] = []
  for (const match of work.matchAll(COLOUR)) {
    const index = match.index ?? 0
    const start = Math.max(work.lastIndexOf('{', index), work.lastIndexOf(';', index), work.lastIndexOf('}', index))
    if (start < 0 || work[start] === '}') continue
    if (work.slice(start + 1, index).includes(':')) found.push(match[0])
  }
  return found
}

function lookBlock(look: string): Set<string> {
  const css = read('looks.css')
  const start = css.indexOf(`:root[data-look="${look}"] {`)
  expect(start, `looks.css has no block for ${look}`).toBeGreaterThanOrEqual(0)
  const block = css.slice(start, css.indexOf('}', start))
  return new Set([...block.matchAll(/(--c-[a-z0-9-]+)\s*:/g)].map((match) => match[1]))
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function installFetch(look: Look) {
  const saved: unknown[] = []
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/api/v1/auth/session')) return Promise.resolve(json({ required: true, authenticated: true, principal: 'sentinel', role: 'admin', method: 'local', look }))
    if (url.includes('/portal-notifications')) return Promise.resolve(json({ items: [], total: 0, unread_count: 0, page: 1, page_size: 10 }))
    if (url.includes('/api/v1/databases?')) return Promise.resolve(json({ items: [], total: 0, page: 1, page_size: 100, environments: [] }))
    if (url.includes('/api/v1/admin/config/portal_look') && init?.method === 'PUT') {
      const value = (JSON.parse(String(init.body)) as { value: unknown }).value
      saved.push(value)
      return Promise.resolve(json({ key: 'portal_look', value, updated_at: '2026-11-26T12:00:00Z', section: 'Portal', editable: true }))
    }
    if (url.includes('/api/v1/admin/config')) return Promise.resolve(json({ items: [{ key: 'portal_look', value: look, updated_at: '2026-11-26T11:00:00Z', section: 'Portal', editable: true }] }))
    return Promise.resolve(json({ detail: 'Not found' }, 404))
  }))
  return saved
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.localStorage.clear()
  document.documentElement.removeAttribute('data-look')
})

describe('Phase 33 looks: the stylesheets', () => {
  it('writes every stylesheet colour as a look token with today\'s colour as the fallback', () => {
    for (const name of STYLESHEETS) {
      expect(bareColours(read(name)), `${name}: write var(--c-<token>, <colour>); see Phase_33_Portal_Looks.md 4.2`).toEqual([])
    }
  })

  it('defines in the Operator console every token the portal uses, so no light colour leaks in', () => {
    const defined = lookBlock('operator_console')
    const used = new Set<string>()
    for (const [path, text] of Object.entries(FILES)) {
      if (path.endsWith('looks.css')) continue
      for (const match of text.matchAll(/var\((--c-[a-z0-9-]+)/g)) used.add(match[1])
    }
    expect(used.size).toBeGreaterThan(40)
    expect([...used].filter((name) => !defined.has(name)).sort()).toEqual([])
  })

  it('gives every coloured rule of the shared license.css a console rule in looks.css', () => {
    const looks = read('looks.css')
    const coloured = [...read('license.css').matchAll(/([^{}]+)\{([^}]*)\}/g)]
      .filter((rule) => /#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(rule[2]))
      .flatMap((rule) => rule[1].replace(/\/\*[\s\S]*?\*\//g, '').split(',').map((selector) => selector.trim()))
    expect(coloured.length).toBeGreaterThan(15)
    for (const selector of coloured) expect(looks, selector).toContain(`:root[data-look="operator_console"] ${selector}`)
  })

  it('leaves Sentinel light without any token, so the fallbacks keep today\'s colours', () => {
    const css = read('looks.css')
    const outside = css.replace(/:root\[data-look="[a-z_]+"\][^{]*\{[^}]*\}/g, '')
    expect(outside).not.toMatch(/--c-[a-z0-9-]+\s*:/)
    expect(read('styles.css')).not.toMatch(/^\s*--c-[a-z0-9-]+\s*:/m)
  })
})

describe('Phase 33 looks: switching', () => {
  it('applies Sentinel light by removing the attribute and the console by setting it', () => {
    applyLook('operator_console')
    expect(document.documentElement.dataset.look).toBe('operator_console')
    applyLook('sentinel_light')
    expect(document.documentElement.hasAttribute('data-look')).toBe(false)
    expect(effectiveLook(null, 'operator_console')).toBe('operator_console')
    expect(effectiveLook('sentinel_light', 'operator_console')).toBe('sentinel_light')
  })

  it('follows the portal default from the session until the user chooses, and keeps the choice in this browser', async () => {
    installFetch('operator_console')
    const user = userEvent.setup()
    render(<App />)
    const select = await screen.findByRole('combobox', { name: 'Portal look' })
    await waitFor(() => expect(document.documentElement.dataset.look).toBe('operator_console'))
    expect(screen.getByRole('option', { name: 'Default (Operator console)' })).toBeInTheDocument()

    await user.selectOptions(select, 'sentinel_light')
    expect(document.documentElement.hasAttribute('data-look')).toBe(false)
    expect(window.localStorage.getItem('sentinel.look')).toBe('sentinel_light')

    await user.selectOptions(select, 'default')
    expect(document.documentElement.dataset.look).toBe('operator_console')
    expect(window.localStorage.getItem('sentinel.look')).toBeNull()
    expect(window.localStorage.getItem('sentinel.look.default')).toBe('operator_console')
  })

  it('keeps a stored choice over the portal default', async () => {
    window.localStorage.setItem('sentinel.look', 'operator_console')
    installFetch('sentinel_light')
    render(<App />)
    const select = await screen.findByRole('combobox', { name: 'Portal look' })
    expect(select).toHaveValue('operator_console')
    expect(document.documentElement.dataset.look).toBe('operator_console')
  })

  it('still works when the browser blocks storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    expect(storedLook()).toBeNull()
    expect(() => setStoredLook('operator_console')).not.toThrow()
  })
})

describe('Phase 33 looks: the Admin panel', () => {
  it('saves the portal default and reports it back so the open portal switches at once', async () => {
    const saved = installFetch('sentinel_light')
    const onSaved = vi.fn()
    const user = userEvent.setup()
    render(<AdminPage onOpenRegistry={() => undefined} onRefreshStatus={() => undefined} portalLook="sentinel_light" onPortalLookSaved={onSaved} />)
    const group = await screen.findByRole('radiogroup', { name: 'Portal default look' })
    expect(screen.getByRole('radio', { name: /Sentinel light/ })).toHaveAttribute('aria-checked', 'true')
    expect(group).toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: /Operator console/ }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith('operator_console'))
    expect(saved).toEqual(['operator_console'])
    expect(await screen.findByText(/Portal look set to Operator console/)).toBeInTheDocument()
  })

  it('does not save again when the chosen look is already the default', async () => {
    const saved = installFetch('sentinel_light')
    const user = userEvent.setup()
    render(<AdminPage onOpenRegistry={() => undefined} onRefreshStatus={() => undefined} portalLook="sentinel_light" />)
    await user.click(await screen.findByRole('radio', { name: /Sentinel light/ }))
    expect(saved).toEqual([])
  })
})

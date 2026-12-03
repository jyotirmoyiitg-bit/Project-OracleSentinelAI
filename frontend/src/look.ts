/*
 * Phase 33: portal looks. The administrator sets the portal default (portal_look, returned by
 * GET /api/v1/auth/session). Each user can choose another look; that choice is kept in this
 * browser only. See Phase_33_Portal_Looks.md, section 5.
 */

export const LOOKS = [
  { id: 'sentinel_light', label: 'Sentinel light', note: 'White cards, indigo accent' },
  { id: 'operator_console', label: 'Operator console', note: 'Dark, monospace, green readings' },
] as const

export type Look = typeof LOOKS[number]['id']

const CHOICE_KEY = 'sentinel.look'
const DEFAULT_KEY = 'sentinel.look.default'
const THEME_COLOUR: Record<Look, string> = { sentinel_light: '#f5f7fb', operator_console: '#0c0e0c' }

export function isLook(value: unknown): value is Look {
  return LOOKS.some((look) => look.id === value)
}

export function lookLabel(look: Look): string {
  return LOOKS.find((item) => item.id === look)?.label ?? look
}

function read(key: string): Look | null {
  try {
    const value = window.localStorage.getItem(key)
    return isLook(value) ? value : null
  } catch {
    return null
  }
}

function write(key: string, value: Look | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    // Blocked storage: the choice lasts until the page is reloaded.
  }
}

/** The user's own choice in this browser, or null to follow the portal default. */
export function storedLook(): Look | null {
  return read(CHOICE_KEY)
}

export function setStoredLook(look: Look | null): void {
  write(CHOICE_KEY, look)
}

/** The portal default last seen, used before the session answers so the page does not flash. */
export function rememberedDefault(): Look {
  return read(DEFAULT_KEY) ?? 'sentinel_light'
}

export function rememberDefault(look: Look): void {
  write(DEFAULT_KEY, look)
}

export function effectiveLook(choice: Look | null, portalDefault: Look): Look {
  return choice ?? portalDefault
}

/** Sentinel light runs the stylesheets as written, so it removes the attribute. */
export function applyLook(look: Look): void {
  const root = document.documentElement
  if (look === 'sentinel_light') root.removeAttribute('data-look')
  else root.setAttribute('data-look', look)
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLOUR[look])
}

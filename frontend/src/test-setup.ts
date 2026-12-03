import { beforeEach, vi } from 'vitest'
import '@testing-library/jest-dom/vitest'
import { forgetReadings } from './readingCache'

// Phase 32: kept readings live in module memory; every test starts without them.
beforeEach(() => forgetReadings())

class TestResizeObserver implements ResizeObserver {
  constructor(private readonly callback: ResizeObserverCallback) {}

  observe(target: Element) {
    this.callback([{
      target,
      contentRect: { width: 800, height: 220, x: 0, y: 0, top: 0, right: 800, bottom: 220, left: 0, toJSON: () => ({}) },
    } as ResizeObserverEntry], this)
  }

  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = TestResizeObserver

// Every test sees a full license unless it sets its own with vi.mocked(getLicense). The backend enforces the key; the
// portal only shows or hides sections.
vi.mock('./api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api')>()
  const { testLicense } = await import('./testLicense')
  // No database hosts ACBS unless a test says so, so the ACBS EOD tab stays off and asks nothing else.
  const notAcbs = (id: string) => ({
    database_id: id, status: 'not_acbs', hosts_acbs: false, show_tab: false, message: 'No BSDTADLS schema.', version: '',
    major_version: '', minor_version: '', service_pack: '', build_number: '', readable_tables: [], missing_tables: [],
    checked_at: null, check_error: null, error_log: { configured: false, path: null, roots: null, can_set: false, changed_by: null },
    detail: false,
  })
  return {
    ...actual,
    getLicense: vi.fn(() => Promise.resolve(testLicense())),
    getAcbsStatus: vi.fn((id: string) => Promise.resolve(notAcbs(id))),
  }
})
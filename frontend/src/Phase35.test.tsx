import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { CpuModelPanel } from './AdminCpuModel'
import type { ChatMessage, ChatThread } from './types'

const thread: ChatThread = {
  id: 'thread-1', scope_type: 'fleet', scope_id: null, provider: 'local', model: 'qwen2.5-coder-3b-instruct-q4_k_m (CPU)',
  llm_enabled: true, disclosure: 'Evidence stays on this computer.',
  guided_commands: [{ label: 'FRA status', prompt: 'What is the fast recovery area status?' }],
}

const codeAnswer: ChatMessage = {
  id: 'message-1', role: 'assistant',
  content: 'USERS is 96 percent used.',
  answer: {
    kind: 'code', summary: 'USERS is 96 percent used.\n\nWhat stands out:\n- USERS 96 percent used', confidence: 'high',
    limitations: 'The CPU model did not answer within 25 seconds, so Sentinel composed this answer from the evidence.',
    next_steps: ['Open StorageDB to see every tablespace against its autoextend maximum.'],
    verdict: null, reading: [], citation_note: '', evidence_lines: [], notes: ['cpu_timeout'],
  },
  citations: [], tools: [], provider: 'local', model: 'qwen2.5-coder-3b-instruct-q4_k_m (CPU)', llm_used: false,
  provider_status: 'code', guided_commands: thread.guided_commands,
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function stream(message: ChatMessage) {
  const body = `event: message\ndata: ${JSON.stringify(message)}\n\nevent: done\ndata: {"message_id":"${message.id}"}\n\n`
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Phase 35 code answers in the copilot', () => {
  beforeEach(() => {
    window.location.hash = '#/copilot'
  })

  it('labels a code answer and offers to wait for the CPU model, sending slow: true', async () => {
    const bodies: Record<string, unknown>[] = []
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/portal-notifications')) return Promise.resolve(json({ items: [], total: 0, unread_count: 0, page: 1, page_size: 10 }))
      if (url.includes('page_size=100') && url.includes('/databases')) return Promise.resolve(json({ items: [], total: 0, page: 1, page_size: 100, environments: [] }))
      if (url.endsWith('/api/v1/chat/threads') && init?.method === 'POST') return Promise.resolve(json(thread))
      if (url.includes('/api/v1/chat/threads/thread-1/messages')) {
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>)
        return Promise.resolve(stream({ ...codeAnswer, id: `message-${bodies.length}` }))
      }
      return Promise.resolve(json({ detail: 'not found' }, 404))
    }))
    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByText('Local CPU model · qwen2.5-coder-3b-instruct-q4_k_m')).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Ask the copilot' }), 'How full is USERS?')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Code answer')).toBeInTheDocument()
    expect(screen.getByText(/did not answer within 25 seconds/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Ask the CPU model again (slow)' }))
    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies[0]).toEqual({ content: 'How full is USERS?' })
    expect(bodies[1]).toEqual({ content: 'How full is USERS?', slow: true })
  })
})

describe('Phase 35 Admin, Local CPU model', () => {
  it('lists the verified and wrong files and imports from a folder', async () => {
    const posted: { url: string; body: unknown }[] = []
    const status = {
      local_llm: 'code', runtime: 'llama_cpp', model_file: 'qwen2.5-coder-3b-instruct-q4_k_m.gguf',
      embed_file: 'nomic-embed-text-v1.5.Q8_0.gguf', threads: 7, context: 4096, answer_seconds: 25, last_error: '',
      processes: {},
      files: {
        folder: 'D:\\Sentinel\\models', manifest: true, message: '1 file(s) missing or different from the manifest.', ready: {},
        files: [
          { name: 'llama.cpp/llama-server.exe', role: 'runtime', size: 5_000_000, state: 'verified', expected: '' },
          { name: 'qwen2.5-coder-3b-instruct-q4_k_m.gguf', role: 'model', size: 2_100_000_000, state: 'wrong_hash', expected: '' },
        ],
      },
      import: { state: 'idle', message: '', current: '', copied_bytes: 0, total_bytes: 0 },
    }
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (init?.method === 'POST') {
        posted.push({ url, body: init.body ? JSON.parse(String(init.body)) : null })
        return Promise.resolve(json({ state: 'running' }))
      }
      if (url.endsWith('/api/v1/admin/cpu-model')) return Promise.resolve(json(status))
      return Promise.resolve(json({ detail: 'not found' }, 404))
    }))
    const user = userEvent.setup()
    render(<CpuModelPanel />)
    expect(await screen.findByText('Code answers (LOCAL_LLM=code)')).toBeInTheDocument()
    expect(screen.getByText('Wrong SHA-256')).toBeInTheDocument()
    expect(screen.getByText('2.0 GB')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Test' })).toBeDisabled()
    await user.type(screen.getByLabelText(/Import from folder/), 'E:\\sentinel-cpu-model')
    await user.click(screen.getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(posted).toEqual([{ url: '/api/v1/admin/cpu-model/import', body: { folder: 'E:\\sentinel-cpu-model' } }]))
    expect(await screen.findByText('Copying and checking the files.')).toBeInTheDocument()
  })
})

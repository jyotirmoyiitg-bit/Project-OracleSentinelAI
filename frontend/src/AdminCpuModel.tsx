import { useCallback, useEffect, useState } from 'react'
import { ApiError, cpuModelAction, getCpuModel, importCpuModel, testCpuModel, type CpuModelStatus } from './api'

/*
 * Phase 35: the local CPU model (llama.cpp's llama-server) for LOCAL_LLM=code. The target has no internet, so the
 * files are copied in by hand and imported here; each is checked against the SHA-256 in manifest.json.
 * The copilot answers in code without it; the model only improves answers that it returns in time.
 */

const FILE_STATE: Record<string, string> = {
  verified: 'Verified', unchecked: 'Present (size checked)', missing: 'Missing', wrong_size: 'Wrong size', wrong_hash: 'Wrong SHA-256',
}

function size(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(0)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

export function CpuModelPanel() {
  const [status, setStatus] = useState<CpuModelStatus | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [folder, setFolder] = useState('')

  const load = useCallback((signal?: AbortSignal) => {
    getCpuModel(signal).then(setStatus).catch((reason: unknown) => {
      if (reason instanceof DOMException && reason.name === 'AbortError') return
      setError(reason instanceof ApiError ? reason.message : 'Could not read the CPU model status.')
    })
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  useEffect(() => {
    if (status?.import.state !== 'running') return
    const timer = window.setInterval(() => load(), 1500)
    return () => window.clearInterval(timer)
  }, [status?.import.state, load])

  async function run(name: string, action: () => Promise<string>) {
    setBusy(name); setError(''); setNotice('')
    try {
      setNotice(await action())
      load()
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'The action failed.')
    } finally {
      setBusy('')
    }
  }

  const chat = status?.processes.chat
  const codeMode = status?.local_llm === 'code'
  return (
    <section className="cpu-panel" aria-labelledby="cpu-title">
      <h2 id="cpu-title">Local CPU model</h2>
      <p>
        With <code>LOCAL_LLM=code</code> the copilot answers from the evidence in code, without any model. When the
        llama.cpp program and a model file are in place, it may improve an answer that it returns within {status?.answer_seconds ?? 25} seconds.
      </p>
      {error && <div className="inline-error" role="alert">{error}</div>}
      {notice && <p className="cpu-notice" role="status">{notice}</p>}
      {status && (
        <>
          <dl className="cpu-facts">
            <div><dt>Mode</dt><dd>{codeMode ? 'Code answers (LOCAL_LLM=code)' : 'Ollama (LOCAL_LLM=ollama)'}</dd></div>
            <div><dt>Model program</dt><dd>{status.runtime === 'none' ? 'Not allowed (CODE_LLM_RUNTIME=none)' : 'llama.cpp llama-server'}</dd></div>
            <div><dt>Chat model</dt><dd>{status.model_file}</dd></div>
            <div><dt>Embedding model</dt><dd>{status.embed_file || 'None (word hashing)'}</dd></div>
            <div><dt>Running</dt><dd>{chat?.running ? `${chat.ready ? 'Ready' : 'Loading'} on port ${chat.port}${chat.memory_mb ? `, ${chat.memory_mb} MB RAM` : ''}` : 'No'}</dd></div>
            <div><dt>Threads, context</dt><dd>{status.threads} threads, {status.context} tokens</dd></div>
          </dl>
          {!codeMode && <p className="cpu-warning">The CPU model is used only with LOCAL_LLM=code (Admin, Configuration, Local CPU model).</p>}
          {status.last_error && <p className="cpu-warning">{status.last_error}</p>}
          <h3>Files in {status.files.folder}</h3>
          {!status.files.manifest ? (
            <p className="cpu-warning">{status.files.message}</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table cpu-files">
                <thead><tr><th>File</th><th>Role</th><th>Size</th><th>State</th></tr></thead>
                <tbody>
                  {status.files.files.map((file) => (
                    <tr key={file.name} className={file.state === 'verified' || file.state === 'unchecked' ? '' : 'cpu-file-bad'}>
                      <td>{file.name}</td><td>{file.role}</td><td>{size(file.size)}</td><td>{FILE_STATE[file.state] ?? file.state}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <form className="cpu-import" onSubmit={(event) => {
            event.preventDefault()
            void run('import', async () => { await importCpuModel(folder); return 'Copying and checking the files.' })
          }}>
            <label>Import from folder (USB or share, holding manifest.json)
              <input value={folder} placeholder="E:\sentinel-cpu-model" onChange={(event) => setFolder(event.target.value)} />
            </label>
            <button className="button" type="submit" disabled={busy !== '' || !folder.trim() || status.import.state === 'running'}>Import</button>
          </form>
          {status.import.state !== 'idle' && (
            <p className={`cpu-import-state cpu-import-${status.import.state}`} role="status">
              {status.import.state === 'running'
                ? `Copying ${status.import.current} (${size(status.import.copied_bytes)} of ${size(status.import.total_bytes)})`
                : status.import.message}
            </p>
          )}
          <div className="cpu-actions">
            <button className="button" type="button" disabled={busy !== ''} onClick={() => { void run('verify', async () => {
              const result = await cpuModelAction('verify'); return String(result.message ?? 'Checked.')
            }) }}>{busy === 'verify' ? 'Checking…' : 'Check files (SHA-256)'}</button>
            <button className="button button-primary" type="button" disabled={busy !== '' || !codeMode || status.runtime === 'none'} onClick={() => { void run('start', async () => {
              await cpuModelAction('start'); return 'Starting the CPU model. It is ready when the status says Ready.'
            }) }}>{busy === 'start' ? 'Starting…' : 'Start'}</button>
            <button className="button" type="button" disabled={busy !== '' || !chat?.running} onClick={() => { void run('stop', async () => {
              await cpuModelAction('stop'); return 'Stopped.'
            }) }}>Stop</button>
            <button className="button" type="button" disabled={busy !== '' || !chat?.ready} onClick={() => { void run('test', async () => {
              const result = await testCpuModel()
              return `Answered in ${result.seconds} s, ${result.tokens_per_second} tokens per second.`
            }) }}>{busy === 'test' ? 'Testing…' : 'Test'}</button>
          </div>
          {chat && chat.last_lines.length > 0 && (
            <details className="cpu-log">
              <summary>Last lines from llama-server</summary>
              <pre>{chat.last_lines.join('\n')}</pre>
            </details>
          )}
        </>
      )}
    </section>
  )
}

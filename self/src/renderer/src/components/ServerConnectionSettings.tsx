import { useEffect, useState, type FormEvent } from 'react'
import { Server } from 'lucide-react'

/** Desktop only: run this app as a window onto a TranscendenceOS server, or back on the local workspace. */
export function ServerConnectionSettings() {
  const shell = window.transcendenceShell
  const serverMode = window.transcendence.runtime.kind === 'web'
  const [saved, setSaved] = useState<{ url?: string; enabled: boolean }>()
  const [url, setUrl] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void shell?.server().then((current) => { setSaved(current); setUrl(current.url ?? '') }).catch(() => undefined)
  }, [shell])

  if (!shell) return null

  async function connect(event: FormEvent): Promise<void> {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await shell!.connectServer(url)
      if (result.ok) setMessage(`${result.message ?? 'Connected'}. Restarting into server mode…`)
      else setError(result.message ?? 'Could not connect to that server.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="h-group" id="server-connection">
      <h2 className="h-group-title">Server connection</h2>
      <div className="h-list">
        {serverMode ? (
          <div className="h-row">
            <div className="h-row-label">
              <b>Connected to {saved?.url ? new URL(saved.url).host : 'your server'}</b>
              <span>This window shows your server account. The local workspace on this PC is untouched; switch back any time.</span>
            </div>
            <div className="h-row-ctl"><button type="button" className="h-btn" onClick={() => void shell.useLocalWorkspace()}>Use local workspace</button></div>
          </div>
        ) : (
          <form className="h-row is-stacked" onSubmit={(event) => void connect(event)}>
            <div className="h-row-label">
              <b>Use a TranscendenceOS server</b>
              <span>Sign in to your server account to use organizations and sync across devices. The HUD, activity tracking and God Mode stay with the local workspace; you can switch back from the tray icon.</span>
            </div>
            <div className="h-inline">
              <span className="h-avatar" style={{ background: 'rgb(var(--fg-rgb) / .08)', color: 'var(--text)' }}><Server size={14} /></span>
              <input className="h-input" style={{ flex: 1, minWidth: 220 }} value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://os.example.com" aria-label="Server address" required />
              <button type="submit" className="h-btn is-primary" disabled={busy || !url.trim()}>{busy ? 'Checking…' : 'Connect'}</button>
            </div>
            {message && <span className="h-badge is-good">{message}</span>}
            {error && <p className="h-error" role="alert">{error}</p>}
          </form>
        )}
      </div>
    </section>
  )
}

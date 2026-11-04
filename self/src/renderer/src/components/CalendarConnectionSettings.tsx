import { useEffect, useState } from 'react'
import type { HudSnapshot } from '@shared/contracts'
import { holefmShell } from '../platform/web-transport'
import { Button, Card } from './ui'

export function CalendarConnectionSettings() {
  const [calendar, setCalendar] = useState<HudSnapshot['calendar']>()
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const native = window.transcendence.runtime.kind === 'desktop' || Boolean(holefmShell()?.calendar)
  useEffect(() => {
    let active = true
    const load = (): void => {
      void window.transcendence.hud.getSnapshot().then((snapshot) => { if (active) setCalendar(snapshot.calendar) }).catch(() => undefined)
    }
    load()
    const unsubscribe = window.transcendence.googleCalendar.onChanged(load)
    const timer = window.setInterval(load, 30_000)
    return () => { active = false; unsubscribe(); window.clearInterval(timer) }
  }, [])

  async function action(operation: () => Promise<HudSnapshot['calendar']>): Promise<void> {
    setBusy(true); setNotice('')
    try { setCalendar(await operation()) } catch (error) { setNotice(error instanceof Error ? error.message : 'Calendar could not complete this action.') }
    finally { setBusy(false) }
  }
  const connected = calendar && ['connected', 'offline', 'reauthorization_required'].includes(calendar.status)
  return <Card className="section-card">
    <div className="card-heading"><h2>Google Calendar</h2><span>{calendar?.status.replaceAll('_', ' ') ?? 'Loading…'}</span></div>
    <p>Your agenda and Calendar tasks appear in the HUD and War Map. Keep hole.fm open on the connected computer to sync. Google credentials stay on that computer.</p>
    {calendar?.message && <p>{calendar.message}</p>}
    {!native && !connected && <p>Open the latest hole.fm desktop app and choose “Connect this computer” in Self → Settings.</p>}
    {notice && <div className="notice" role="status">{notice}</div>}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
      {native && <Button disabled={busy} onClick={() => void action(() => window.transcendence.googleCalendar.connect())}>Connect this computer</Button>}
      {native && <Button variant="secondary" disabled={busy} onClick={() => void action(() => window.transcendence.googleCalendar.importCredentials())}>Import Google credentials</Button>}
      {connected && <Button variant="secondary" disabled={busy} onClick={() => void action(() => window.transcendence.googleCalendar.refresh())}>Refresh Calendar</Button>}
      {connected && <Button variant="secondary" disabled={busy} onClick={() => void action(() => window.transcendence.googleCalendar.disconnect())}>Disconnect Calendar</Button>}
    </div>
    {calendar && calendar.calendars.length > 0 && <div className="stack-list">{calendar.calendars.map((item) => <label key={item.id} className="checkbox-label">
      <input type="checkbox" checked={item.selected} disabled={busy} onChange={(event) => {
        const selected = calendar.calendars.filter((choice) => choice.selected).map((choice) => choice.id)
        const ids = event.target.checked ? [...new Set([...selected, item.id])] : selected.filter((id) => id !== item.id)
        void action(() => window.transcendence.googleCalendar.setSelectedCalendarIds(ids))
      }} /> {item.summary}{item.primary ? ' · Primary' : ''}
    </label>)}</div>}
    {calendar?.lastSyncedAt && <small>Last synced {new Date(calendar.lastSyncedAt).toLocaleString()}</small>}
  </Card>
}

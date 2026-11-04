import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { holefmShell, restoreFromBytes } from '../platform/web-transport'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  DatabaseBackup,
  Download,
  Globe2,
  KeyRound,
  Music2,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  Trash2,
  Upload
} from 'lucide-react'
import type { AccountingSyncStatus, BrowserViewState, CoachResponse, EntityRecord, NotionDataSource, NotionSyncReview, SoundtrackState, TimeTrackingSettings } from '@shared/contracts'
import { COMPANY_DATABASE_IDS, type CompanyDatabaseId } from '@shared/company'
import { localDateKey } from '@shared/dates'
import { CALENDAR_TASK_IMPORT_FROM_SETTING } from '@shared/planning-period'
import { useBootstrap, useEntities, useWorkspace } from '../hooks'
import { Button, Card, Empty, ErrorNotice, Field, PageHeader, StatusBadge, TextArea } from '../components/ui'
import { AppearancePreferences } from '../components/AppearancePreferences'
import { ServerConnectionSettings } from '../components/ServerConnectionSettings'
import { CalendarConnectionSettings } from '../components/CalendarConnectionSettings'
import { useServerSession } from '../platform/session-context'
import { Link } from 'react-router-dom'

export function IdeaQuarantinePage() {
  const ideas = useEntities('ideas')

  async function add(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await ideas.save({
      id: `idea_${crypto.randomUUID()}`,
      title: String(data.get('title')),
      claimedUpside: String(data.get('claimedUpside')),
      evidenceNeeded: String(data.get('evidenceNeeded')),
      capturedAt: new Date().toISOString(),
      reviewAt: 'weekly_floor_review',
      status: 'quarantined'
    })
    event.currentTarget.reset()
  }

  return (
    <>
      <PageHeader
        eyebrow="IDEA QUARANTINE"
        title="Capture the idea without letting it hijack today"
        description="Quarantined ideas can only become active strategy during Weekly Floor Review."
      />
      <Card className="section-card">
        <form className="inline-form" onSubmit={(event) => void add(event)}>
          <input name="title" placeholder="Idea" required />
          <input name="claimedUpside" placeholder="Claimed upside" required />
          <input name="evidenceNeeded" placeholder="Evidence needed before activation" required />
          <Button type="submit">Quarantine idea</Button>
        </form>
      </Card>
      <div className="stack-list">
        {ideas.records.map((idea) => (
          <Card key={idea.id}>
            <div className="card-heading">
              <h2>{String(idea.title)}</h2>
              <StatusBadge tone="warning">{String(idea.status)}</StatusBadge>
            </div>
            <p>{String(idea.claimedUpside)}</p>
            <small>Evidence required: {String(idea.evidenceNeeded)}</small>
          </Card>
        ))}
      </div>
    </>
  )
}

export function DoctrinePage() {
  const docs = useEntities('doctrineDocs')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<(typeof docs.records)[number]>()
  const [importStatus, setImportStatus] = useState('')
  const [searchIds, setSearchIds] = useState<string[]>()
  const filtered = useMemo(
    () =>
      docs.records.filter((doc) =>
        query.trim() && searchIds
          ? searchIds.includes(doc.id)
          : `${String(doc.title)} ${String(doc.summary)} ${String(doc.content)}`.toLowerCase().includes(query.toLowerCase())
      ),
    [docs.records, query, searchIds]
  )

  useEffect(() => {
    let active = true
    if (!query.trim()) return
    const timer = window.setTimeout(() => {
      void window.transcendence.integrations.searchDoctrine(query).then((matches) => {
        if (active) setSearchIds(matches.map((match) => match.id))
      })
    }, 180)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [query])

  async function importPdf(): Promise<void> {
    const result = await window.transcendence.integrations.importDoctrinePdf()
    setImportStatus(result.imported ? `Imported ${result.imported} pages from ${result.title}.` : 'Import cancelled.')
    await docs.refetch()
  }

  return (
    <>
      <PageHeader
        eyebrow="DOCTRINE LIBRARY"
        title="Principles translated into operational rules"
        description="Structured doctrine ships with the app. User-imported PDFs remain local and are never bundled for redistribution."
        actions={
          <Button onClick={() => void importPdf()}>
            <Upload size={16} /> Import local PDF
          </Button>
        }
      />
      {importStatus && <div className="notice">{importStatus}</div>}
      <div className="doctrine-layout">
        <Card className="doctrine-index">
          <Field label="Search doctrine" value={query} onChange={(event) => setQuery(event.target.value)} />
          <div className="stack-list">
            {filtered.map((doc) => (
              <button className="doctrine-link" key={doc.id} onClick={() => setSelected(doc)}>
                <BookOpen size={17} />
                <div>
                  <strong>{String(doc.title)}</strong>
                  <span>{String(doc.category)}</span>
                </div>
              </button>
            ))}
          </div>
        </Card>
        <Card className="doctrine-document">
          {selected ? (
            <>
              <span className="eyebrow">{String(selected.sourceFileName)}</span>
              <h1>{String(selected.title)}</h1>
              <div className="markdown-text">{String(selected.content)}</div>
            </>
          ) : (
            <Empty>Select a doctrine document.</Empty>
          )}
        </Card>
      </div>
    </>
  )
}

export function BrowserHubPage() {
  const tabs = useEntities('browserTabs')
  const [state, setState] = useState<BrowserViewState>({ visible: false })
  const [url, setUrl] = useState('')

  useEffect(() => {
    const unsubscribe = window.transcendence.browser.onState(setState)
    void window.transcendence.browser.setLayout({ top: 210, left: 18, right: 18, bottom: 18 })
    return () => {
      unsubscribe()
      void window.transcendence.browser.setLayout({})
      void window.transcendence.browser.hide()
    }
  }, [])

  async function open(tabId: string): Promise<void> {
    const next = await window.transcendence.browser.show(tabId)
    setState(next)
    setUrl(next.url ?? '')
  }

  return (
    <>
      <PageHeader
        eyebrow="BUILT-IN BROWSER HUB"
        title="Controlled web execution"
        description="Remote content is isolated in Electron WebContentsView with Node disabled and navigation enforced in the main process."
      />
      <Card className="browser-controls">
        <div className="browser-toolbar">
          <Button variant="ghost" onClick={() => void window.transcendence.browser.back()}>
            <ArrowLeft size={17} />
          </Button>
          <Button variant="ghost" onClick={() => void window.transcendence.browser.forward()}>
            <ArrowRight size={17} />
          </Button>
          <Button variant="ghost" onClick={() => void window.transcendence.browser.reload()}>
            <RefreshCw size={17} />
          </Button>
          <input value={url} onChange={(event) => setUrl(event.target.value)} />
          <Button onClick={() => void window.transcendence.browser.navigate(url)}>Go</Button>
        </div>
        <div className="tab-strip">
          {tabs.records.map((tab) => (
            <Button key={tab.id} variant={state.tabId === tab.id ? 'primary' : 'secondary'} onClick={() => void open(tab.id)}>
              <Globe2 size={15} /> {String(tab.title)}
            </Button>
          ))}
        </div>
      </Card>
      {!state.visible && (
        <Card className="browser-placeholder">
          <Globe2 size={42} />
          <h2>Select a pinned tab</h2>
          <p>Attack Mode permits only configured allowlisted domains and logs blocked attempts as drift.</p>
        </Card>
      )}
    </>
  )
}

export function CoachPage() {
  const [input, setInput] = useState('')
  const [mode, setMode] = useState<'resistance' | 'night_review' | 'weekly_review' | 'mission'>('resistance')
  const [response, setResponse] = useState<CoachResponse>()
  const [error, setError] = useState<unknown>()
  const [loading, setLoading] = useState(false)

  async function submit(): Promise<void> {
    setLoading(true)
    setError(undefined)
    try {
      const result = await window.transcendence.integrations.coach({
        mode,
        input,
        context: { localDate: localDateKey() }
      })
      setResponse(result)
    } catch (cause) {
      setError(cause)
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="OPTIONAL GPT COACH"
        title="Advice without command authority"
        description="The offline coach always works. With an API key, Responses API Structured Outputs supplies the same strict response shape."
      />
      <div className="split-layout">
        <Card>
          <label className="field">
            <span>Coach mode</span>
            <select value={mode} onChange={(event) => setMode(event.target.value as typeof mode)}>
              <option value="resistance">Resistance diagnosis</option>
              <option value="night_review">Night review summary</option>
              <option value="weekly_review">Weekly floor diagnosis</option>
              <option value="mission">Mission suggestion</option>
            </select>
          </label>
          <TextArea
            label="Evidence and question"
            value={input}
            rows={12}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Describe the evidence, not just the feeling."
          />
          <Button disabled={!input || loading} onClick={() => void submit()}>
            <Send size={17} /> {loading ? 'Analyzing…' : 'Ask coach'}
          </Button>
          <ErrorNotice error={error} />
        </Card>
        <Card tone={response ? 'success' : 'default'}>
          {response ? (
            <>
              <div className="card-heading">
                <span className="eyebrow">{response.source} coach</span>
                <StatusBadge>{response.pattern}</StatusBadge>
              </div>
              <h2>{response.diagnosis}</h2>
              <div className="terminal-action">{response.recommendedAction}</div>
              <ul className="trace-list">
                {response.cautions.map((caution) => (
                  <li key={caution}>{caution}</li>
                ))}
              </ul>
            </>
          ) : (
            <Empty>The coach cannot unlock the day, skip floors, change strategy, or override restrictions.</Empty>
          )}
        </Card>
      </div>
    </>
  )
}

function TeamMemberName({ member, self, busy, onSave }: {
  member: { deviceId: string; deviceName: string }
  self: boolean
  busy: boolean
  onSave: (deviceId: string, name: string) => Promise<void>
}) {
  const [name, setName] = useState(member.deviceName)
  useEffect(() => setName(member.deviceName), [member.deviceName])
  return <label className="team-member-name"><span>{self ? 'You' : 'Teammate'}</span><input aria-label={`${self ? 'Your' : 'Teammate'} display name`} value={name} maxLength={40} disabled={busy} onChange={(event) => setName(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && name.trim() !== member.deviceName) void onSave(member.deviceId, name) }} /><button type="button" disabled={busy || !name.trim() || name.trim() === member.deviceName} onClick={() => void onSave(member.deviceId, name)}>Save</button></label>
}

/** On a server, teams are organizations: point there instead of Wi-Fi pairing. */
function OrganizationSettingsLink() {
  const session = useServerSession()
  const organization = session?.status.organization
  return (
    <section className="h-group">
      <h2 className="h-group-title">Team</h2>
      <div className="h-list">
        <div className="h-row">
          <div className="h-row-label">
            <b>{organization ? organization.name : 'No organization yet'}</b>
            <span>{organization ? `You are ${organization.role}. Items you mark Company sync to every member.` : 'Create or join an organization to share Company goals, KPIs, projects and tasks.'}</span>
          </div>
          <div className="h-row-ctl"><Link className="h-btn" to="/organization">{organization ? 'Manage organization' : 'Set up organization'}</Link></div>
        </div>
      </div>
    </section>
  )
}

function TeamSyncSettings() {
  if (window.transcendence.runtime.kind === 'web') return <OrganizationSettingsLink />
  return <WifiTeamSyncSettings />
}

function WifiTeamSyncSettings() {
  const [status, setStatus] = useState<AccountingSyncStatus>()
  const [members, setMembers] = useState<Array<{ deviceId: string; deviceName: string; role: string }>>([])
  const [code, setCode] = useState('')
  const [joinCode, setJoinCode] = useState('')
  const [databaseId, setDatabaseId] = useState<CompanyDatabaseId>('db_goals')
  const [records, setRecords] = useState<EntityRecord[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    const refresh = () => { void Promise.all([window.transcendence.company.status(), window.transcendence.company.members()]).then(([next, people]) => {
      if (active) { setStatus(next); setMembers(people); if (next.state === 'synced' && people.length > 1) { setCode(''); setJoinCode('') } }
    }).catch((error) => { if (active) setMessage(String(error)) }) }
    refresh()
    const unsubscribe = window.transcendence.company.onChanged(refresh)
    return () => { active = false; unsubscribe() }
  }, [])
  useEffect(() => {
    let active = true
    void window.transcendence.workspace.listRecords(databaseId).then((items) => { if (active) setRecords(items.filter((item) => item.companyScope !== 'company')) }).catch((error) => { if (active) setMessage(String(error)) })
    return () => { active = false }
  }, [databaseId])

  async function run(work: () => Promise<unknown>, done: string): Promise<void> {
    setBusy(true)
    setMessage('')
    try {
      await work()
      setStatus(await window.transcendence.company.status())
      setMembers(await window.transcendence.company.members())
      setMessage(done)
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) }
    finally { setBusy(false) }
  }

  async function share(): Promise<void> {
    if (!selectedId) return
    await run(() => window.transcendence.company.share(databaseId, selectedId), 'Shared with Company.')
    setRecords((current) => current.filter((item) => item.id !== selectedId))
    setSelectedId('')
  }

  return <Card className="team-sync-settings">
    <div className="card-heading"><div><span className="eyebrow">TEAM & SYNC</span><h2>One team pairing</h2></div><StatusBadge tone={status?.paired ? 'good' : 'neutral'}>{status?.paired ? 'Paired' : 'Local only'}</StatusBadge></div>
    <p>Pair each PC once for Company goals, inputs, metrics, projects, tasks and Accounting. Company changes sync automatically while both apps are running on the same Wi-Fi. Accounting still syncs only when Accounting opens or you press Sync now.</p>
    <div className="team-sync-actions"><Button disabled={busy} onClick={() => void run(async () => { const result = await window.transcendence.company.createPairingCode(); setCode(result.code) }, 'Keep this page open while the other PC enters the code.')}>Invite a PC</Button><Field label="Code from teammate" value={joinCode} onChange={(event) => setJoinCode(event.target.value.toUpperCase())} placeholder="XXXXX-XXXXX-XXXXX-XXXXX" /><Button variant="secondary" disabled={busy || joinCode.replace(/[^A-Z0-9]/g, '').length !== 20} onClick={() => void run(() => window.transcendence.company.joinPairing(joinCode), 'Looking for your teammate on this Wi-Fi.')}>Join team</Button><Button variant="secondary" disabled={busy || !status?.paired} onClick={() => void run(() => window.transcendence.company.openSync(), 'Looking for paired PCs.')}>Sync Company now</Button></div>
    {code && <div className="team-sync-code"><span>Give this code to the other PC</span><strong>{code}</strong><small>Valid for ten minutes. Keep Settings open.</small></div>}
    <div className="team-sync-members"><strong>Team members</strong>{members.map((member) => <TeamMemberName key={member.deviceId} member={member} self={member.deviceId === status?.deviceId} busy={busy} onSave={(deviceId, name) => run(() => window.transcendence.company.renameMember(deviceId, name), 'Display name saved. It will sync to the other PC.') } />)}</div>
    {status?.lastSyncAt && <small>Last Company sync: {new Date(status.lastSyncAt).toLocaleString()}</small>}
    {status?.message && <small>{status.message}</small>}
    <div className="team-sync-share"><strong>Share an existing item</strong><select aria-label="Item type" value={databaseId} onChange={(event) => { setDatabaseId(event.target.value as CompanyDatabaseId); setSelectedId('') }}>{COMPANY_DATABASE_IDS.map((id) => <option key={id} value={id}>{id.replace('db_', '').replaceAll('_', ' ')}</option>)}</select><select aria-label="Item to share" value={selectedId} onChange={(event) => setSelectedId(event.target.value)}><option value="">Choose a personal item</option>{records.map((record) => <option key={record.id} value={record.id}>{String(record.title ?? record.id)}</option>)}</select><Button variant="secondary" disabled={busy || !selectedId} onClick={() => void share().catch((error) => setMessage(String(error)))}>Share selected</Button></div>
    {status?.paired && <Button variant="danger" disabled={busy} onClick={() => { if (window.confirm('Remove team pairing from this PC? Existing local data remains, but Company and Accounting will stop syncing until paired again.')) void run(() => window.transcendence.company.revokePeer(), 'Team pairing removed from this PC.') }}>Remove team pairing</Button>}
    {message && <p role="status">{message}</p>}
  </Card>
}

export function SettingsPage() {
  const bootstrap = useBootstrap()
  const [openAiKey, setOpenAiKey] = useState('')
  const [notionKey, setNotionKey] = useState('')
  const [status, setStatus] = useState('')
  const [trackingSettings, setTrackingSettings] = useState<TimeTrackingSettings>()
  const [soundtrack, setSoundtrack] = useState<SoundtrackState>()
  const settings = bootstrap.data?.settings
  const [calendarImportFromDraft, setCalendarImportFromDraft] = useState<string | null>(null)
  const calendarImportFrom = calendarImportFromDraft ?? settings?.[CALENDAR_TASK_IMPORT_FROM_SETTING] ?? ''

  useEffect(() => {
    void window.transcendence.timeTracking.getSettings().then(setTrackingSettings)
    void window.transcendence.soundtrack.state().then(setSoundtrack)
    return window.transcendence.soundtrack.onChanged(setSoundtrack)
  }, [])

  async function importSoundtracks(): Promise<void> {
    try {
      const next = await window.transcendence.soundtrack.importMp3()
      setSoundtrack(next)
      setStatus(next.tracks.length ? `${next.tracks.length} soundtrack${next.tracks.length === 1 ? '' : 's'} ready.` : 'No MP3s selected.')
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'Could not add those MP3s.')
    }
  }

  async function removeSoundtrack(trackId: string, title: string): Promise<void> {
    if (!window.confirm(`Remove “${title}” from TranscendenceOS? The original MP3 file will not be deleted.`)) return
    try {
      setSoundtrack(await window.transcendence.soundtrack.remove(trackId))
      setStatus('Soundtrack removed. The original MP3 was left untouched.')
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'Could not remove that soundtrack.')
    }
  }

  async function setGodModeExitDifficulty(difficulty: 1 | 2 | 3): Promise<void> {
    try {
      setTrackingSettings(await window.transcendence.timeTracking.setSettings({ godModeExitDifficulty: difficulty }))
      setStatus(`God Mode exit difficulty set to Level ${difficulty}.`)
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'Could not change God Mode difficulty.')
    }
  }

  async function saveGeneral(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await window.transcendence.settings.set('timezone', String(data.get('timezone')))
    await window.transcendence.settings.set('openai_model', String(data.get('openaiModel')))
    setStatus('General settings saved.')
    await bootstrap.refetch()
  }

  async function saveSecrets(): Promise<void> {
    if (openAiKey) await window.transcendence.settings.setSecret('openai_api_key', openAiKey)
    if (notionKey) await window.transcendence.settings.setSecret('notion_api_key', notionKey)
    setOpenAiKey('')
    setNotionKey('')
    setStatus(window.transcendence.runtime.kind === 'web' ? 'Integration credentials encrypted on the server.' : 'Integration credentials encrypted with the operating system credential store.')
  }

  return (
    <>
      <PageHeader
        eyebrow="SYSTEM SETTINGS"
        title="Settings"
        description="Appearance, team, integrations and data. Everything works without OpenAI or Notion credentials."
      />
      <AppearancePreferences />
      <TeamSyncSettings />
      <ServerConnectionSettings />
      <CalendarConnectionSettings />
      <Card>
        <div className="card-heading"><div><span className="eyebrow">WAR MAP</span><h2>Calendar task import</h2></div></div>
        <p>Show priority-colored Calendar tasks from this date onward. Earlier imported tasks stay saved for history and can reappear if you move this date back.</p>
        <label>Import from <input type="date" value={calendarImportFrom} onChange={(event) => setCalendarImportFromDraft(event.target.value)} /></label>
        <Button disabled={!calendarImportFrom || calendarImportFrom === settings?.[CALENDAR_TASK_IMPORT_FROM_SETTING]} onClick={() => void (async () => {
          try {
            await window.transcendence.settings.set(CALENDAR_TASK_IMPORT_FROM_SETTING, calendarImportFrom)
            await bootstrap.refetch()
            setCalendarImportFromDraft(null)
            setStatus(`Calendar tasks now show from ${calendarImportFrom}.`)
          } catch (caught) { setStatus(caught instanceof Error ? caught.message : 'Could not save Calendar import date.') }
        })()}>Save import date</Button>
      </Card>
      <div className="settings-grid">
        <Card className="god-mode-difficulty-card">
          <div className="card-heading">
            <div><span className="eyebrow">COMMITMENT FRICTION</span><h2>God Mode exit difficulty</h2></div>
            <StatusBadge>Level {trackingSettings?.godModeExitDifficulty ?? 1}</StatusBadge>
          </div>
          <p>Choose the surrender cost before activation. The selected level is snapshotted when Universal God Mode begins and cannot be weakened while it is active.</p>
          <div className="god-mode-difficulty-grid">
            <button className={(trackingSettings?.godModeExitDifficulty ?? 1) === 1 ? 'active' : ''} onClick={() => void setGodModeExitDifficulty(1)}><b>01</b><span><strong>Explicit</strong><small>Manually type GIVE UP.</small></span></button>
            <button className={trackingSettings?.godModeExitDifficulty === 2 ? 'active' : ''} onClick={() => void setGodModeExitDifficulty(2)}><b>02</b><span><strong>Reflection</strong><small>Manually write ten complete sentences about the assigned goal and why it matters.</small></span></button>
            <button className={trackingSettings?.godModeExitDifficulty === 3 ? 'active' : ''} onClick={() => void setGodModeExitDifficulty(3)}><b>03</b><span><strong>Vault</strong><small>Ten sentences plus the one-time 20-character password you wrote down at activation.</small></span></button>
          </div>
        </Card>
        <Card className="soundtrack-settings-card">
          <div className="card-heading">
            <div><span className="eyebrow">WORK SOUNDTRACK</span><h2>Local MP3 playlist</h2></div>
            <StatusBadge>{soundtrack?.tracks.length ?? 0} tracks</StatusBadge>
          </div>
          <p>Link local MP3s once, then control them from the three-line menu in the Ctrl+Alt+T timer. Tracks advance automatically and loop through the playlist.</p>
          <Button onClick={() => void importSoundtracks()}><Music2 size={16} /> Add MP3 files</Button>
          <small className="soundtrack-storage-note">Storage-light: TranscendenceOS links to the originals instead of copying them.</small>
          <div className="soundtrack-settings-list">
            {soundtrack?.tracks.map((track) => <article key={track.id} className={`${track.id === soundtrack.currentTrackId ? 'is-current' : ''}${!track.available ? ' is-missing' : ''}`}>
              <button type="button" disabled={!track.available} onClick={() => void window.transcendence.soundtrack.select(track.id, soundtrack.playing)}>
                <Music2 size={14} />
                <span><strong>{track.title}</strong><small>{track.available ? track.id === soundtrack.currentTrackId ? 'Current soundtrack' : track.fileName : 'File moved or unavailable'}</small></span>
              </button>
              <button type="button" aria-label={`Remove ${track.title}`} title="Remove from playlist" onClick={() => void removeSoundtrack(track.id, track.title)}><Trash2 size={14} /></button>
            </article>)}
            {!soundtrack?.tracks.length && <Empty>No soundtrack yet. Add one or several MP3 files.</Empty>}
          </div>
        </Card>
        <Card>
          <h2>General</h2>
          <form className="stack-form" onSubmit={(event) => void saveGeneral(event)}>
            <Field label="Timezone" name="timezone" defaultValue={settings?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone} />
            <Field label="OpenAI model" name="openaiModel" defaultValue={settings?.openai_model ?? 'gpt-5.5'} />
            <Button type="submit">
              <Save size={16} /> Save settings
            </Button>
          </form>
        </Card>
        <Card>
          <h2>Optional integration credentials</h2>
          <Field label="OpenAI API key" type="password" value={openAiKey} onChange={(event) => setOpenAiKey(event.target.value)} />
          <Field label="Notion internal integration token" type="password" value={notionKey} onChange={(event) => setNotionKey(event.target.value)} />
          <Button onClick={() => void saveSecrets()}>
            <KeyRound size={16} /> Encrypt and save
          </Button>
        </Card>
        <MoveFromThisComputer />
        <Card>
          <h2>Data resilience</h2>
          <Button variant="secondary" onClick={async () => setStatus((await window.transcendence.data.backup()) ? 'Backup saved.' : 'Backup cancelled.')}>
            <DatabaseBackup size={16} /> Back up SQLite
          </Button>
          <Button variant="secondary" onClick={async () => setStatus((await window.transcendence.data.exportJson()) ? 'JSON export saved.' : 'Export cancelled.')}>
            <Download size={16} /> Export all data
          </Button>
          <Button variant="danger" onClick={() => void window.transcendence.data.restore()}>
            <RotateCcw size={16} /> Restore backup
          </Button>
        </Card>
        <Card>
          <h2>Diagnostics</h2>
          <dl className="definition-list">
            <dt>Version</dt>
            <dd>{bootstrap.data?.diagnostics.appVersion}</dd>
            <dt>Platform</dt>
            <dd>{bootstrap.data?.diagnostics.platform}</dd>
            <dt>Migrations</dt>
            <dd>{bootstrap.data?.diagnostics.migrations}</dd>
            <dt>Database</dt>
            <dd className="break-text">{bootstrap.data?.diagnostics.databasePath}</dd>
          </dl>
        </Card>
      </div>
      {status && <div className="notice notice-success">{status}</div>}
    </>
  )
}

export function NotionIntegrationPage() {
  const workspace = useWorkspace()
  const [sources, setSources] = useState<NotionDataSource[]>([])
  const [reviews, setReviews] = useState<NotionSyncReview[]>([])
  const [databaseId, setDatabaseId] = useState('db_metrics')
  const [sourceId, setSourceId] = useState('')
  const [status, setStatus] = useState('Not connected yet.')
  const [error, setError] = useState<unknown>()
  async function run(action: () => Promise<void>): Promise<void> {
    setError(undefined)
    try { await action() } catch (cause) { setError(cause) }
  }
  return <>
    <PageHeader eyebrow="OPTIONAL NOTION CONNECTION" title="Controlled Notion data exchange" description="Push a selected TranscendenceOS database or review incoming changes when you choose. There is no background task sync." />
    <div className="settings-grid">
      <Card><h2>Connection</h2><p>{status}</p><Button onClick={() => void run(async () => { const result = await window.transcendence.integrations.notionStatus(); setStatus(`Connected to ${result.workspace ?? 'Notion'}.`) })}><KeyRound size={15} /> Test connection</Button><Button variant="secondary" onClick={() => void run(async () => { const result = await window.transcendence.integrations.notionDiscover(); setSources(result); setStatus(`Found ${result.length} shared data sources.`) })}><RefreshCw size={15} /> Discover data sources</Button><ErrorNotice error={error} /></Card>
      <Card><h2>Manual exchange</h2><p>Nothing moves until you press a button. Incoming changes remain in a review queue until you apply them.</p><label className="field"><span>Local database</span><select value={databaseId} onChange={(event) => setDatabaseId(event.target.value)}>{workspace.data?.databases.map((database) => <option key={database.id} value={database.id}>{database.name}</option>)}</select></label><label className="field"><span>Notion data source</span><select value={sourceId} onChange={(event) => setSourceId(event.target.value)}><option value="">Select discovered source</option>{sources.map((source) => <option key={source.id} value={source.id}>{source.title}</option>)}</select></label><Button disabled={!sourceId} onClick={() => void run(async () => { const result = await window.transcendence.integrations.notionPush(databaseId, sourceId); setStatus(`Pushed ${result.pushed} records to Notion.`) })}><Upload size={15} /> Push local records</Button><Button variant="secondary" disabled={!sourceId} onClick={() => void run(async () => { const result = await window.transcendence.integrations.notionReview(databaseId, sourceId); setReviews(result); setStatus(`Found ${result.length} incoming changes for review.`) })}><Download size={15} /> Review incoming changes</Button></Card>
    </div>
    <Card className="section-card"><h2>Incoming review queue</h2><div className="stack-list">{reviews.map((review) => <div className="list-row" key={review.id}><div><strong>{String(review.incoming.title)}</strong><span>{String(review.local?.title ?? 'New local record')} → {String(review.incoming.status ?? '')}</span></div><Button variant="secondary" onClick={() => void run(async () => { await window.transcendence.integrations.notionApply(review.id); setReviews((items) => items.filter((item) => item.id !== review.id)); setStatus('Reviewed Notion change applied locally.') })}>Apply reviewed change</Button></div>)}{!reviews.length && <Empty>No incoming changes are waiting for review.</Empty>}</div></Card>
  </>
}

/**
 * hole.fm desktop app only: bring the Transcendence OS data on this computer into this server account (owner 2026-10-15).
 * The app takes a consistent copy (the local app can stay open); the server replaces this account's workspace with it.
 * The data on the computer is never changed. Settings → Team (Company sharing) comes from the organization afterwards.
 */
function MoveFromThisComputer() {
  const shell = holefmShell()
  const [params] = useSearchParams()
  const [info, setInfo] = useState<{ found: boolean; size?: number; modified?: string }>()
  const [confirming, setConfirming] = useState(false)
  const [state, setState] = useState<'idle' | 'copying' | 'uploading' | 'done'>('idle')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!shell) return
    void shell.invoke('migrate:info').then((next) => {
      const found = next as { found: boolean; size?: number; modified?: string }
      setInfo(found)
      if (found.found && params.get('migrate') === '1') setConfirming(true)
    }).catch(() => setInfo({ found: false }))
  }, [shell, params])
  if (!shell || !info) return null
  const move = async (): Promise<void> => {
    setError(''); setConfirming(false)
    try {
      setState('copying')
      const copy = await shell.invoke('migrate:snapshot') as { name: string; bytes: Uint8Array }
      setState('uploading')
      await restoreFromBytes(copy.bytes, copy.name)
      setState('done')
      setTimeout(() => window.location.assign('/'), 2500)
    } catch (caught) { setState('idle'); setError(caught instanceof Error ? caught.message : 'Could not move the data.') }
  }
  const size = info.size ? `${Math.round(info.size / 1048576)} MB` : ''
  const changed = info.modified ? new Date(info.modified).toLocaleString() : ''
  return (
    <Card>
      <h2>Bring your data from this computer</h2>
      {!info.found
        ? <p>No Transcendence OS data was found on this computer.</p>
        : <>
          <p>Transcendence OS data on this computer{size ? `: ${size}` : ''}{changed ? `, last changed ${changed}` : ''}. Moving it replaces what is in this account now with that data: goals, KPIs, tasks, time tracking, sleep, accounting and everything else. The data on this computer is not changed.</p>
          <p>Afterwards, re-enter any API keys (Google, Notion, OpenAI) under Settings: keys saved on this computer only open here.</p>
          {state === 'idle' && !confirming && <Button onClick={() => setConfirming(true)}><Upload size={16} /> Move it to my account</Button>}
          {confirming && <div className="h-inline">
            <Button variant="danger" onClick={() => void move()}><Upload size={16} /> Replace my account's data</Button>
            <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
          </div>}
          {state === 'copying' && <p role="status">Taking a copy on this computer…</p>}
          {state === 'uploading' && <p role="status">Uploading and restoring… this can take a minute for a large workspace.</p>}
          {state === 'done' && <p role="status">Done. Reloading with your data…</p>}
        </>}
      {error && <p className="h-error" role="alert">{error}</p>}
    </Card>
  )
}

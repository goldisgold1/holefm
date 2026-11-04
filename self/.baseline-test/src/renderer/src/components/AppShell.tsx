import {
  BedDouble, Building2, CalendarDays, ChartNoAxesCombined, ChevronDown, ChevronLeft, ChevronRight, ChevronsUpDown,
  CircleDollarSign, Flame, Gauge, Home, Layers3, ListChecks, LogOut, Map, Minus, Moon, PanelLeft, Plus, Server,
  Settings, ShieldAlert, Sparkles, Sun, Sunrise, Swords, Target, Timer, Trophy, UserRound, WalletCards, type LucideIcon
} from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { QuickCaptureKind } from '@shared/contracts'
import { resolveScheme, useUiStore } from '../store'
import { usePreset, useWorkspace } from '../hooks'
import { avatarColor, initials, useServerSession } from '../platform/session-context'
import { BrandMark } from '../platform/ServerSession'
import { Button, ErrorNotice, Field, Modal, TextArea } from './ui'

type NavEntry = readonly [path: string, label: string, icon: LucideIcon]

const favoriteLinks: NavEntry[] = [
  ['/time', 'Time tracking', Timer],
  ['/performance', 'Performance', ChartNoAxesCombined],
  ['/priorities', 'Priority history', ListChecks],
  ['/drive', 'Why / Drive vacuum', Flame]
]

const workspaceLinks: NavEntry[] = [
  ['/', 'Dashboard', Home],
  ['/database/db_goals', 'Goals', Target],
  ['/database/db_input_goals', 'Input goals', Target],
  ['/tasks', 'War Map', ListChecks],
  ['/metrics', 'KPIs / Metrics', Gauge],
  ['/calendar', 'Calendar', CalendarDays]
]

const toolLinks: NavEntry[] = [
  ['/accounting', 'Accounting', WalletCards],
  ['/morning-routine', 'Morning routine', Sunrise],
  ['/leveling', 'Leveling', Trophy],
  ['/milestone-rewards', 'Milestone rewards', Map],
  ['/rewards', 'Rewards', CircleDollarSign],
  ['/fitness', 'Fitness', Gauge],
  ['/sleep', 'Sleep', BedDouble],
  ['/areas', 'Areas', ChartNoAxesCombined],
  ['/floors', 'Floors', Layers3],
  ['/identity', 'Identity', Sparkles],
  ['/resistance', 'Resistance', ShieldAlert],
  ['/settings', 'Settings', Settings]
]

const extraTitles: Record<string, string> = {
  '/organization': 'Organization',
  '/account': 'Account',
  '/admin': 'Server admin'
}

function pageTitle(pathname: string): string {
  const match = [...favoriteLinks, ...workspaceLinks, ...toolLinks].find(([path]) => path === pathname)
  if (match) return match[1]
  if (pathname.startsWith('/join/')) return 'Join organization'
  return extraTitles[pathname] ?? 'TranscendenceOS'
}

function readOpen(key: string): boolean {
  try { return localStorage.getItem(key) !== 'false' } catch { return true }
}

function rememberOpen(key: string, open: boolean): void {
  try { localStorage.setItem(key, String(open)) } catch { /* Keep the in-memory state only. */ }
}

function NavItem({ entry: [to, label, Icon], end }: { entry: NavEntry; end?: boolean }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => `h-nav${isActive ? ' active' : ''}`} title={label}>
      <Icon />
      <span className="h-nav-label">{label}</span>
    </NavLink>
  )
}

function NavSection({ id, label, entries }: { id: string; label: string; entries: NavEntry[] }) {
  const storageKey = `sidebar-${id}-open`
  const [open, setOpen] = useState(() => readOpen(storageKey))
  return (
    <>
      <div className="h-section-label">
        <button type="button" aria-expanded={open} onClick={() => setOpen((current) => { rememberOpen(storageKey, !current); return !current })}>
          {label}{open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        </button>
      </div>
      {open && <nav className="h-nav-list" aria-label={label}>{entries.map((entry) => <NavItem key={entry[0]} entry={entry} end={entry[0] === '/'} />)}</nav>}
    </>
  )
}

function AccountMenu() {
  const session = useServerSession()
  const [open, setOpen] = useState(false)
  const wrap = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (event: MouseEvent): void => { if (!wrap.current?.contains(event.target as Node)) setOpen(false) }
    window.addEventListener('mousedown', close)
    return () => window.removeEventListener('mousedown', close)
  }, [open])
  if (!session?.status.account) return null
  const { account } = session.status
  return (
    <div className="h-menu-wrap" ref={wrap}>
      <button type="button" className="h-topbar-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((value) => !value)} title={account.email}>
        <span className="h-avatar is-sm" style={{ background: avatarColor(account.email) }}>{initials(account.name)}</span>
      </button>
      {open && (
        <div className="h-menu" role="menu" onClick={() => setOpen(false)}>
          <div className="h-menu-head"><strong>{account.name}</strong><small>{account.email}</small></div>
          <NavLink className="h-menu-item" role="menuitem" to="/account"><UserRound />Account</NavLink>
          <NavLink className="h-menu-item" role="menuitem" to="/organization"><Building2 />Organization</NavLink>
          {account.role === 'admin' && <NavLink className="h-menu-item" role="menuitem" to="/admin"><Server />Server admin</NavLink>}
          <div className="h-menu-sep" />
          <button type="button" className="h-menu-item is-danger" role="menuitem" onClick={() => void session.signOut()}><LogOut />Sign out</button>
        </div>
      )}
    </div>
  )
}

export function AppShell() {
  const collapsed = useUiStore((state) => state.sidebarCollapsed)
  const toggleSidebar = useUiStore((state) => state.toggleSidebar)
  const drawerOpen = useUiStore((state) => state.drawerOpen)
  const setDrawerOpen = useUiStore((state) => state.setDrawerOpen)
  const attackMode = useUiStore((state) => state.attackMode)
  const setAttackMode = useUiStore((state) => state.setAttackMode)
  const scheme = useUiStore((state) => state.scheme)
  const setScheme = useUiStore((state) => state.setScheme)
  const godModeTheme = useUiStore((state) => state.godModeTheme)
  const location = useLocation()
  const queryClient = useQueryClient()
  const preset = usePreset()
  const workspace = useWorkspace()
  const session = useServerSession()
  const desktop = window.transcendence.runtime.kind === 'desktop'
  const [captureKind, setCaptureKind] = useState<QuickCaptureKind>()
  const [captureTitle, setCaptureTitle] = useState('')
  const [captureNote, setCaptureNote] = useState('')
  const [captureMetric, setCaptureMetric] = useState('')
  const [captureValue, setCaptureValue] = useState('')
  const [captureError, setCaptureError] = useState<unknown>()
  const [zoom, setZoom] = useState(1)
  const focus = useQuery({ queryKey: ['shell-focus'], queryFn: () => window.transcendence.focus.state(), refetchInterval: 60_000 })
  const focusRunning = focus.data?.active?.status === 'running'
  const organization = session?.status.organization

  useEffect(() => window.transcendence.focus.onChanged(() => void focus.refetch()), [focus])
  useEffect(() => {
    if (location.pathname !== '/browser') void window.transcendence.browser.hide().catch(() => undefined)
    setDrawerOpen(false)
  }, [location.pathname, setDrawerOpen])
  useEffect(() => {
    void window.transcendence.settings.set('celebration_theme_v1', godModeTheme).catch(() => undefined)
  }, [godModeTheme])
  useEffect(() => {
    void window.transcendence.zoom.get().then(setZoom).catch(() => undefined)
  }, [])

  async function changeZoom(delta: number): Promise<void> {
    const current = await window.transcendence.zoom.get().catch(() => zoom)
    setZoom(await window.transcendence.zoom.set(Number((current + delta).toFixed(2))))
  }

  async function toggleAttack(): Promise<void> {
    const next = !attackMode
    setAttackMode(next)
    await window.transcendence.browser.setAttackMode(next).catch(() => undefined)
  }

  function toggleNavigation(): void {
    if (window.matchMedia('(max-width: 860px)').matches) setDrawerOpen(!drawerOpen)
    else toggleSidebar()
  }

  async function saveCapture(): Promise<void> {
    if (!captureKind) return
    setCaptureError(undefined)
    try {
      await window.transcendence.execution.quickCapture(captureKind, {
        title: captureTitle,
        note: captureNote,
        successCondition: captureNote,
        metricId: captureMetric,
        value: Number(captureValue)
      })
      setCaptureKind(undefined)
      setCaptureTitle('')
      setCaptureNote('')
      setCaptureValue('')
      await queryClient.invalidateQueries()
    } catch (error) {
      setCaptureError(error)
    }
  }

  const resolved = resolveScheme(scheme)
  const workspaceName = String(workspace.data?.workspace.name ?? 'Self Transcendence')
  const shellClass = ['app-shell', 'h-app', collapsed && 'is-collapsed', drawerOpen && 'is-drawer-open', desktop && 'h-desktop'].filter(Boolean).join(' ')

  return (
    <div className={shellClass}>
      <div className="h-sidebar-scrim" onClick={() => setDrawerOpen(false)} />
      <aside className="h-sidebar" aria-label="Main navigation">
        <div className="h-brand">
          <span className="h-brand-mark" role="img" aria-label="TranscendenceOS"><BrandMark size={14} /></span>
          <span className="h-brand-name">{workspaceName}</span>
        </div>

        {session && (
          <>
            <div className="h-section-label">Organization</div>
            <NavLink to="/organization" className="h-org-switch" title={organization?.name ?? 'Create or join an organization'}>
              <span className="h-avatar" style={{ background: organization ? avatarColor(organization.id) : 'var(--panel3)' }}>
                {organization ? initials(organization.name) : <Plus size={12} />}
              </span>
              <strong>{organization?.name ?? 'Create organization'}</strong>
              <ChevronsUpDown size={14} />
            </NavLink>
          </>
        )}

        <div className="h-section-label">Favorites</div>
        <nav className="h-nav-list" aria-label="Favorites">
          {favoriteLinks.map((entry) => <NavItem key={entry[0]} entry={entry} />)}
        </nav>
        <NavSection id="workspace" label="Workspace" entries={workspaceLinks} />
        <NavSection id="tools" label="Tools" entries={toolLinks} />

        <div className="h-sidebar-foot">
          <div className="h-section-label">Quick capture</div>
          <button type="button" className="h-nav" onClick={() => setCaptureKind('resistance')}><ShieldAlert /><span className="h-nav-label">Log resistance</span></button>
          <button type="button" className="h-nav" onClick={() => setCaptureKind('metric')}><Gauge /><span className="h-nav-label">Log metric</span></button>
          <div className="h-why"><strong>Why you fight</strong><p>Freedom. Family. Impact.</p><small>Protect the floor. Ship content. Attack daily.</small></div>
        </div>
      </aside>

      <div className="h-col">
        <header className="h-topbar">
          <button type="button" className="h-topbar-btn" aria-label={collapsed ? 'Show sidebar' : 'Hide sidebar'} onClick={toggleNavigation}><PanelLeft size={16} /></button>
          <span className="h-crumb">{pageTitle(location.pathname)}</span>
          <span className="h-topbar-spacer" />
          {focusRunning && <span className="h-status is-live">Focus live</span>}
          {attackMode && <span className="h-status is-danger h-hide-mobile">Attack mode</span>}
          <button type="button" className="h-topbar-btn" aria-label={`Switch to ${resolved === 'dark' ? 'light' : 'dark'} mode`} title="Light / dark"
            onClick={() => setScheme(resolved === 'dark' ? 'light' : 'dark')}>
            {resolved === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </button>
          <div className="h-zoom h-hide-mobile" role="group" aria-label="Zoom">
            <button type="button" className="h-topbar-btn" aria-label="Zoom out" onClick={() => void changeZoom(-0.1)}><Minus size={14} /></button>
            <button type="button" className="h-topbar-btn" aria-label="Reset zoom" onClick={async () => setZoom(await window.transcendence.zoom.set(1))}>{Math.round(zoom * 100)}%</button>
            <button type="button" className="h-topbar-btn" aria-label="Zoom in" onClick={() => void changeZoom(0.1)}><Plus size={14} /></button>
          </div>
          <button type="button" className={`h-topbar-btn${attackMode ? ' is-on' : ''}`} onClick={() => void toggleAttack()} aria-pressed={attackMode}>
            <Swords size={14} /><span className="h-hide-mobile">{attackMode ? 'Exit attack' : 'Attack mode'}</span>
          </button>
          <AccountMenu />
        </header>
        <main className="h-stage">
          <div className="content">
            <Outlet />
          </div>
        </main>
      </div>

      <Modal open={Boolean(captureKind)} onOpenChange={(open) => !open && setCaptureKind(undefined)} title={`Quick capture: ${captureKind?.replaceAll('_', ' ') ?? ''}`} description="Capture it without leaving what you're doing.">
        <div className="stack-form">
          {captureKind === 'metric' ? <>
            <label className="field"><span>Metric</span><select value={captureMetric} onChange={(event) => setCaptureMetric(event.target.value)}><option value="">Select metric</option>{preset.data?.metrics.filter((item) => item.active && item.valueType !== 'boolean' && item.valueType !== 'text').map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
            <Field label="Value" type="number" step="any" value={captureValue} onChange={(event) => setCaptureValue(event.target.value)} />
          </> : <>
            <Field label="Title" value={captureTitle} onChange={(event) => setCaptureTitle(event.target.value)} />
            <TextArea label={captureKind === 'resistance' ? 'Exact thought' : 'Evidence / success condition'} rows={4} value={captureNote} onChange={(event) => setCaptureNote(event.target.value)} />
          </>}
          <ErrorNotice error={captureError} />
          <Button disabled={captureKind === 'metric' ? !captureMetric || !captureValue : !captureTitle} onClick={() => void saveCapture()}>Capture</Button>
        </div>
      </Modal>
    </div>
  )
}

export function BackButton() {
  return (
    <Button variant="ghost" onClick={() => history.back()}>
      <ChevronLeft size={16} /> Back
    </Button>
  )
}

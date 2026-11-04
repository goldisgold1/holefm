import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, Check, Copy, KeyRound, LogIn, Mail, RefreshCw, Trash2, UserPlus, Users } from 'lucide-react'
import { Modal } from '../components/ui'
import { ConnectCard } from '../components/BusinessPanel'
import { useBusiness } from '../components/use-business'
import { serverApi, serverRequest, type InvitePreview, type OrgRole, type OrganizationSummary } from '../platform/server-api'
import { avatarColor, initials, ROLE_LABEL, useServerSession } from '../platform/session-context'

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
const relative = (value?: string): string => {
  if (!value) return 'Never'
  const minutes = Math.round((Date.now() - Date.parse(value)) / 60_000)
  if (minutes < 2) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`
  return dateFormat.format(new Date(value))
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

export function DesktopOrganizationNotice() {
  return (
    <div className="h-stack" style={{ maxWidth: 720 }}>
      <header className="h-page-head"><div><h1>Organization</h1><p>Organizations live on a TranscendenceOS server.</p></div></header>
      <div className="h-card h-stack">
        <p className="h-muted">This desktop app is running on its own local database. To work with an organization, open your server in a browser
          or connect this app to it from <b>Settings → Server connection</b>. Wi-Fi team pairing is still available under Settings → Team.</p>
      </div>
    </div>
  )
}

export function OrganizationPage() {
  const session = useServerSession()
  if (!session) return <DesktopOrganizationNotice />
  return <OrganizationView />
}

function OrganizationView() {
  const session = useServerSession()!
  const queryClient = useQueryClient()
  const organization = useQuery({ queryKey: ['server-organization'], queryFn: () => serverApi.organization() })
  const [tab, setTab] = useState<'members' | 'invites' | 'settings'>('members')
  const [inviting, setInviting] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(work: () => Promise<unknown>, done?: string): Promise<void> {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await work()
      await Promise.all([organization.refetch(), session.refresh()])
      void queryClient.invalidateQueries()
      if (done) setMessage(done)
    } catch (caught) {
      setError(errorText(caught))
    } finally {
      setBusy(false)
    }
  }

  if (organization.isLoading) return <div className="h-page-loading" aria-busy="true" />
  if (organization.error) return <div className="h-banner is-danger">{errorText(organization.error)}</div>
  // With HoleAI sign-in the organization is the agency account: members and roles come from HoleAI, nothing is managed here.
  const managed = Boolean(session.status.sso)
  const summary = organization.data && managed ? { ...organization.data, canManage: false } : organization.data
  if (!summary && managed) return <ManagedByHoleai />
  if (!summary) return <NoOrganization onDone={() => void Promise.all([organization.refetch(), session.refresh()])} />

  const admins = summary.members.filter((member) => member.role !== 'member').length
  return (
    <div className="h-stack">
      <header className="h-page-head">
        <div>
          <h1>{summary.org.name}</h1>
          <p>{summary.members.length} member{summary.members.length === 1 ? '' : 's'} · you are {ROLE_LABEL[summary.role].toLowerCase()} · Company items sync to everyone here</p>
        </div>
        <div className="h-page-actions">
          <button className="h-btn" disabled={busy} onClick={() => void run(async () => {
            const result = await serverApi.syncOrganization()
            setMessage(result.received || result.sent ? `Synced: ${result.sent} sent, ${result.received} received.` : 'Everything is already in sync.')
          })}><RefreshCw /> Sync now</button>
          {summary.canManage && <button className="h-btn is-primary" onClick={() => setInviting(true)}><UserPlus /> Invite people</button>}
        </div>
      </header>

      <div className="h-stat-strip">
        <div className="h-stat"><span className="h-stat-label"><Users size={13} /> Members</span><span className="h-stat-value">{summary.members.length}</span><span className="h-stat-sub">{admins} with admin access</span></div>
        <div className="h-stat"><span className="h-stat-label"><Mail size={13} /> Pending invites</span><span className="h-stat-value">{summary.canManage ? summary.invites.length : '—'}</span><span className="h-stat-sub">{summary.canManage ? 'Single-use links by default' : 'Visible to admins'}</span></div>
        <div className="h-stat"><span className="h-stat-label"><RefreshCw size={13} /> Shared changes</span><span className="h-stat-value">{summary.sharedEvents.toLocaleString()}</span><span className="h-stat-sub">Company goals, tasks, KPIs & notes</span></div>
        <div className="h-stat"><span className="h-stat-label"><Building2 size={13} /> Created</span><span className="h-stat-value" style={{ fontSize: 18 }}>{dateFormat.format(new Date(summary.org.createdAt))}</span><span className="h-stat-sub">Organization ID {summary.org.id.slice(0, 8)}</span></div>
      </div>

      {message && <div className="h-banner is-good" role="status">{message}</div>}
      {error && <div className="h-banner is-danger" role="alert">{error}</div>}

      <div className="h-segmented" role="tablist" aria-label="Organization sections">
        <button className="h-seg" role="tab" aria-selected={tab === 'members'} onClick={() => setTab('members')}>Members <span className="h-seg-count">{summary.members.length}</span></button>
        {summary.canManage && <button className="h-seg" role="tab" aria-selected={tab === 'invites'} onClick={() => setTab('invites')}>Invites <span className="h-seg-count">{summary.invites.length}</span></button>}
        <button className="h-seg" role="tab" aria-selected={tab === 'settings'} onClick={() => setTab('settings')}>Settings</button>
      </div>

      {tab === 'members' && <MembersTable summary={summary} busy={busy} run={run} />}
      {tab === 'invites' && summary.canManage && <InvitesTable summary={summary} busy={busy} run={run} onInvite={() => setInviting(true)} />}
      {tab === 'settings' && (managed ? <ManagedByHoleai org={summary.org.name} /> : <OrganizationSettings key={summary.org.name} summary={summary} busy={busy} run={run} />)}

      {organization.data && organization.data.role !== 'member' && <BusinessConnection />}

      <div className="h-card h-stack" style={{ gap: 8 }}>
        <h2>How sharing works</h2>
        <p className="h-muted">Everyone keeps a private workspace. Goals, input goals, KPIs, projects, tasks and War Map notes you mark as <b>Company</b> appear
          for every member. Edits merge automatically; when two people change the same item at once, both versions are kept for review under
          Settings → Team. Personal items, time tracking, habits and the Personal / Household book never leave your account. The Business
          accounting book is shared with members whose role can see money.</p>
      </div>

      <InviteModal open={inviting} onOpenChange={setInviting} canInviteOwner={summary.role === 'owner'} onCreated={() => void organization.refetch()} />
    </div>
  )
}

type Runner = (work: () => Promise<unknown>, done?: string) => Promise<void>

function MembersTable({ summary, busy, run }: { summary: OrganizationSummary; busy: boolean; run: Runner }) {
  const session = useServerSession()!
  const me = session.status.account!.id
  const roleOptions: OrgRole[] = summary.role === 'owner' ? ['owner', 'admin', 'member'] : ['admin', 'member']
  return (
    <div className="h-table-wrap">
      <table className="h-table">
        <thead><tr><th>Member</th><th>Role</th><th className="h-hide-mobile">Joined</th><th className="h-hide-mobile">Last active</th><th className="is-actions" aria-label="Actions" /></tr></thead>
        <tbody>
          {summary.members.map((member) => {
            const editable = summary.canManage && member.accountId !== me && (summary.role === 'owner' || member.role !== 'owner')
            return (
              <tr key={member.accountId}>
                <td>
                  <div className="h-person">
                    <span className="h-avatar" style={{ background: avatarColor(member.email) }}>{initials(member.name)}</span>
                    <div><strong>{member.name}{member.accountId === me && <span className="h-muted"> · you</span>}</strong><small>{member.email}</small></div>
                  </div>
                </td>
                <td>
                  {editable
                    ? <select className="h-input" style={{ width: 130, minHeight: 32 }} value={member.role} disabled={busy} aria-label={`Role for ${member.name}`}
                      onChange={(event) => void run(() => serverApi.setMemberRole(member.accountId, event.target.value as OrgRole), `${member.name} is now ${ROLE_LABEL[event.target.value as OrgRole].toLowerCase()}.`)}>
                      {roleOptions.map((role) => <option key={role} value={role}>{ROLE_LABEL[role]}</option>)}
                    </select>
                    : <span className={`h-badge${member.role === 'owner' ? ' is-good' : ''}`}>{ROLE_LABEL[member.role]}</span>}
                </td>
                <td className="h-hide-mobile h-muted">{dateFormat.format(new Date(member.joinedAt))}</td>
                <td className="h-hide-mobile h-muted">{relative(member.lastLoginAt)}</td>
                <td className="is-actions">
                  {editable && <button className="h-btn is-ghost is-sm" disabled={busy} aria-label={`Remove ${member.name}`} title="Remove from organization"
                    onClick={() => { if (window.confirm(`Remove ${member.name} from ${summary.org.name}? They keep a personal copy of shared items.`)) void run(() => serverApi.removeMember(member.accountId), `${member.name} was removed.`) }}><Trash2 /></button>}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function InvitesTable({ summary, busy, run, onInvite }: { summary: OrganizationSummary; busy: boolean; run: Runner; onInvite: () => void }) {
  if (!summary.invites.length) {
    return <div className="h-empty"><p>No open invites.</p><button className="h-btn is-sm" style={{ marginTop: 12 }} onClick={onInvite}><UserPlus /> Create an invite link</button></div>
  }
  return (
    <div className="h-table-wrap">
      <table className="h-table">
        <thead><tr><th>Invite</th><th>Role</th><th className="h-hide-mobile">For</th><th>Used</th><th className="h-hide-mobile">Expires</th><th className="is-actions" aria-label="Actions" /></tr></thead>
        <tbody>
          {summary.invites.map((invite) => (
            <tr key={invite.id}>
              <td><span className="h-code">•••• {invite.codeHint}</span><div className="h-muted" style={{ fontSize: 12, marginTop: 4 }}>{invite.createdByName ? `by ${invite.createdByName}` : ''}</div></td>
              <td><span className="h-badge">{ROLE_LABEL[invite.role]}</span></td>
              <td className="h-hide-mobile h-muted">{invite.email ?? 'Anyone with the link'}</td>
              <td className="h-muted">{invite.uses} / {invite.maxUses}</td>
              <td className="h-hide-mobile h-muted">{dateFormat.format(new Date(invite.expiresAt))}</td>
              <td className="is-actions"><button className="h-btn is-ghost is-sm" disabled={busy} onClick={() => void run(() => serverApi.revokeInvite(invite.id), 'Invite revoked.')}>Revoke</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The organization's hole.fm Marketing connection (owners and admins): the business shown across Self. */
function BusinessConnection() {
  const session = useServerSession()
  const business = useBusiness()
  const queryClient = useQueryClient()
  const data = business.data
  if (!data || data.state === 'no_org') return null
  if (data.state === 'not_connected') return <ConnectCard org={data.org} onDone={() => void queryClient.invalidateQueries({ queryKey: ['business'] })} />
  return (
    <div className="h-card h-stack" style={{ gap: 8 }}>
      <h2>hole.fm Marketing</h2>
      <p className="h-muted">{data.state === 'ok'
        ? `Connected. Everyone here with Marketing access sees the business on their War map, Goals, Metrics and Tasks, and can add items to their own plan. Now: Macro ${data.view.macro.n} · ${data.view.macro.name}.`
        : 'Connected. Your HoleAI role has no Marketing access, so the business is not shown to you.'}</p>
      {data.state === 'ok' && data.canConnect && <div className="h-row" style={{ alignItems: 'center' }}>
        <div className="h-row-label"><b>Post hole.fm revenue into the Business book</b>
          <span>One income entry per finished day: the NET (after fees) that came in through your Marketing tracking links, last 14 days{data.view.revenue?.through ? `, through ${data.view.revenue.through}` : ''}. Turn this on only if you are not already typing that income in by hand, or it counts twice. Only the organization owner can change it.</span></div>
        <div className="h-row-ctl"><button type="button" role="switch" className="h-toggle" aria-label="Post hole.fm revenue" aria-checked={Boolean(data.revenueOn)} disabled={session?.status.organization?.role !== 'owner'}
          onClick={() => void serverRequest('POST', '/business/revenue', { on: !data.revenueOn }).then(() => queryClient.invalidateQueries({ queryKey: ['business'] }))} /></div>
      </div>}
      <div><button className="h-btn is-ghost is-sm" onClick={() => { if (window.confirm('Disconnect hole.fm Marketing? The business stops showing for everyone here; items already added stay.')) void serverRequest('DELETE', '/business/connection').then(() => queryClient.invalidateQueries({ queryKey: ['business'] })) }}>Disconnect</button></div>
    </div>
  )
}

/** HoleAI sign-in: the team lives in HoleAI; this page only shows it. */
function ManagedByHoleai({ org }: { org?: string }) {
  return (
    <div className="h-card h-stack" style={{ gap: 8, maxWidth: 860 }}>
      <h2>{org ? `${org} is your agency account` : 'Setting up your organization'}</h2>
      <p className="h-muted">{org
        ? 'Members, roles and the organization name come from HoleAI. Add people, change roles or turn Self on for someone in HoleAI → Settings → Team; it shows here the next time they open Self.'
        : 'Your organization is your HoleAI agency account. It is set up when you sign in; reload the page if it does not appear.'}</p>
    </div>
  )
}

function OrganizationSettings({ summary, busy, run }: { summary: OrganizationSummary; busy: boolean; run: Runner }) {
  const [name, setName] = useState(summary.org.name)
  const owners = summary.members.filter((member) => member.role === 'owner').length
  const soleOwner = summary.role === 'owner' && owners === 1 && summary.members.length > 1
  return (
    <div className="h-settings-main" style={{ maxWidth: 860 }}>
      <section className="h-group">
        <h2 className="h-group-title">General</h2>
        <div className="h-list">
          <div className="h-row">
            <div className="h-row-label"><b>Organization name</b><span>Shown to members in the sidebar and on invite links.</span></div>
            <div className="h-row-ctl">
              <input className="h-input" value={name} disabled={!summary.canManage || busy} onChange={(event) => setName(event.target.value)} maxLength={60} aria-label="Organization name" />
              <button className="h-btn" disabled={!summary.canManage || busy || !name.trim() || name.trim() === summary.org.name}
                onClick={() => void run(() => serverApi.renameOrganization(name), 'Organization renamed.')}>Save</button>
            </div>
          </div>
        </div>
      </section>
      <section className="h-group">
        <h2 className="h-group-title">Leave or delete</h2>
        <div className="h-list">
          <div className="h-row">
            <div className="h-row-label"><b>Leave organization</b><span>{soleOwner ? 'Make someone else an owner first.' : 'You keep a personal copy of every shared item. Nothing is deleted.'}</span></div>
            <div className="h-row-ctl"><button className="h-btn" disabled={busy || soleOwner} onClick={() => { if (window.confirm(`Leave ${summary.org.name}?`)) void run(() => serverApi.leaveOrganization(), 'You left the organization.') }}><LogIn style={{ transform: 'scaleX(-1)' }} /> Leave</button></div>
          </div>
          {summary.role === 'owner' && (
            <div className="h-row">
              <div className="h-row-label"><b>Delete organization</b><span>Removes the organization and its shared sync history for everyone. Members keep personal copies.</span></div>
              <div className="h-row-ctl"><button className="h-btn is-danger" disabled={busy} onClick={() => {
                if (window.prompt(`Type ${summary.org.name} to delete it.`) === summary.org.name) void run(() => serverApi.deleteOrganization(), 'Organization deleted.')
              }}><Trash2 /> Delete</button></div>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}

function InviteModal({ open, onOpenChange, canInviteOwner, onCreated }: { open: boolean; onOpenChange: (open: boolean) => void; canInviteOwner: boolean; onCreated: () => void }) {
  const [role, setRole] = useState<OrgRole>('member')
  const [email, setEmail] = useState('')
  const [days, setDays] = useState(7)
  const [uses, setUses] = useState(1)
  const [created, setCreated] = useState<{ code: string; link: string }>()
  const [copied, setCopied] = useState('')
  const [error, setError] = useState('')

  function changeOpen(next: boolean): void {
    if (!next) { setCreated(undefined); setCopied(''); setError(''); setEmail('') }
    onOpenChange(next)
  }

  async function create(event: FormEvent): Promise<void> {
    event.preventDefault()
    setError('')
    try {
      const result = await serverApi.createInvite({ role, email: email || undefined, expiresInDays: days, maxUses: uses })
      setCreated({ code: result.code, link: result.link })
      onCreated()
    } catch (caught) {
      setError(errorText(caught))
    }
  }

  async function copy(value: string, label: string): Promise<void> {
    try { await navigator.clipboard.writeText(value); setCopied(label) } catch { setCopied('') }
  }

  return (
    <Modal open={open} onOpenChange={changeOpen} title="Invite people" description="They get their own private workspace and see your Company items.">
      {created ? (
        <div className="h-stack">
          <div className="h-banner is-good"><Check size={16} /> Invite ready. Send the link; it works {uses === 1 ? 'once' : `${uses} times`} for {days} day{days === 1 ? '' : 's'}.</div>
          <label className="field"><span>Invite link</span><input className="h-input" readOnly value={created.link} onFocus={(event) => event.currentTarget.select()} /></label>
          <div className="h-inline">
            <button className="h-btn is-primary" onClick={() => void copy(created.link, 'link')}><Copy /> {copied === 'link' ? 'Copied' : 'Copy link'}</button>
            <button className="h-btn" onClick={() => void copy(created.code, 'code')}><KeyRound /> {copied === 'code' ? 'Copied' : created.code}</button>
          </div>
          <small className="h-muted">Already signed-in teammates can paste the code on their Organization page.</small>
        </div>
      ) : (
        <form className="stack-form" onSubmit={(event) => void create(event)}>
          <label className="field"><span>Role</span>
            <select value={role} onChange={(event) => setRole(event.target.value as OrgRole)}>
              <option value="member">Member: shares Company work</option>
              <option value="admin">Admin: can invite and manage members</option>
              {canInviteOwner && <option value="owner">Owner: full control</option>}
            </select>
          </label>
          <label className="field"><span>Email (optional)</span><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="Only this person can use the invite" /></label>
          <div className="h-grid-2">
            <label className="field"><span>Expires after</span><select value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={1}>1 day</option><option value={7}>7 days</option><option value={30}>30 days</option></select></label>
            <label className="field"><span>Can be used</span><select value={uses} onChange={(event) => setUses(Number(event.target.value))}><option value={1}>Once</option><option value={5}>5 times</option><option value={25}>25 times</option></select></label>
          </div>
          {error && <p className="h-error" role="alert">{error}</p>}
          <button className="h-btn is-primary is-lg" type="submit"><UserPlus /> Create invite link</button>
        </form>
      )}
    </Modal>
  )
}

function NoOrganization({ onDone }: { onDone: () => void }) {
  const session = useServerSession()!
  const firstName = session.status.account?.name.split(' ')[0] ?? 'My'
  const [name, setName] = useState(`${firstName}'s organization`)
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function run(work: () => Promise<unknown>): Promise<void> {
    setBusy(true)
    setError('')
    try { await work(); onDone() } catch (caught) { setError(errorText(caught)) } finally { setBusy(false) }
  }
  return (
    <div className="h-stack" style={{ maxWidth: 920 }}>
      <header className="h-page-head"><div><h1>Organization</h1><p>Share Company goals, KPIs, projects and tasks with your team. Everything else stays private to you.</p></div></header>
      {error && <div className="h-banner is-danger" role="alert">{error}</div>}
      <div className="h-grid-2">
        <form className="h-card h-stack" onSubmit={(event) => { event.preventDefault(); void run(() => serverApi.createOrganization(name)) }}>
          <span className="h-banner-icon" style={{ background: 'rgb(var(--fg-rgb) / .08)', color: 'var(--text)' }}><Building2 size={16} /></span>
          <div><h2>Create an organization</h2><p className="h-muted" style={{ marginTop: 4 }}>You become the owner and can invite people with a link.</p></div>
          <label className="field"><span>Name</span><input className="h-input" value={name} onChange={(event) => setName(event.target.value)} maxLength={60} required /></label>
          <button className="h-btn is-primary" type="submit" disabled={busy}>Create organization</button>
        </form>
        <form className="h-card h-stack" onSubmit={(event) => { event.preventDefault(); void run(() => serverApi.joinOrganization(code)) }}>
          <span className="h-banner-icon" style={{ background: 'rgb(var(--fg-rgb) / .08)', color: 'var(--text)' }}><KeyRound size={16} /></span>
          <div><h2>Join with an invite code</h2><p className="h-muted" style={{ marginTop: 4 }}>Paste the code or link an admin sent you.</p></div>
          <label className="field"><span>Invite code</span><input className="h-input h-mono" value={code} placeholder="XXXXX-XXXXX-XXXXX-XXXXX"
            onChange={(event) => setCode(event.target.value.replace(/^.*#\/join\//, '').toUpperCase())} required /></label>
          <button className="h-btn" type="submit" disabled={busy || code.replace(/[^A-Z0-9]/gi, '').length !== 20}>Join organization</button>
        </form>
      </div>
    </div>
  )
}

export function JoinOrganizationPage() {
  const { code = '' } = useParams()
  const session = useServerSession()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [preview, setPreview] = useState<InvitePreview | null>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    serverApi.invite(code).then(setPreview).catch((caught: unknown) => { setPreview(null); setError(errorText(caught)) })
  }, [code])
  const current = session?.status.organization
  const sameOrg = useMemo(() => Boolean(current && preview && current.name === preview.orgName), [current, preview])
  if (!session) return <DesktopOrganizationNotice />
  return (
    <div className="h-stack" style={{ maxWidth: 520, margin: '8vh auto 0' }}>
      <div className="h-card h-stack">
        <span className="h-avatar" style={{ width: 44, height: 44, borderRadius: 12, background: avatarColor(preview?.orgName ?? code) }}><Building2 size={18} /></span>
        {preview === undefined && <p className="h-muted">Checking invite…</p>}
        {preview === null && <><h2>Invite unavailable</h2><p className="h-muted">{error}</p></>}
        {preview && (
          <>
            <div><h1 style={{ fontSize: 22, fontWeight: 600, letterSpacing: '-.02em' }}>Join {preview.orgName}</h1>
              <p className="h-muted" style={{ marginTop: 4 }}>{preview.invitedBy ? `${preview.invitedBy} invited you` : 'You were invited'} as {ROLE_LABEL[preview.role].toLowerCase()}. Your personal workspace stays private; only items marked Company are shared.</p></div>
            {current && !sameOrg && <div className="h-banner is-warn">You are in {current.name}. Leave it on the Organization page before joining another.</div>}
            {sameOrg && <div className="h-banner is-good">You are already a member of {preview.orgName}.</div>}
            {error && <p className="h-error" role="alert">{error}</p>}
            <div className="h-inline">
              <button className="h-btn is-primary" disabled={busy || Boolean(current)} onClick={() => void (async () => {
                setBusy(true)
                setError('')
                try {
                  await serverApi.joinOrganization(code)
                  await session.refresh()
                  void queryClient.invalidateQueries()
                  navigate('/organization', { replace: true })
                } catch (caught) { setError(errorText(caught)) } finally { setBusy(false) }
              })()}>Join {preview.orgName}</button>
              <button className="h-btn is-ghost" onClick={() => navigate('/', { replace: true })}>Not now</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

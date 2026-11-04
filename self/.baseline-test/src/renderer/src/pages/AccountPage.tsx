import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { KeyRound, Laptop, LogOut, Monitor, Smartphone, UserRound } from 'lucide-react'
import { serverApi, type AccountSession } from '../platform/server-api'
import { avatarColor, initials, useServerSession } from '../platform/session-context'

function deviceLabel(session: AccountSession): { label: string; Icon: typeof Laptop } {
  const agent = session.userAgent ?? ''
  const browser = /Edg\//.test(agent) ? 'Edge' : /Chrome\//.test(agent) ? 'Chrome' : /Firefox\//.test(agent) ? 'Firefox' : /Safari\//.test(agent) ? 'Safari' : /Electron\//.test(agent) ? 'Desktop app' : 'Browser'
  const os = /iPhone|iPad/.test(agent) ? 'iOS' : /Android/.test(agent) ? 'Android' : /Windows/.test(agent) ? 'Windows' : /Mac OS X/.test(agent) ? 'macOS' : /Linux/.test(agent) ? 'Linux' : ''
  const Icon = /iPhone|Android/.test(agent) ? Smartphone : /Electron\//.test(agent) ? Monitor : Laptop
  return { label: os ? `${browser} on ${os}` : browser, Icon }
}

export function AccountPage() {
  const session = useServerSession()
  if (!session) {
    return (
      <div className="h-stack" style={{ maxWidth: 720 }}>
        <header className="h-page-head"><div><h1>Account</h1><p>Accounts exist when TranscendenceOS runs on a server. This desktop app uses one local workspace.</p></div></header>
      </div>
    )
  }
  return <AccountView />
}

function AccountView() {
  const session = useServerSession()!
  const account = useQuery({ queryKey: ['server-account'], queryFn: () => serverApi.account() })
  const [section, setSection] = useState<'profile' | 'security' | 'sessions'>('profile')
  const me = session.status.account!
  // HoleAI sign-in: no password or email here, and signing in happens in HoleAI.
  const sso = Boolean(session.status.sso)

  return (
    <div className="h-settings">
      <nav className="h-settings-nav" aria-label="Account sections">
        <div className="h-settings-nav-title">Account</div>
        <div className="h-settings-nav-group">You</div>
        <button className={section === 'profile' ? 'is-on' : ''} onClick={() => setSection('profile')}><UserRound />Profile</button>
        {!sso && <button className={section === 'security' ? 'is-on' : ''} onClick={() => setSection('security')}><KeyRound />Password</button>}
        <button className={section === 'sessions' ? 'is-on' : ''} onClick={() => setSection('sessions')}><Laptop />Signed-in devices</button>
      </nav>
      <div className="h-settings-main">
        <header className="h-page-head">
          <div className="h-person">
            <span className="h-avatar" style={{ width: 44, height: 44, fontSize: 15, background: avatarColor(me.email) }}>{initials(me.name)}</span>
            <div><h1 style={{ fontSize: 22, lineHeight: '28px' }}>{me.name}</h1><p style={{ marginTop: 0 }}>{sso ? 'Signed in with HoleAI' : me.email}{me.role === 'admin' ? ' · server admin' : ''}</p></div>
          </div>
        </header>
        {section === 'profile' && <ProfileSection key={`${me.name}|${me.email}`} />}
        {section === 'security' && !sso && <PasswordSection />}
        {section === 'sessions' && <SessionsSection sessions={account.data?.sessions ?? []} loading={account.isLoading} refetch={() => void account.refetch()} />}
      </div>
    </div>
  )
}

function ProfileSection() {
  const session = useServerSession()!
  const me = session.status.account!
  const [name, setName] = useState(me.name)
  const [email, setEmail] = useState(me.email)
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const emailChanged = email.trim().toLowerCase() !== me.email

  async function save(event: FormEvent): Promise<void> {
    event.preventDefault()
    setMessage('')
    setError('')
    try {
      await serverApi.updateAccount({ name, ...(emailChanged ? { email, currentPassword: password } : {}) })
      await session.refresh()
      setPassword('')
      setMessage('Profile saved.')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save your profile.')
    }
  }

  return (
    <form className="h-group" onSubmit={(event) => void save(event)}>
      <h2 className="h-group-title">Profile</h2>
      <div className="h-list">
        <div className="h-row">
          <div className="h-row-label"><b>Name</b><span>Teammates see this on shared items and in the organization.</span></div>
          <div className="h-row-ctl"><input className="h-input" value={name} onChange={(event) => setName(event.target.value)} maxLength={60} required aria-label="Name" /></div>
        </div>
        {!session.status.sso && <div className="h-row">
          <div className="h-row-label"><b>Email</b><span>Used to sign in and for invites addressed to you.</span></div>
          <div className="h-row-ctl"><input className="h-input" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required aria-label="Email" /></div>
        </div>}
        {emailChanged && (
          <div className="h-row">
            <div className="h-row-label"><b>Current password</b><span>Required to change your email.</span></div>
            <div className="h-row-ctl"><input className="h-input" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required aria-label="Current password" /></div>
          </div>
        )}
        <div className="h-row">
          <div className="h-row-label">{message ? <span className="h-badge is-good">{message}</span> : error ? <span className="h-error">{error}</span> : <span>&nbsp;</span>}</div>
          <div className="h-row-ctl"><button className="h-btn is-primary" type="submit" disabled={!name.trim() || (name === me.name && !emailChanged)}>Save profile</button></div>
        </div>
      </div>
    </form>
  )
}

function PasswordSection() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function save(event: FormEvent): Promise<void> {
    event.preventDefault()
    setMessage('')
    setError('')
    if (next !== confirm) { setError('The new passwords do not match.'); return }
    try {
      const result = await serverApi.changePassword({ currentPassword: current, newPassword: next })
      setCurrent(''); setNext(''); setConfirm('')
      setMessage(result.signedOutSessions ? `Password changed. ${result.signedOutSessions} other device${result.signedOutSessions === 1 ? ' was' : 's were'} signed out.` : 'Password changed.')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not change your password.')
    }
  }

  return (
    <form className="h-group" onSubmit={(event) => void save(event)}>
      <h2 className="h-group-title">Password</h2>
      <div className="h-list">
        <div className="h-row">
          <div className="h-row-label"><b>Current password</b></div>
          <div className="h-row-ctl"><input className="h-input" type="password" value={current} onChange={(event) => setCurrent(event.target.value)} autoComplete="current-password" required aria-label="Current password" /></div>
        </div>
        <div className="h-row">
          <div className="h-row-label"><b>New password</b><span>At least 12 characters. Other devices are signed out when it changes.</span></div>
          <div className="h-row-ctl"><input className="h-input" type="password" value={next} onChange={(event) => setNext(event.target.value)} minLength={12} autoComplete="new-password" required aria-label="New password" /></div>
        </div>
        <div className="h-row">
          <div className="h-row-label"><b>Confirm new password</b></div>
          <div className="h-row-ctl"><input className="h-input" type="password" value={confirm} onChange={(event) => setConfirm(event.target.value)} minLength={12} autoComplete="new-password" required aria-label="Confirm new password" /></div>
        </div>
        <div className="h-row">
          <div className="h-row-label">{message ? <span className="h-badge is-good">{message}</span> : error ? <span className="h-error">{error}</span> : <span>&nbsp;</span>}</div>
          <div className="h-row-ctl"><button className="h-btn is-primary" type="submit">Change password</button></div>
        </div>
      </div>
    </form>
  )
}

function SessionsSection({ sessions, loading, refetch }: { sessions: AccountSession[]; loading: boolean; refetch: () => void }) {
  const [error, setError] = useState('')
  const others = sessions.filter((session) => !session.current).length
  return (
    <section className="h-group">
      <h2 className="h-group-title">Signed-in devices</h2>
      {error && <div className="h-banner is-danger">{error}</div>}
      <div className="h-list">
        {loading && <div className="h-row"><span className="h-muted">Loading…</span></div>}
        {sessions.map((session) => {
          const { label, Icon } = deviceLabel(session)
          return (
            <div className="h-row" key={session.id}>
              <div className="h-person">
                <span className="h-avatar" style={{ background: 'rgb(var(--fg-rgb) / .08)', color: 'var(--text)' }}><Icon size={14} /></span>
                <div className="h-row-label"><b>{label}{session.current && <span className="h-badge is-good" style={{ marginLeft: 8 }}>This device</span>}</b>
                  <span>Last active {new Date(session.lastSeenAt).toLocaleString()}{session.ip ? ` · ${session.ip}` : ''}</span></div>
              </div>
              {!session.current && <div className="h-row-ctl"><button className="h-btn is-sm" onClick={() => void serverApi.endSession(session.id).then(refetch).catch((caught: unknown) => setError(caught instanceof Error ? caught.message : 'Could not sign that device out.'))}>Sign out</button></div>}
            </div>
          )
        })}
        {others > 0 && (
          <div className="h-row">
            <div className="h-row-label"><b>Sign out everywhere else</b><span>Ends {others} other session{others === 1 ? '' : 's'}.</span></div>
            <div className="h-row-ctl"><button className="h-btn is-danger" onClick={() => void serverApi.endOtherSessions().then(refetch)}><LogOut /> Sign out others</button></div>
          </div>
        )}
      </div>
    </section>
  )
}

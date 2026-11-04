import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Building2, Zap } from 'lucide-react'
import { rememberCsrf, serverApi, type InvitePreview, type ServerStatus } from './server-api'
import { closeEvents, setUnauthorizedHandler } from './web-transport'
import { inviteCodeFromHash, ROLE_LABEL, ServerSessionContext } from './session-context'

export function BrandMark({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M13.83 2.25 5.72 13.08h5.25l-1.5 8.67L18.28 9.7h-5.39l.94-7.45Z" fill="currentColor" />
    </svg>
  )
}

/** HoleAI sign-in: no passwords here; a signed-out visit goes back through the HoleAI login. */
function HoleaiSignIn({ signInUrl, onRetry }: { signInUrl?: string; onRetry: () => void }) {
  return (
    <main className="h-auth">
      <div className="h-auth-card">
        <div className="h-auth-mark"><BrandMark size={24} /></div>
        <h1>Sign in with HoleAI</h1>
        <p>Self Transcendence uses your HoleAI login. Your workspace is private to you; your agency account is your organization.</p>
        <div className="h-auth-form">
          {signInUrl ? <a className="h-btn is-primary" href={signInUrl}>Continue with HoleAI</a> : <button className="h-btn is-primary" onClick={onRetry}>Try again</button>}
        </div>
      </div>
    </main>
  )
}

export function ServerGate({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<ServerStatus>()
  const [unreachable, setUnreachable] = useState('')

  const apply = useCallback((next: ServerStatus): ServerStatus => {
    if (next.csrf) rememberCsrf(next.csrf)
    setStatus(next)
    setUnreachable('')
    return next
  }, [])
  const refresh = useCallback(() => serverApi.status().then(apply), [apply])

  useEffect(() => {
    serverApi.status().then(apply).catch((error: unknown) => setUnreachable(error instanceof Error ? error.message : 'The server did not answer.'))
    setUnauthorizedHandler(() => {
      closeEvents()
      void refresh().catch(() => undefined)
    })
  }, [apply, refresh])

  const signOut = useCallback(async () => {
    await serverApi.logout().catch(() => undefined)
    closeEvents()
    queryClient.clear()
    rememberCsrf('')
    // With HoleAI sign-in, signing out ends the HoleAI hand-over too; otherwise the next page load signs straight back in.
    if (status?.sso) { window.location.assign(status.sso.signOutUrl); return }
    await refresh()
  }, [queryClient, refresh, status?.sso])

  const value = useMemo(() => status ? { status, refresh, signOut } : null, [status, refresh, signOut])

  if (unreachable && !status) {
    return (
      <main className="h-auth">
        <div className="h-auth-card">
          <div className="h-auth-mark"><BrandMark size={24} /></div>
          <h1>Can’t reach the server</h1>
          <p>{unreachable}</p>
          <div className="h-auth-form"><button className="h-btn is-primary" onClick={() => void refresh().catch(() => undefined)}>Try again</button></div>
        </div>
      </main>
    )
  }
  if (!status || !value) return <main className="h-auth" aria-busy="true" />
  if (!status.authenticated && status.sso) return <HoleaiSignIn signInUrl={status.sso.signInUrl} onRetry={() => void refresh().catch(() => undefined)} />
  if (!status.authenticated) return <AuthScreen status={status} onSignedIn={(next) => { if (next.csrf) rememberCsrf(next.csrf); setStatus(next) }} />
  return <ServerSessionContext.Provider value={value}>{children}</ServerSessionContext.Provider>
}

type Mode = 'signin' | 'register' | 'setup'

function AuthScreen({ status, onSignedIn }: { status: ServerStatus; onSignedIn: (status: ServerStatus) => void }) {
  const inviteCode = inviteCodeFromHash()
  const [invite, setInvite] = useState<InvitePreview | null>()
  const [mode, setMode] = useState<Mode>(status.setupRequired ? 'setup' : inviteCode ? 'register' : 'signin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!inviteCode) return
    serverApi.invite(inviteCode).then(setInvite).catch((caught: unknown) => {
      setInvite(null)
      setError(caught instanceof Error ? caught.message : 'This invite is not valid.')
    })
  }, [inviteCode])

  async function submit(event: FormEvent): Promise<void> {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const next = mode === 'setup'
        ? await serverApi.setup({ name, email, password })
        : mode === 'register'
          ? await serverApi.register({ name, email, password, inviteCode: invite ? inviteCode : undefined })
          : await serverApi.login({ email, password })
      onSignedIn(next)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }

  const heading = mode === 'setup' ? 'Set up TranscendenceOS'
    : mode === 'register' ? invite ? `Join ${invite.orgName}` : 'Create your account'
      : 'Welcome back'
  const subtitle = mode === 'setup' ? 'Create the first account. It becomes the server admin.'
    : mode === 'register' ? invite ? 'Create your account to get your own private workspace inside the organization.' : 'Your own private 90-day execution workspace.'
      : 'Sign in to your execution workspace.'

  return (
    <main className="h-auth">
      <div className="h-auth-card">
        <div className="h-auth-mark"><BrandMark size={24} /></div>
        <h1>{heading}</h1>
        <p>{subtitle}</p>
        {invite && (
          <div className="h-auth-invite">
            <span className="h-avatar" aria-hidden="true"><Building2 size={14} /></span>
            <div>
              <b>{invite.orgName}</b>
              <small>{invite.invitedBy ? `${invite.invitedBy} invited you` : 'You were invited'} as {ROLE_LABEL[invite.role].toLowerCase()}{invite.emailBound ? ' · use the invited email' : ''}</small>
            </div>
          </div>
        )}
        <form className="h-auth-form" onSubmit={(event) => void submit(event)}>
          {mode !== 'signin' && (
            <label className="field"><span>Name</span><input value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" required maxLength={60} /></label>
          )}
          <label className="field"><span>Email</span><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required /></label>
          <label className="field">
            <span>Password</span>
            <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={mode === 'signin' ? 1 : 12}
              autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} required />
          </label>
          {mode !== 'signin' && <small>Use at least 12 characters. A short sentence works well.</small>}
          {error && <p role="alert" className="h-error">{error}</p>}
          <button className="h-btn is-primary" type="submit" disabled={busy}>
            {busy ? 'One moment…' : mode === 'setup' ? 'Create workspace' : mode === 'register' ? invite ? `Join ${invite.orgName}` : 'Create account' : 'Sign in'}
          </button>
        </form>
        {!status.setupRequired && (
          <p className="h-auth-switch">
            {mode === 'signin'
              ? (status.allowSignup || invite) && <>New here? <button type="button" onClick={() => { setMode('register'); setError('') }}>Create an account</button></>
              : <>Already have an account? <button type="button" onClick={() => { setMode('signin'); setError('') }}>Sign in</button>{invite ? ' and accept the invite after.' : ''}</>}
          </p>
        )}
        <p className="h-auth-foot"><Zap size={11} style={{ display: 'inline', verticalAlign: '-1px' }} /> TranscendenceOS {status.version}</p>
      </div>
    </main>
  )
}

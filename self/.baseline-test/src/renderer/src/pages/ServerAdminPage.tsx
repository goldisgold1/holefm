import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { UserPlus } from 'lucide-react'
import { Modal } from '../components/ui'
import { serverApi, type AdminAccount } from '../platform/server-api'
import { avatarColor, initials, useServerSession } from '../platform/session-context'

export function ServerAdminPage() {
  const session = useServerSession()
  if (!session || session.status.account?.role !== 'admin') {
    return <div className="h-stack" style={{ maxWidth: 720 }}><header className="h-page-head"><div><h1>Server admin</h1><p>Only server admins can open this page.</p></div></header></div>
  }
  return <AdminView />
}

function AdminView() {
  const session = useServerSession()!
  const accounts = useQuery({ queryKey: ['server-admin-accounts'], queryFn: () => serverApi.adminAccounts() })
  const settings = useQuery({ queryKey: ['server-admin-settings'], queryFn: () => serverApi.adminSettings() })
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')

  async function update(account: AdminAccount, patch: { role?: 'admin' | 'user'; status?: 'active' | 'disabled' }): Promise<void> {
    setError('')
    try { await serverApi.adminUpdateAccount(account.id, patch); await accounts.refetch() } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update that account.') }
  }

  const active = accounts.data?.filter((account) => account.status === 'active').length ?? 0
  return (
    <div className="h-stack">
      <header className="h-page-head">
        <div><h1>Server admin</h1><p>{accounts.data?.length ?? 0} accounts · {active} active · version {settings.data?.version ?? '…'}</p></div>
        {!session.status.sso && <div className="h-page-actions"><button className="h-btn is-primary" onClick={() => setCreating(true)}><UserPlus /> Create account</button></div>}
      </header>
      {error && <div className="h-banner is-danger" role="alert">{error}</div>}

      <section className="h-group">
        <h2 className="h-group-title">{session.status.sso ? 'Server' : 'Sign-up'}</h2>
        <div className="h-list">
          {session.status.sso ? <div className="h-row">
            <div className="h-row-label"><b>Signed in with HoleAI</b><span>People get an account the first time they open Self from HoleAI, and their agency account is their organization. Add people or turn Self on in HoleAI → Settings → Team; disable an account below.</span></div>
          </div> : <div className="h-row">
            <div className="h-row-label"><b>Open sign-up</b><span>When off, people need an organization invite link or an account you create. Recommended off for internet-facing servers.</span></div>
            <div className="h-row-ctl">
              <button type="button" role="switch" className="h-toggle" aria-label="Open sign-up" aria-checked={settings.data?.allowSignup ?? false}
                disabled={!settings.data} onClick={() => void serverApi.adminUpdateSettings({ allowSignup: !settings.data?.allowSignup }).then(() => settings.refetch())} />
            </div>
          </div>}
          <div className="h-row">
            <div className="h-row-label"><b>Data directory</b><span>Back this folder up: it holds every workspace, the server database and the encryption key.</span></div>
            <div className="h-row-ctl"><span className="h-code">{settings.data?.dataDir ?? '…'}</span></div>
          </div>
        </div>
      </section>

      <div className="h-table-wrap">
        <table className="h-table">
          <thead><tr><th>Account</th><th>Role</th><th>Status</th><th className="h-hide-mobile">Organization</th><th className="h-hide-mobile">Last sign-in</th></tr></thead>
          <tbody>
            {accounts.data?.map((account) => {
              const self = account.id === session.status.account?.id
              return (
                <tr key={account.id}>
                  <td><div className="h-person"><span className="h-avatar" style={{ background: avatarColor(account.email) }}>{initials(account.name)}</span><div><strong>{account.name}{self && <span className="h-muted"> · you</span>}</strong><small>{account.email}</small></div></div></td>
                  <td>
                    <select className="h-input" style={{ width: 120, minHeight: 32 }} value={account.role} disabled={self} aria-label={`Role for ${account.name}`}
                      onChange={(event) => void update(account, { role: event.target.value as 'admin' | 'user' })}>
                      <option value="user">User</option><option value="admin">Admin</option>
                    </select>
                  </td>
                  <td>
                    <div className="h-inline">
                      <button type="button" role="switch" className="h-toggle" disabled={self} aria-label={`${account.name} can sign in`} aria-checked={account.status === 'active'}
                        onClick={() => void update(account, { status: account.status === 'active' ? 'disabled' : 'active' })} />
                      <span className={`h-badge${account.status === 'active' ? ' is-good' : ''}`}>{account.status === 'active' ? 'Active' : 'Disabled'}</span>
                    </div>
                  </td>
                  <td className="h-hide-mobile h-muted">{account.organization ?? '—'}</td>
                  <td className="h-hide-mobile h-muted">{account.lastLoginAt ? new Date(account.lastLoginAt).toLocaleString() : 'Never'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <CreateAccountModal open={creating} onOpenChange={setCreating} onCreated={() => void accounts.refetch()} />
    </div>
  )
}

function CreateAccountModal({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (open: boolean) => void; onCreated: () => void }) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<'user' | 'admin'>('user')
  const [error, setError] = useState('')
  async function create(event: FormEvent): Promise<void> {
    event.preventDefault()
    setError('')
    try {
      await serverApi.adminCreateAccount({ name, email, password, role })
      setName(''); setEmail(''); setPassword(''); setRole('user')
      onCreated()
      onOpenChange(false)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not create that account.')
    }
  }
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Create account" description="Share the temporary password privately; they can change it under Account.">
      <form className="stack-form" onSubmit={(event) => void create(event)}>
        <label className="field"><span>Name</span><input value={name} onChange={(event) => setName(event.target.value)} required maxLength={60} /></label>
        <label className="field"><span>Email</span><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
        <label className="field"><span>Temporary password</span><input type="text" value={password} onChange={(event) => setPassword(event.target.value)} minLength={12} required autoComplete="off" /></label>
        <label className="field"><span>Role</span><select value={role} onChange={(event) => setRole(event.target.value as 'user' | 'admin')}><option value="user">User</option><option value="admin">Server admin</option></select></label>
        {error && <p className="h-error" role="alert">{error}</p>}
        <button className="h-btn is-primary is-lg" type="submit">Create account</button>
      </form>
    </Modal>
  )
}

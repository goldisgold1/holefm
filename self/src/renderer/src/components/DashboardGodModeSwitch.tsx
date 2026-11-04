import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldAlert } from 'lucide-react'
import type { HudSnapshot, TimeTrackingSettings, UniversalGodModeState, UniversalGodModeTarget } from '@shared/contracts'
import { Button, ErrorNotice, Modal } from './ui'
import {
  generateGodModePassword,
  godModeExitChallenge,
  godModeExitReady,
  godModeReflectionSentenceCount
} from '../god-mode-challenge'

export function DashboardGodModeSwitch({ hud }: { hud?: HudSnapshot }) {
  const queryClient = useQueryClient()
  const control = useQuery({
    queryKey: ['dashboard-god-mode'],
    queryFn: async (): Promise<{ state: UniversalGodModeState; settings: TimeTrackingSettings }> => {
      const [state, settings] = await Promise.all([
        window.transcendence.timeTracking.getUniversalGodMode(),
        window.transcendence.timeTracking.getSettings()
      ])
      return { state, settings }
    },
    refetchInterval: 15_000
  })
  const [setupOpen, setSetupOpen] = useState(false)
  const [giveUpOpen, setGiveUpOpen] = useState(false)
  const [targetKey, setTargetKey] = useState('')
  const [giveUpText, setGiveUpText] = useState('')
  const [giveUpReflection, setGiveUpReflection] = useState('')
  const [giveUpPassword, setGiveUpPassword] = useState('')
  const [activationPassword, setActivationPassword] = useState('')
  const [passwordWrittenDown, setPasswordWrittenDown] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()

  useEffect(() => window.transcendence.focus.onChanged(() => {
    void control.refetch()
    void queryClient.invalidateQueries({ queryKey: ['command-center'] })
  }), [control, queryClient])

  const state = control.data?.state
  const exitDifficulty = control.data?.settings.godModeExitDifficulty ?? 1
  const activeExitDifficulty = state?.exitDifficulty ?? 1
  const active = state?.active === true
  const targetProgress = state?.targetKind === 'input_goal'
    ? hud?.goals.find((goal) => goal.id === state.targetId)?.inputCompletion ?? 0
    : hud?.availableKpis.find((kpi) => kpi.metricId === state?.targetId)?.completion ?? 0
  const dayElapsed = (() => {
    if (!hud?.generatedAt) return 0
    const current = new Date(hud.generatedAt)
    const toMinutes = (value: string): number => {
      const [hours = 0, minutes = 0] = value.split(':').map(Number)
      return hours * 60 + minutes
    }
    const start = toMinutes(hud.preferences.dayStartTime || '06:00')
    let end = toMinutes(hud.preferences.dayEndTime || '23:00')
    if (end <= start) end += 24 * 60
    let nowMinutes = current.getHours() * 60 + current.getMinutes()
    if (nowMinutes < start && end > 24 * 60) nowMinutes += 24 * 60
    return Math.max(0, Math.min(100, Math.round((nowMinutes - start) / Math.max(1, end - start) * 100)))
  })()

  function openSetup(): void {
    setActivationPassword(exitDifficulty === 3 ? generateGodModePassword() : '')
    setPasswordWrittenDown(false)
    setError(undefined)
    setSetupOpen(true)
  }

  function openGiveUp(): void {
    setGiveUpText('')
    setGiveUpReflection('')
    setGiveUpPassword('')
    setError(undefined)
    setGiveUpOpen(true)
  }

  async function start(): Promise<void> {
    const [kind, id] = targetKey.split(':', 2)
    const goal = kind === 'input_goal' ? hud?.goals.find((item) => item.id === id) : undefined
    const kpi = kind === 'daily_kpi' ? hud?.availableKpis.find((item) => item.metricId === id && item.cadence === 'daily') : undefined
    const target: UniversalGodModeTarget | undefined = goal
      ? { kind: 'input_goal', id: goal.id, title: goal.title }
      : kpi
        ? { kind: 'daily_kpi', id: kpi.metricId, title: kpi.name }
        : undefined
    if (!target) return
    setBusy(true)
    setError(undefined)
    try {
      await window.transcendence.timeTracking.startUniversalGodMode({ target, exitPassword: exitDifficulty === 3 ? activationPassword : undefined })
      setSetupOpen(false)
      setActivationPassword('')
      setPasswordWrittenDown(false)
      await control.refetch()
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }

  async function giveUp(): Promise<void> {
    if (!godModeExitReady(activeExitDifficulty, giveUpText, giveUpReflection, giveUpPassword)) return
    setBusy(true)
    setError(undefined)
    try {
      await window.transcendence.timeTracking.endUniversalGodMode(godModeExitChallenge(activeExitDifficulty, giveUpText, giveUpReflection, giveUpPassword))
      setGiveUpOpen(false)
      setGiveUpText('')
      setGiveUpReflection('')
      setGiveUpPassword('')
      await control.refetch()
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }

  return <div className={`dashboard-god-mode${active ? ' is-active' : ''}`}>
    <button type="button" role="switch" aria-checked={active} aria-label={active ? 'God Mode is on; hover to give up' : 'Switch on God Mode'} className={`dashboard-god-switch${active ? ' is-on' : ''}`} onClick={() => active ? openGiveUp() : openSetup()}><i /><span><b>GOD MODE</b><small>{active ? `ON · L${activeExitDifficulty}` : `OFF · L${exitDifficulty}`}</small></span>{active && <em>GIVE UP</em>}</button>
    <div className="dashboard-god-mode-copy"><strong>{active ? state?.targetTitle : 'No commitment active'}</strong><small>{active ? `${Math.round(Number(targetProgress) || 0)}% of unlock target` : 'Bind to an Input Goal or today KPI'}</small>{active && <div className="progress-track"><div style={{ width: `${Math.max(0, Math.min(100, Number(targetProgress) || 0))}%` }} /></div>}</div>
    <div className="dashboard-day-elapsed"><span>DAY ELAPSED</span><strong>{dayElapsed}%</strong><i><b style={{ width: `${dayElapsed}%` }} /></i></div>
    <Modal open={setupOpen} onOpenChange={setSetupOpen} title="Switch on Universal God Mode" description={`Choose what you must finish. Level ${exitDifficulty} surrender rules will be locked in at activation.`}><div className="dashboard-god-dialog"><ErrorNotice error={error} /><label><span>Unlock condition</span><select aria-label="Dashboard God Mode target" value={targetKey} onChange={(event) => setTargetKey(event.target.value)}><option value="">Choose an Input Goal or today KPI…</option><optgroup label="Input Goals">{hud?.goals.filter((goal) => goal.inputCompletion != null && goal.inputCompletion < 100).map((goal) => <option key={goal.id} value={`input_goal:${goal.id}`}>{goal.title} · {Math.round(goal.inputCompletion ?? 0)}%</option>)}</optgroup><optgroup label="Today KPIs">{hud?.availableKpis.filter((kpi) => kpi.cadence === 'daily' && kpi.completion < 100).map((kpi) => <option key={kpi.metricId} value={`daily_kpi:${kpi.metricId}`}>{kpi.name} · {Math.round(kpi.completion)}%</option>)}</optgroup></select></label><p><ShieldAlert size={14} /> This snapshots your current Non-Focus categories. Reaching the target still ends God Mode automatically.</p>{exitDifficulty === 3 && <div className="god-mode-password-setup"><span>ONE-TIME EXIT PASSWORD · WRITE THIS DOWN</span><code onCopy={(event) => event.preventDefault()} onContextMenu={(event) => event.preventDefault()}>{activationPassword}</code><small>This password is shown only before activation. Write it physically and hide it; copy is disabled.</small><label><input type="checkbox" checked={passwordWrittenDown} onChange={(event) => setPasswordWrittenDown(event.target.checked)} /><b>I wrote the 20 characters down exactly.</b></label></div>}<div className="dialog-actions"><Button variant="secondary" onClick={() => setSetupOpen(false)}>Cancel</Button><Button disabled={!targetKey || busy || (exitDifficulty === 3 && (!passwordWrittenDown || activationPassword.length !== 20))} onClick={() => void start()}>{busy ? 'Switching on…' : 'Switch on God Mode'}</Button></div></div></Modal>
    <Modal open={giveUpOpen} onOpenChange={setGiveUpOpen} title={`GIVE UP? · LEVEL ${activeExitDifficulty}`} description={`You assigned “${state?.targetTitle || 'this target'}”. Reaching 100% ends the block without surrendering.`}><div className="dashboard-god-dialog give-up"><ErrorNotice error={error} />{activeExitDifficulty === 1 ? <><p>Manually type <strong>GIVE UP</strong> to abandon the commitment.</p><input autoFocus aria-label="Dashboard type GIVE UP" value={giveUpText} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setGiveUpText(event.target.value)} placeholder="GIVE UP" /></> : <><p>Manually write ten complete sentences about <strong>{state?.targetTitle || 'your assigned goal'}</strong> and why you should achieve it. Paste and drop are disabled.</p><textarea autoFocus aria-label="God Mode ten sentence reflection" rows={9} value={giveUpReflection} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setGiveUpReflection(event.target.value)} placeholder="Write the full reflection here…" /><small className={godModeReflectionSentenceCount(giveUpReflection) >= 10 ? 'is-ready' : ''}>{godModeReflectionSentenceCount(giveUpReflection)} / 10 complete sentences</small>{activeExitDifficulty === 3 && <label><span>Manually type the password you wrote down</span><input aria-label="God Mode Level 3 password" value={giveUpPassword} maxLength={20} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setGiveUpPassword(event.target.value)} placeholder="20-character password" /><small>{giveUpPassword.length} / 20 characters</small></label>}</>}<div className="dialog-actions"><Button variant="secondary" onClick={() => setGiveUpOpen(false)}>Keep going</Button><button className="dashboard-give-up" disabled={!godModeExitReady(activeExitDifficulty, giveUpText, giveUpReflection, giveUpPassword) || busy} onClick={() => void giveUp()}>GIVE UP</button></div></div></Modal>
  </div>
}

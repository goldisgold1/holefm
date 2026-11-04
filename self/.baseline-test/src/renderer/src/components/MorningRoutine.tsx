import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Pencil, Plus, ShieldAlert, Sunrise, Trash2, X } from 'lucide-react'
import type { MorningRoutineItem } from '@shared/contracts'
import { localDateKey } from '@shared/dates'
import './morning-routine.css'

const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

export function MorningRoutine({ hud = false, onClose }: { hud?: boolean; onClose?: () => void }) {
  const client = useQueryClient()
  const [date, setDate] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [draft, setDraft] = useState<MorningRoutineItem>()
  const [resistanceItem, setResistanceItem] = useState('')
  const [thought, setThought] = useState('')
  const query = useQuery({
    queryKey: ['morning-routine', date],
    queryFn: () => window.transcendence.morningRoutine.overview(date || undefined),
    refetchInterval: 30_000
  })
  useEffect(() => window.transcendence.hud.onChanged(() => {
    void client.invalidateQueries({ queryKey: ['morning-routine'] })
  }), [client])
  useEffect(() => {
    if (!feedback) return
    const timeout = window.setTimeout(() => setFeedback(''), 5000)
    return () => window.clearTimeout(timeout)
  }, [feedback])
  useEffect(() => {
    if (!onClose) return
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [onClose])

  async function act(action: () => Promise<unknown>): Promise<void> {
    setBusy(true)
    setError('')
    try {
      await action()
      await Promise.all(['morning-routine', 'gamification', 'progression', 'areas', 'entities', 'workspace-records']
        .map((key) => client.invalidateQueries({ queryKey: [key] })))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save the routine.') }
    finally { setBusy(false) }
  }

  const data = query.data
  const historical = Boolean(data && data.date !== data.today)
  const weekday = new Date((data?.date ?? localDateKey()) + 'T12:00:00').getDay()
  const scheduled = data?.items.filter((item) => item.active && item.weekdays.includes(weekday)) ?? []
  const rows = historical ? data?.checks.map((check) => ({ id: check.itemId, title: check.title })) ?? [] : scheduled
  const completed = rows.filter((item) => data?.checks.find((check) => check.itemId === item.id)?.completed).length

  async function toggle(itemId: string, done: boolean): Promise<void> {
    if (!data) return
    await act(async () => {
      const result = await window.transcendence.morningRoutine.check({ itemId, date: data.date, completed: done })
      client.setQueryData(['morning-routine', date], result)
      const check = result.checks.find((entry) => entry.itemId === itemId)
      setFeedback(done ? '+' + (check?.rewardXp ?? 0) + ' XP · +' + (check?.rewardCoins ?? 0) + ' Coins' : 'Unchecked · reward corrected')
    })
  }

  return <section className={'morning-routine' + (hud ? ' is-hud' : '')} aria-label="Morning routine">
    <header className="morning-heading">
      <Sunrise size={16} /><strong>Morning routine</strong>
      <span>{completed}/{rows.length} done</span>
      {!hud && <input aria-label="Review routine date" type="date" max={localDateKey()} value={date || data?.date || localDateKey()} onChange={(event) => setDate(event.target.value)} />}
      {onClose && <button aria-label="Close morning routine" onClick={onClose}><X size={15} /></button>}
    </header>
    <div className="morning-scroll">
      {!!data?.whyLines.length && <div className="morning-why"><small>MY WHY</small><ol>{data.whyLines.map((line, index) => <li key={index}>{line}</li>)}</ol></div>}
      {data && !data.whyLines.length && <p className="morning-note">Your WHY chain will appear here when you set it in Drive Vacuum.</p>}
      {error || query.error ? <p role="alert" className="morning-error">{error || String(query.error)}</p> : null}
      {feedback && <p className="morning-feedback" role="status">{feedback}</p>}
      {query.isPending && <p className="morning-note">Loading your morning…</p>}
      {!query.isPending && !rows.length && <p className="morning-note">{historical ? 'No saved routine for this day.' : hud ? 'Add your checklist on the Morning routine page in Transcendence OS.' : 'Add your first recurring checklist item below.'}</p>}
      <div className="morning-items">{rows.map((item) => {
        const check = data?.checks.find((entry) => entry.itemId === item.id)
        return <div className={'morning-item' + (check?.completed ? ' is-done' : '')} key={item.id}>
          <button role="checkbox" aria-checked={Boolean(check?.completed)} aria-label={item.title} className="morning-check"
            disabled={busy || historical} onClick={() => void toggle(item.id, !check?.completed)}>{check?.completed && <Check size={14} />}</button>
          <div className="morning-item-copy"><strong>{item.title}</strong>
            {check?.resistanceThought && <small>{check.completed ? 'Resistance overcome' : 'Resistance felt'} · {check.resistanceThought}</small>}
          </div>
          {data?.reward.enabled && <small className="morning-payout">{check?.rewardXp ?? data.reward.xp} XP · {check?.rewardCoins ?? data.reward.coins}c</small>}
          {!historical && !check?.completed && <button className="morning-resistance" disabled={busy} title="Resistance felt" aria-label={'Resistance felt: ' + item.title} onClick={() => { setResistanceItem(item.id); setThought(check?.resistanceThought ?? '') }}><ShieldAlert size={14} /><span>Resistance felt</span></button>}
        </div>
      })}</div>
      {resistanceItem && !historical && <form className="morning-editor" onSubmit={(event) => {
        event.preventDefault()
        if (!data) return
        void act(async () => {
          await window.transcendence.morningRoutine.feelResistance({ itemId: resistanceItem, date: data.date, thought })
          setResistanceItem(''); setThought('')
        })
      }}>
        <label>What resistance do you feel?<textarea autoFocus required maxLength={2000} rows={2} value={thought} onChange={(event) => setThought(event.target.value)} /></label>
        <small>Log it, then complete this routine item to mark it overcome. Your timer stays unchanged.</small>
        <div className="morning-actions"><button disabled={busy || !thought.trim()}>Save resistance</button><button type="button" onClick={() => setResistanceItem('')}>Cancel</button></div>
      </form>}
      {historical && <p className="morning-note">Saved daily history · read only</p>}
      {!hud && !historical && <div className="morning-manage">
        <header><strong>Recurring checklist</strong><button disabled={busy} onClick={() => setDraft({ id: 'morning_' + crypto.randomUUID(), title: '', weekdays: [0, 1, 2, 3, 4, 5, 6], active: true, sortOrder: data?.items.length ?? 0 })}><Plus size={14} />Add item</button></header>
        {data?.items.map((item) => <div className="morning-definition" key={item.id}>
          <span><strong>{item.title}</strong><small>{item.active ? item.weekdays.length === 7 ? 'Every day' : item.weekdays.map((day) => days[day]).join(' · ') : 'Paused'}</small></span>
          <button aria-label={'Edit ' + item.title} onClick={() => setDraft({ ...item, weekdays: [...item.weekdays] })}><Pencil size={14} /></button>
          <button disabled={busy} aria-label={'Delete ' + item.title} onClick={() => { if (window.confirm('Remove “' + item.title + '” from the recurring checklist? Saved days and earned rewards stay intact.')) void act(() => window.transcendence.morningRoutine.remove(item.id)) }}><Trash2 size={14} /></button>
        </div>)}
        {draft && <form className="morning-editor" onSubmit={(event) => { event.preventDefault(); void act(async () => { await window.transcendence.morningRoutine.save(draft); setDraft(undefined) }) }}>
          <label>Item name<input autoFocus required maxLength={240} value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} placeholder="e.g. Drink water" /></label>
          <fieldset><legend>Repeat on</legend><div className="morning-days">{days.map((day, index) => <button type="button" key={day} aria-pressed={draft.weekdays.includes(index)} onClick={() => setDraft({ ...draft, weekdays: draft.weekdays.includes(index) ? draft.weekdays.filter((value) => value !== index) : [...draft.weekdays, index].sort() })}>{day}</button>)}</div></fieldset>
          <label className="morning-active"><input type="checkbox" checked={draft.active} onChange={(event) => setDraft({ ...draft, active: event.target.checked })} />Enabled</label>
          <div className="morning-actions"><button disabled={busy || !draft.title.trim() || !draft.weekdays.length}>Save item</button><button type="button" onClick={() => setDraft(undefined)}>Cancel</button></div>
        </form>}
      </div>}
    </div>
  </section>
}

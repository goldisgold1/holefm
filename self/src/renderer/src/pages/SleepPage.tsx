import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { BedDouble, Clock3, MoonStar, Save, Trash2 } from 'lucide-react'
import { localDateKey } from '@shared/dates'
import type { SleepLog, SleepLogInput } from '@shared/contracts'
import { Button, Card, Empty, ErrorNotice, Field, Metric, PageHeader, TextArea } from '../components/ui'

type SleepDraft = {
  date: string
  bedtime: string
  wakeTime: string
  awakeHours: string
  sleepScore: string
  remHours: string
  deepHours: string
  awakenings: string
  notes: string
}

function two(value: number): string {
  return String(value).padStart(2, '0')
}

function localDateTimeValue(value: string | Date): string {
  const date = value instanceof Date ? value : new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}T${two(date.getHours())}:${two(date.getMinutes())}`
}

function freshDraft(date = localDateKey()): SleepDraft {
  const wakeTime = new Date(`${date}T04:00:00`)
  const bedtime = new Date(wakeTime.getTime() - 8 * 60 * 60_000)
  return {
    date,
    bedtime: localDateTimeValue(bedtime),
    wakeTime: localDateTimeValue(wakeTime),
    awakeHours: '0',
    sleepScore: '',
    remHours: '',
    deepHours: '',
    awakenings: '',
    notes: ''
  }
}

function draftFromLog(log: SleepLog): SleepDraft {
  return {
    date: log.date,
    bedtime: localDateTimeValue(log.bedtime),
    wakeTime: localDateTimeValue(log.wakeTime),
    awakeHours: String(Number((log.awakeMinutes / 60).toFixed(2))),
    sleepScore: log.sleepScore == null ? '' : String(log.sleepScore),
    remHours: log.remMinutes == null ? '' : String(Number((log.remMinutes / 60).toFixed(2))),
    deepHours: log.deepMinutes == null ? '' : String(Number((log.deepMinutes / 60).toFixed(2))),
    awakenings: log.awakenings == null ? '' : String(log.awakenings),
    notes: log.notes
  }
}

function optionalNumber(value: string): number | null {
  return value.trim() === '' ? null : Number(value)
}

function hoursLabel(minutes: number | null): string {
  if (minutes == null) return '—'
  const hours = Math.floor(minutes / 60)
  const remainder = minutes % 60
  return `${hours}h ${two(remainder)}m`
}

function clockLabel(value: string): string {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—'
}

export function SleepPage() {
  const queryClient = useQueryClient()
  const [selectedDate, setSelectedDate] = useState(localDateKey())
  const [draftPatch, setDraftPatch] = useState<Partial<SleepDraft>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const overview = useQuery({
    queryKey: ['sleep', selectedDate],
    queryFn: () => window.transcendence.sleep.overview(selectedDate)
  })

  const draft: SleepDraft = {
    ...(overview.data?.current ? draftFromLog(overview.data.current) : freshDraft(selectedDate)),
    ...draftPatch
  }

  const preview = (() => {
    const bedtime = new Date(draft.bedtime)
    const wakeTime = new Date(draft.wakeTime)
    const elapsed = Math.round((wakeTime.getTime() - bedtime.getTime()) / 60_000)
    const awake = Math.round((optionalNumber(draft.awakeHours) ?? 0) * 60)
    return Number.isFinite(elapsed) && elapsed > awake ? elapsed - awake : null
  })()

  function set<K extends keyof SleepDraft>(key: K, value: SleepDraft[K]): void {
    setDraftPatch((current) => ({ ...current, [key]: value }))
  }

  async function save(): Promise<void> {
    setBusy(true)
    setError(undefined)
    try {
      const input: SleepLogInput = {
        id: overview.data?.current?.id,
        date: draft.date,
        bedtime: draft.bedtime,
        wakeTime: draft.wakeTime,
        awakeMinutes: optionalNumber(draft.awakeHours) == null ? null : Number(draft.awakeHours) * 60,
        sleepScore: optionalNumber(draft.sleepScore),
        remMinutes: optionalNumber(draft.remHours) == null ? null : Number(draft.remHours) * 60,
        deepMinutes: optionalNumber(draft.deepHours) == null ? null : Number(draft.deepHours) * 60,
        awakenings: optionalNumber(draft.awakenings),
        notes: draft.notes
      }
      await window.transcendence.sleep.save(input)
      setDraftPatch({})
      await queryClient.invalidateQueries()
    } catch (nextError) {
      setError(nextError)
    } finally {
      setBusy(false)
    }
  }

  async function remove(log: SleepLog): Promise<void> {
    setBusy(true)
    setError(undefined)
    try {
      await window.transcendence.sleep.remove(log.id)
      await queryClient.invalidateQueries()
    } catch (nextError) {
      setError(nextError)
    } finally {
      setBusy(false)
    }
  }

  const data = overview.data
  return <div className="sleep-page">
    <PageHeader
      eyebrow="RECOVERY"
      title="Sleep"
      description="Log one sleep session per wake date. Total sleep is calculated from bedtime, wake time, and time awake, then synced to your Sleep KPI."
      actions={<Link to="/fitness"><Button variant="secondary"><BedDouble size={14} /> Fitness tracker</Button></Link>}
    />

    <div className="sleep-summary-grid">
      <Metric label="Sleep" value={hoursLabel(data?.current?.sleepMinutes ?? preview)} detail={data?.current ? `${clockLabel(data.current.bedtime)} → ${clockLabel(data.current.wakeTime)}` : 'current entry'} tone={(data?.current?.sleepMinutes ?? preview ?? 0) >= 420 ? 'good' : 'neutral'} />
      <Metric label="Sleep score" value={data?.current?.sleepScore ?? '—'} detail="0–100" tone={(data?.current?.sleepScore ?? 0) >= 80 ? 'good' : 'neutral'} />
      <Metric label="7-day sleep" value={hoursLabel(data?.averages7d.sleepMinutes ?? null)} detail="average logged nights" />
      <Metric label="7-day score" value={data?.averages7d.sleepScore ?? '—'} detail="average logged score" />
    </div>

    <div className="sleep-layout">
      <Card className="sleep-entry-card">
        <header><div><MoonStar size={18} /><h2>{data?.current ? 'Edit sleep' : 'Log sleep'}</h2></div><span>Wake date</span></header>
        <div className="sleep-time-grid">
          <Field label="Wake date" type="date" value={draft.date} onChange={(event) => { setSelectedDate(event.target.value); setDraftPatch({}) }} />
          <Field label="Bedtime" type="datetime-local" value={draft.bedtime} onChange={(event) => set('bedtime', event.target.value)} />
          <Field label="Wake time" type="datetime-local" value={draft.wakeTime} onChange={(event) => set('wakeTime', event.target.value)} />
          <Field label="Time awake (hours)" type="number" min="0" max="24" step="0.05" value={draft.awakeHours} onChange={(event) => set('awakeHours', event.target.value)} hint="subtracts from time in bed" />
        </div>
        <div className="sleep-stage-grid">
          <Field label="Sleep score" type="number" min="0" max="100" step="1" value={draft.sleepScore} onChange={(event) => set('sleepScore', event.target.value)} />
          <Field label="REM sleep (hours)" type="number" min="0" max="24" step="0.05" value={draft.remHours} onChange={(event) => set('remHours', event.target.value)} />
          <Field label="Deep sleep (hours)" type="number" min="0" max="24" step="0.05" value={draft.deepHours} onChange={(event) => set('deepHours', event.target.value)} />
          <Field label="Awakenings" type="number" min="0" step="1" value={draft.awakenings} onChange={(event) => set('awakenings', event.target.value)} />
        </div>
        <TextArea label="Notes" value={draft.notes} onChange={(event) => set('notes', event.target.value)} placeholder="Late meal, caffeine, room temperature, dreams, recovery…" />
        <div className="sleep-entry-actions">
          <div><Clock3 size={14} /><span>Calculated sleep</span><strong>{hoursLabel(preview)}</strong></div>
          <Button disabled={busy} onClick={() => void save()}><Save size={14} /> Save sleep</Button>
        </div>
        <ErrorNotice error={error ?? overview.error} />
      </Card>

      <Card className="sleep-stage-card">
        <header><div><BedDouble size={18} /><h2>Last sleep</h2></div><span>{data?.current?.date ?? selectedDate}</span></header>
        {data?.current ? <>
          <div className="sleep-stage-breakdown">
            <article><span>Time in bed</span><strong>{hoursLabel(data.current.timeInBedMinutes)}</strong></article>
            <article><span>Asleep</span><strong>{hoursLabel(data.current.sleepMinutes)}</strong></article>
            <article><span>REM</span><strong>{hoursLabel(data.current.remMinutes)}</strong></article>
            <article><span>Deep</span><strong>{hoursLabel(data.current.deepMinutes)}</strong></article>
            <article><span>Awake</span><strong>{hoursLabel(data.current.awakeMinutes)}</strong></article>
            <article><span>Awakenings</span><strong>{data.current.awakenings ?? '—'}</strong></article>
          </div>
          <div className="sleep-stage-bar" aria-label="Sleep stage share">
            <i className="is-deep" style={{ width: `${Math.min(100, ((data.current.deepMinutes ?? 0) / data.current.sleepMinutes) * 100)}%` }} />
            <i className="is-rem" style={{ width: `${Math.min(100, ((data.current.remMinutes ?? 0) / data.current.sleepMinutes) * 100)}%` }} />
          </div>
          <small className="sleep-stage-key"><span><i className="is-deep" /> Deep</span><span><i className="is-rem" /> REM</span><span>Remaining sleep</span></small>
        </> : <Empty>No sleep logged for this wake date.</Empty>}
      </Card>
    </div>

    <Card className="sleep-history-card">
      <header><div><Clock3 size={18} /><h2>Recent sleep</h2></div><span>Last 14 logs</span></header>
      <div className="sleep-history-list">
        {data?.recent.map((log) => <article key={log.id}>
          <button type="button" onClick={() => { setSelectedDate(log.date); setDraftPatch({}) }}>
            <strong>{new Date(`${log.date}T00:00:00`).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}</strong>
            <span>{clockLabel(log.bedtime)} → {clockLabel(log.wakeTime)}</span>
          </button>
          <b>{hoursLabel(log.sleepMinutes)}</b>
          <span>Score {log.sleepScore ?? '—'}</span>
          <span>REM {hoursLabel(log.remMinutes)}</span>
          <span>Deep {hoursLabel(log.deepMinutes)}</span>
          <button type="button" className="sleep-delete" aria-label={`Delete sleep for ${log.date}`} disabled={busy} onClick={() => void remove(log)}><Trash2 size={13} /></button>
        </article>)}
        {!data?.recent.length && <Empty>No sleep logs yet.</Empty>}
      </div>
    </Card>
  </div>
}

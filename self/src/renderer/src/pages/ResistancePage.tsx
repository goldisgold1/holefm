import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Archive, CheckCircle2, Clock3, Database, Pencil, Plus, Search, ShieldAlert, Sparkles } from 'lucide-react'
import type { EntityRecord, HudResistanceAnalytics } from '@shared/contracts'
import { localDateKey } from '@shared/dates'
import { RESISTANCE_TYPES, resistanceTypeLabel, type ResistanceType } from '@shared/resistance'
import { useWorkspaceRecords } from '../hooks'
import { Button, Empty, ErrorNotice, Modal, PageHeader, StatusBadge } from '../components/ui'

type ResistanceFilter = 'all' | 'today' | 'open' | 'failed' | 'overcame'

function wasOvercome(record: EntityRecord): boolean {
  return record.defeated === true
    || record.resolved === true
    || String(record.defeated).toLowerCase() === 'true'
    || String(record.resolved).toLowerCase() === 'true'
    || ['resolved', 'defeated', 'overcame', 'overcome'].includes(String(record.status ?? '').toLowerCase())
}

function wasFailed(record: EntityRecord): boolean {
  return record.failed === true
    || String(record.failed).toLowerCase() === 'true'
    || String(record.status ?? '').toLowerCase() === 'failed'
}

function recordDate(record: EntityRecord): string {
  return String(record.date ?? record.createdAt ?? record.updatedAt ?? '').slice(0, 10)
}

function recordTimestamp(record: EntityRecord): number {
  for (const candidate of [record.defeatedAt, record.resolvedAt, record.createdAt, record.updatedAt, record.date]) {
    const value = candidate && typeof candidate === 'object'
      ? (candidate as Record<string, unknown>).start ?? (candidate as Record<string, unknown>).startAt
      : candidate
    const parsed = Date.parse(String(value ?? ''))
    if (Number.isFinite(parsed)) return parsed
  }
  return 0
}

function formatDuration(seconds: number): string {
  if (!seconds) return '—'
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.round(seconds % 3600 / 60)
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`
}

function blankResistance(): EntityRecord {
  return {
    id: `resistance_${crypto.randomUUID()}`,
    title: '',
    date: localDateKey(),
    status: 'Observed',
    resistanceType: 'uncertainty',
    severity: 'medium',
    exactThought: '',
    rawThought: '',
    defeated: false,
    resolved: false
  }
}

function ResistanceEditor({ record, save, close }: { record?: EntityRecord; save: (record: EntityRecord) => Promise<void>; close: () => void }) {
  const [draft, setDraft] = useState<EntityRecord>(record ? { ...record } : blankResistance())
  const [error, setError] = useState<unknown>()
  const overcame = wasOvercome(draft)
  const failed = wasFailed(draft)
  const set = (key: string, value: unknown): void => setDraft((current) => ({ ...current, [key]: value }))

  async function submit(): Promise<void> {
    const thought = String(draft.exactThought ?? draft.rawThought ?? '').trim()
    const type = String(draft.resistanceType ?? 'uncertainty') as ResistanceType
    const nextOvercame = wasOvercome(draft)
    const nextFailed = wasFailed(draft) && !nextOvercame
    const resolvedAt = nextOvercame ? String(draft.defeatedAt ?? draft.resolvedAt ?? new Date().toISOString()) : undefined
    const failedAt = nextFailed ? String(draft.failedAt ?? new Date().toISOString()) : undefined
    try {
      await save({
        ...draft,
        title: String(draft.title ?? '').trim() || resistanceTypeLabel(type),
        date: String(draft.date ?? localDateKey()).slice(0, 10),
        resistanceType: type,
        exactThought: thought,
        rawThought: thought,
        defeated: nextOvercame,
        resolved: nextOvercame,
        failed: nextFailed,
        status: nextOvercame ? 'Resolved' : nextFailed ? 'Failed' : 'Observed',
        defeatedAt: resolvedAt,
        resolvedAt,
        failedAt
      })
      close()
    } catch (cause) {
      setError(cause)
    }
  }

  return <div className="resistance-record-editor">
    <label><span>Exact thought</span><textarea autoFocus rows={4} value={String(draft.exactThought ?? draft.rawThought ?? '')} placeholder="The exact thought that tried to pull you away…" onChange={(event) => set('exactThought', event.target.value)} /></label>
    <div className="resistance-editor-grid">
      <label><span>Type</span><select value={String(draft.resistanceType ?? 'uncertainty')} onChange={(event) => set('resistanceType', event.target.value)}>{RESISTANCE_TYPES.map((type) => <option key={type} value={type}>{resistanceTypeLabel(type)}</option>)}</select></label>
      <label><span>Severity</span><select value={String(draft.severity ?? 'medium')} onChange={(event) => set('severity', event.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
      <label><span>Date</span><input type="date" value={String(draft.date ?? localDateKey()).slice(0, 10)} onChange={(event) => set('date', event.target.value)} /></label>
      <label><span>Outcome</span><select value={overcame ? 'Resolved' : failed ? 'Failed' : 'Observed'} onChange={(event) => {
        const status = event.target.value
        const at = new Date().toISOString()
        setDraft((current) => ({ ...current, status, defeated: status === 'Resolved', resolved: status === 'Resolved', failed: status === 'Failed', defeatedAt: status === 'Resolved' ? current.defeatedAt ?? at : undefined, resolvedAt: status === 'Resolved' ? current.resolvedAt ?? at : undefined, failedAt: status === 'Failed' ? current.failedAt ?? at : undefined }))
      }}><option value="Observed">Open</option><option value="Failed">Failed</option><option value="Resolved">Overcame</option></select></label>
    </div>
    <label><span>Short label <small>optional</small></span><input value={String(draft.title ?? '')} placeholder={resistanceTypeLabel(String(draft.resistanceType ?? 'uncertainty'))} onChange={(event) => set('title', event.target.value)} /></label>
    <ErrorNotice error={error} />
    <div className="resistance-editor-actions"><Button variant="ghost" onClick={close}>Cancel</Button><Button disabled={!String(draft.exactThought ?? draft.rawThought ?? '').trim()} onClick={() => void submit()}>{record ? 'Save changes' : 'Log resistance'}</Button></div>
  </div>
}

export function ResistancePage() {
  const records = useWorkspaceRecords('db_resistance')
  const queryClient = useQueryClient()
  const snapshot = useQuery({ queryKey: ['hud', 'resistance-page'], queryFn: () => window.transcendence.hud.getSnapshot(), refetchInterval: 15_000 })
  const [filter, setFilter] = useState<ResistanceFilter>('all')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<EntityRecord>()
  const [editorOpen, setEditorOpen] = useState(false)
  const [visibleCount, setVisibleCount] = useState(40)
  const analytics: HudResistanceAnalytics = snapshot.data?.resistance.analytics ?? {
    loggedToday: 0, loggedWeek: 0, loggedMonth: 0, loggedTotal: 0,
    overcameToday: 0, overcameWeek: 0, overcameMonth: 0, overcameTotal: 0,
    failedToday: 0, failedWeek: 0, failedMonth: 0, failedTotal: 0,
    overcomeRate: 0, averageWorkAfterResistanceSeconds: 0, workAfterResistanceSamples: 0
  }
  const today = localDateKey()
  const filtered = useMemo(() => records.records
    .filter((record) => filter === 'all' || filter === 'today' && recordDate(record) === today || filter === 'open' && !wasOvercome(record) && !wasFailed(record) || filter === 'failed' && wasFailed(record) || filter === 'overcame' && wasOvercome(record))
    .filter((record) => !search || [record.title, record.exactThought, record.rawThought, record.resistanceType, record.severity].some((value) => String(value ?? '').toLowerCase().includes(search.toLowerCase())))
    .sort((a, b) => recordTimestamp(b) - recordTimestamp(a)), [filter, records.records, search, today])
  const shown = filtered.slice(0, visibleCount)
  const typeCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const record of records.records) {
      const type = String(record.resistanceType ?? 'uncertainty')
      counts.set(type, (counts.get(type) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [records.records])
  const maxTypeCount = typeCounts[0]?.[1] ?? 1

  useEffect(() => window.transcendence.hud.onChanged(() => {
    void queryClient.invalidateQueries({ queryKey: ['hud', 'resistance-page'] })
    void queryClient.invalidateQueries({ queryKey: ['workspace-records', 'db_resistance'] })
  }), [queryClient])

  async function save(record: EntityRecord): Promise<void> {
    await records.save(record)
    await queryClient.invalidateQueries({ queryKey: ['hud', 'resistance-page'] })
  }

  async function toggleOutcome(record: EntityRecord): Promise<void> {
    const next = !wasOvercome(record)
    const at = next ? new Date().toISOString() : undefined
    await save({ ...record, defeated: next, resolved: next, status: next ? 'Resolved' : 'Observed', defeatedAt: at, resolvedAt: at })
  }

  async function archive(record: EntityRecord): Promise<void> {
    await records.archive(record.id)
    await Promise.all([
      queryClient.refetchQueries({ queryKey: ['workspace-records', 'db_resistance'] }),
      queryClient.refetchQueries({ queryKey: ['hud', 'resistance-page'] }),
      queryClient.invalidateQueries({ queryKey: ['command-center'] })
    ])
  }

  const tiles = [
    { label: 'Today', value: analytics.loggedToday, note: `${analytics.overcameToday} overcame` },
    { label: 'This week', value: analytics.loggedWeek, note: `${analytics.overcameWeek} overcame` },
    { label: 'This month', value: analytics.loggedMonth, note: `${analytics.overcameMonth} overcame` },
    { label: 'Failed', value: analytics.failedTotal, note: `${analytics.failedToday} today` },
    { label: 'Win rate', value: `${Math.round(analytics.overcomeRate)}%`, note: `${analytics.overcameTotal}/${analytics.loggedTotal} lifetime` },
    { label: 'Avg work after', value: formatDuration(analytics.averageWorkAfterResistanceSeconds), note: `${analytics.workAfterResistanceSamples} sampled victories` }
  ]

  return <div className="resistance-page">
    <PageHeader eyebrow="RESISTANCE TRAINING" title="Resistance" description="Name it. Beat it. Return to work. Every HUD encounter and manual log lives here." actions={<><Link to="/database/db_resistance"><Button variant="ghost"><Database size={14} /> Raw database</Button></Link><Button onClick={() => { setEditing(undefined); setEditorOpen(true) }}><Plus size={14} /> Log resistance</Button></>} />

    <section className="resistance-page-stats" aria-label="Resistance statistics">{tiles.map((tile) => <article key={tile.label}><span>{tile.label}</span><strong>{tile.value}</strong><small>{tile.note}</small></article>)}</section>

    <section className="resistance-page-insights">
      <article className="resistance-conversion-card"><header><div><Sparkles size={15} /><span>Conversion</span></div><strong>{Math.round(analytics.overcomeRate)}%</strong></header><div className="resistance-conversion-track"><i style={{ width: `${Math.max(0, Math.min(100, analytics.overcomeRate))}%` }} /></div><p>{analytics.loggedTotal ? `${analytics.overcameTotal} of ${analytics.loggedTotal} encounters became action.` : 'Your first victory starts the record.'}</p></article>
      <article className="resistance-pattern-card"><header><ShieldAlert size={15} /><span>Patterns · all time</span></header>{typeCounts.slice(0, 6).map(([type, count]) => <div key={type}><span>{resistanceTypeLabel(type)}</span><i><b style={{ width: `${count / maxTypeCount * 100}%` }} /></i><strong>{count}</strong></div>)}{!typeCounts.length && <Empty>No patterns yet.</Empty>}</article>
    </section>

    <section className="resistance-log-panel">
      <header><div><span className="eyebrow">BATTLE LOG</span><h2>What resistance said—and what you did next</h2></div><div className="resistance-log-tools"><label><Search size={13} /><input placeholder="Search thoughts or types…" value={search} onChange={(event) => { setSearch(event.target.value); setVisibleCount(40) }} /></label><div>{(['all', 'today', 'open', 'failed', 'overcame'] as ResistanceFilter[]).map((value) => <button className={filter === value ? 'active' : ''} key={value} onClick={() => { setFilter(value); setVisibleCount(40) }}>{value}</button>)}</div></div></header>
      <div className="resistance-record-list">{shown.map((record) => {
        const overcame = wasOvercome(record)
        const failed = wasFailed(record)
        const thought = String(record.exactThought ?? record.rawThought ?? record.title ?? 'Resistance logged')
        return <article className={overcame ? 'overcame' : failed ? 'failed' : 'open'} key={record.id}>
          <div className="resistance-record-state"><span><ShieldAlert size={14} /></span><i /> </div>
          <div className="resistance-record-copy"><header><div><StatusBadge tone={overcame ? 'good' : failed ? 'bad' : 'warning'}>{overcame ? 'OVERCAME' : failed ? 'FAILED' : 'OPEN'}</StatusBadge><StatusBadge>{resistanceTypeLabel(String(record.resistanceType ?? 'uncertainty'))}</StatusBadge>{Boolean(record.severity) && <small className={`severity-${String(record.severity).toLowerCase()}`}>{String(record.severity)}</small>}</div><time>{recordDate(record) || 'No date'}</time></header><strong>{thought}</strong><span>{String(record.whatNeedsDone ?? record.title ?? resistanceTypeLabel(String(record.resistanceType ?? 'uncertainty')))}</span>{Boolean(record.twoMinuteAction) && <small>2-min action · {String(record.twoMinuteAction)}</small>}{Boolean(record.focusSessionId) && <small className="resistance-focus-link"><Clock3 size={11} /> Linked to a focus session</small>}</div>
          <div className="resistance-record-actions"><button onClick={() => void toggleOutcome(record)}><CheckCircle2 size={13} />{overcame ? 'Reopen' : 'Mark overcame'}</button><button onClick={() => { setEditing(record); setEditorOpen(true) }}><Pencil size={13} />Edit</button><button className="archive" aria-label={`Archive ${String(record.title ?? 'resistance')}`} onClick={() => void archive(record)}><Archive size={13} /></button></div>
        </article>
      })}{!shown.length && <Empty>No resistance matches this view.</Empty>}</div>
      {shown.length < filtered.length && <button className="resistance-load-more" onClick={() => setVisibleCount((count) => count + 40)}>Show 40 more · {filtered.length - shown.length} remaining</button>}
    </section>

    <Modal open={editorOpen} onOpenChange={setEditorOpen} title={editing ? 'Edit resistance' : 'Log resistance'} description="One exact thought, one category, one outcome. Keep it useful—not administrative."><ResistanceEditor key={editing?.id ?? 'new'} record={editing} save={save} close={() => setEditorOpen(false)} /></Modal>
  </div>
}

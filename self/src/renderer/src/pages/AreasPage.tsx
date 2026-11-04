import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Layers3, Pencil, Plus, Save, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import type { CSSProperties } from 'react'
import type { AreaKind, EntityRecord } from '@shared/contracts'
import { Button, Card, ErrorNotice, Field, Modal, PageHeader } from '../components/ui'
import { useWorkspaceRecords } from '../hooks'

const kinds: Array<{ value: AreaKind; label: string }> = [
  { value: 'work', label: 'Work' },
  { value: 'fitness', label: 'Fitness' },
  { value: 'hobby', label: 'Hobby' },
  { value: 'custom', label: 'Custom' }
]

export function AreasPage() {
  const queryClient = useQueryClient()
  const records = useWorkspaceRecords('db_areas')
  const overview = useQuery({ queryKey: ['areas'], queryFn: () => window.transcendence.areas.overview() })
  const [drafts, setDrafts] = useState<Record<string, EntityRecord>>({})
  const [adding, setAdding] = useState(false)
  const [editingId, setEditingId] = useState<string>()
  const [error, setError] = useState<unknown>()
  const [deletingArea, setDeletingArea] = useState<{ id: string; title: string }>()
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<unknown>()

  const deleteArea = async (): Promise<void> => {
    if (!deletingArea || deleting) return
    setDeleting(true)
    setDeleteError(undefined)
    try {
      await records.archive(deletingArea.id)
      setEditingId(undefined)
      setDeletingArea(undefined)
      await queryClient.invalidateQueries({ queryKey: ['trash'] })
    } catch (cause) { setDeleteError(cause) }
    finally { setDeleting(false) }
  }

  const save = async (record: EntityRecord): Promise<void> => {
    setError(undefined)
    try {
      await records.save(record)
      setDrafts((current) => { const next = { ...current }; delete next[record.id]; return next })
      setEditingId(undefined)
      await queryClient.invalidateQueries({ queryKey: ['areas'] })
    } catch (cause) { setError(cause) }
  }

  const addArea = async (): Promise<void> => {
    setAdding(true)
    try {
      const id = `area_${crypto.randomUUID()}`
      await save({ id, title: 'New Area', kind: 'custom', color: '#8b7cf6', status: 'Active', active: true, sortOrder: records.records.length })
    } finally { setAdding(false) }
  }

  return <div className="areas-page">
    <PageHeader eyebrow="AREA MASTERY" title="Areas" description="See which part of your life earned the XP. Main XP receives everything; each Area receives only its own verified progress." actions={<Button onClick={() => void addArea()} disabled={adding}><Plus size={14} />Add Area</Button>} />
    <ErrorNotice error={error} />
    <div className="areas-grid">{(overview.data?.areas ?? []).map((area) => {
      const source = records.records.find((record) => record.id === area.id) ?? area
      const draft = drafts[area.id] ?? source
      const progress = area.requiredXp > 0 ? Math.min(100, area.currentXp / area.requiredXp * 100) : 0
      const set = (patch: Partial<EntityRecord>): void => setDrafts((current) => ({ ...current, [area.id]: { ...draft, ...patch, id: area.id } }))
      const editing = editingId === area.id
      return <Card className={`area-card${editing ? ' is-editing' : ''}`} key={area.id} style={{ '--area-color': area.color } as CSSProperties}>
        <header><div className="area-mark"><Layers3 size={15} /></div><div><span>{area.kind}</span><h2>{area.title}</h2></div><strong>LV {area.level}</strong><button type="button" className="area-edit-toggle" aria-label={editing ? `Close ${area.title} settings` : `Edit ${area.title}`} onClick={() => { setEditingId(editing ? undefined : area.id); if (editing) setDrafts((current) => { const next = { ...current }; delete next[area.id]; return next }) }}>{editing ? <X size={13} /> : <Pencil size={13} />}{editing ? 'Close' : 'Edit'}</button></header>
        <div className="area-xp"><div><span>{area.currentXp} / {area.requiredXp} XP</span><small>{area.totalXp} lifetime Area XP</small></div><i><b style={{ width: `${progress}%` }} /></i></div>
        <footer><span>{area.metricIds.length} inherited metric{area.metricIds.length === 1 ? '' : 's'}</span><small>Area XP mirrors verified Main XP</small></footer>
        {editing && <div className="area-edit-row">
          <Field label="Name" value={String(draft.title ?? '')} onChange={(event) => set({ title: event.target.value })} />
          <label className="field"><span>Type</span><select value={String(draft.kind ?? 'custom')} disabled={area.id.startsWith('area_') && area.kind !== 'custom'} onChange={(event) => set({ kind: event.target.value })}>{kinds.map((kind) => <option value={kind.value} key={kind.value}>{kind.label}</option>)}</select></label>
          <Field label="Color" type="color" value={String(draft.color ?? area.color)} onChange={(event) => set({ color: event.target.value })} />
          <div className="area-edit-actions">
            {area.id !== 'area_work' && <Button variant="ghost" onClick={() => { setDeleteError(undefined); setDeletingArea({ id: area.id, title: area.title }) }}><Trash2 size={13} />Delete Area</Button>}
            <Button variant="secondary" disabled={!drafts[area.id]} onClick={() => void save({ ...draft, title: String(draft.title ?? area.title).trim() || area.title })}><Save size={13} />Save</Button>
          </div>
        </div>}
      </Card>
    })}</div>
    <Modal open={Boolean(deletingArea)} onOpenChange={(open) => { if (!open && !deleting) setDeletingArea(undefined) }} title={`Delete ${deletingArea?.title ?? 'Area'}?`} description="This removes the Area from your dashboards and timer choices. Earned XP, coins and time history stay unchanged. You can restore it from Trash.">
      <p>Linked goals, identities, floors and reward locks must be reassigned or cleared first.</p>
      <ErrorNotice error={deleteError} />
      <div className="dialog-actions">
        <Button variant="secondary" disabled={deleting} onClick={() => setDeletingArea(undefined)}>Cancel</Button>
        <Button variant="danger" disabled={deleting} onClick={() => void deleteArea()}><Trash2 size={14} />{deleting ? 'Deleting…' : 'Delete Area'}</Button>
      </div>
    </Modal>
  </div>
}

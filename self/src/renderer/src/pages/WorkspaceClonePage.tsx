import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ChevronLeft, ChevronRight, Columns3, Copy, Database, File,
  FileText, GripVertical, Image, Link2, List, ListOrdered, Maximize2,
  MoreHorizontal, Plus, Redo2, RotateCcw, Settings2, Star, Trash2,
  Undo2
} from 'lucide-react'
import type { CalendarItem, EntityRecord, PageBlock, PropertyDefinition, WorkspaceDatabase } from '@shared/contracts'
import { useEntities, usePageBlocks, useWorkspace, useWorkspacePages, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, Modal } from '../components/ui'
import { localDateKey } from '@shared/dates'
import { moveBefore } from '@shared/planning-order'

const statusTone = (status: string) => status.toLowerCase().includes('done') || status.toLowerCase().includes('conquer') ? 'good' : status.toLowerCase().includes('progress') || status.toLowerCase().includes('doing') ? 'warning' : 'neutral'
const startOfWeek = (value: Date) => {
  const date = new Date(value)
  date.setHours(0, 0, 0, 0)
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7))
  return date
}
const dateKey = (date: Date) => localDateKey(date)
const addDays = (date: Date, amount: number) => new Date(date.getTime() + amount * 86_400_000)

function PropertyInput({ property, value, change }: { property: PropertyDefinition; value: unknown; change: (value: unknown) => void }) {
  const related = useWorkspaceRecords(property.type === 'relation' ? property.relationDatabaseId : undefined)
  if (property.type === 'boolean') return <input type="checkbox" checked={Boolean(value)} onChange={(event) => change(event.target.checked)} />
  if (['number', 'currency', 'duration', 'progress'].includes(property.type)) return <input type="number" value={String(value ?? '')} onChange={(event) => change(event.target.value === '' ? undefined : Number(event.target.value))} />
  if (property.type === 'status' || property.type === 'select') return <select value={String(value ?? property.options[0] ?? '')} onChange={(event) => change(event.target.value)}>{property.options.map((option) => <option key={option}>{option}</option>)}</select>
  if (property.type === 'rich_text') return <textarea rows={4} value={String(value ?? '')} onChange={(event) => change(event.target.value)} />
  if (property.type === 'date' || property.type === 'date_range') return <input type="datetime-local" value={String(value ?? '').slice(0, 16)} onChange={(event) => change(event.target.value ? new Date(event.target.value).toISOString() : undefined)} />
  if (property.type === 'relation') {
    const multiple = property.config.multiple !== false
    const selected = Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
    return <select multiple={multiple} value={multiple ? selected : selected[0] ?? ''} onChange={(event) => {
      const values = [...event.currentTarget.selectedOptions].map((option) => option.value)
      change(multiple ? values : values[0])
    }}><option value="">No relation</option>{related.records.map((record) => <option key={record.id} value={record.id}>{String(record.title ?? record.id)}</option>)}</select>
  }
  if (property.type === 'rollup' || property.type === 'formula') return <output>{Array.isArray(value) ? value.join(', ') : String(value ?? '')}</output>
  if (property.type === 'multi_select' || property.type === 'tags') return <input value={Array.isArray(value) ? value.join(', ') : String(value ?? '')} onChange={(event) => change(event.target.value.split(',').map((item) => item.trim()).filter(Boolean))} />
  return <input value={String(value ?? '')} onChange={(event) => change(event.target.value)} />
}

function RecordPeek({ database, record, close }: { database: WorkspaceDatabase; record: EntityRecord; close: () => void }) {
  const records = useWorkspaceRecords(database.id)
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState(record)
  useEffect(() => {
    const timer = window.setTimeout(() => { void records.save(draft); void queryClient.invalidateQueries({ queryKey: ['calendar-items'] }) }, 450)
    return () => window.clearTimeout(timer)
  // The record hook and query client are stable; only draft changes should restart the autosave timer.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft])
  return <div className="record-peek">
    <div className="record-peek-top"><span>{database.icon} {database.name}</span><div><Button variant="ghost"><Maximize2 size={14} /></Button><Button variant="ghost" onClick={close}>Close</Button></div></div>
    <input className="record-peek-title" value={String(draft.title ?? '')} onChange={(event) => setDraft({ ...draft, title: event.target.value })} />
    <div className="record-peek-properties">{database.properties.filter((property) => property.id !== 'title' && !property.protected).map((property) =>
      <label key={property.id}><span>{property.name}<small>{property.type}</small></span><PropertyInput property={property} value={draft[property.id]} change={(value) => setDraft({ ...draft, [property.id]: value })} /></label>
    )}</div>
    <div className="record-page-body" contentEditable suppressContentEditableWarning data-placeholder="Write notes, evidence, or a plan..." onBlur={(event) => setDraft({ ...draft, notes: event.currentTarget.textContent ?? '' })}>{String(draft.notes ?? '')}</div>
    <div className="record-peek-actions"><span className="autosave-indicator">Changes autosave</span><Button variant="secondary" onClick={close}>Close</Button></div>
  </div>
}

function LinkedDatabase({ databaseId, compact = false }: { databaseId: string; compact?: boolean }) {
  const workspace = useWorkspace()
  const records = useWorkspaceRecords(databaseId)
  const database = workspace.data?.databases.find((item) => item.id === databaseId)
  const [peek, setPeek] = useState<EntityRecord>()
  const [board, setBoard] = useState(databaseId === 'db_projects')
  if (!database) return <Empty>Database unavailable.</Empty>
  const status = database.properties.find((property) => property.id === 'status')
  const groups = status?.options ?? ['Active']
  async function setStatus(record: EntityRecord, next: string) {
    await records.save({ ...record, status: next })
  }
  return <>
    <div className="linked-db-toolbar"><div><Database size={14} /><strong>{database.name}</strong><small>{records.records.length}</small></div><div><Button variant="ghost" onClick={() => setBoard(!board)}><Columns3 size={14} /></Button><Button onClick={() => setPeek({ id: crypto.randomUUID(), title: '', status: status?.options[0] })}><Plus size={14} /> New</Button></div></div>
    {board ? <div className="inline-board">{groups.map((group) => <section key={group} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { const record = records.records.find((item) => item.id === event.dataTransfer.getData('record')); if (record) void setStatus(record, group) }}><h4>{group}<span>{records.records.filter((record) => record.status === group).length}</span></h4>{records.records.filter((record) => record.status === group).map((record) => <button draggable onDragStart={(event) => event.dataTransfer.setData('record', record.id)} onClick={() => setPeek(record)} key={record.id}><strong>{String(record.title)}</strong><small>{String(record.outcome ?? record.successCondition ?? '')}</small></button>)}</section>)}</div>
      : <div className={`inline-database ${compact ? 'compact' : ''}`}><div className="inline-db-head"><span>Name</span><span>Status</span><span>Scheduled</span></div>{records.records.slice(0, compact ? 8 : undefined).map((record) => <div key={record.id}><button onClick={() => setPeek(record)}>{String(record.title)}</button><select className={`status-select status-${statusTone(String(record.status))}`} value={String(record.status ?? '')} onChange={(event) => void setStatus(record, event.target.value)}>{groups.map((group) => <option key={group}>{group}</option>)}</select><span>{record.scheduledStart ? new Date(String(record.scheduledStart)).toLocaleString() : 'Unscheduled'}</span></div>)}</div>}
    <Modal open={Boolean(peek)} onOpenChange={(open) => !open && setPeek(undefined)} title="">{peek && <RecordPeek database={database} record={peek} close={() => setPeek(undefined)} />}</Modal>
  </>
}

export function RobotWorkspace({ embedded = false }: { embedded?: boolean }) {
  const queryClient = useQueryClient()
  const workflow = useQuery({ queryKey: ['workflow', dateKey(new Date())], queryFn: () => window.transcendence.workspace.getWorkflow() })
  const statuses = ['Not started', 'In progress', 'Blocked', 'Done']
  const [editing, setEditing] = useState(false)
  async function saveTemplate(steps: NonNullable<typeof workflow.data>['steps']): Promise<void> {
    if (!workflow.data) return
    await window.transcendence.workspace.saveWorkflowTemplate({
      id: workflow.data.templateId,
      workspaceId: workflow.data.workspaceId,
      title: 'Daily Workflow',
      active: true,
      steps: steps.map((step, index) => ({ id: step.templateStepId, title: step.title, xpReward: step.xpReward, sortOrder: index, required: true }))
    })
    await queryClient.invalidateQueries({ queryKey: ['workflow'] })
    await queryClient.invalidateQueries({ queryKey: ['command-center'] })
  }
  async function addStep(): Promise<void> {
    if (!workflow.data) return
    const id = crypto.randomUUID()
    await saveTemplate([...workflow.data.steps, { id: `${workflow.data.id}_${id}`, templateStepId: id, title: 'New workflow step', status: 'Not started', xpReward: 5, sortOrder: workflow.data.steps.length }])
  }
  async function removeStep(stepId: string): Promise<void> {
    if (!workflow.data) return
    await saveTemplate(workflow.data.steps.filter((step) => step.id !== stepId))
  }
  async function moveStep(stepId: string, delta: number): Promise<void> {
    if (!workflow.data) return
    const steps = [...workflow.data.steps].sort((a, b) => a.sortOrder - b.sortOrder)
    const index = steps.findIndex((step) => step.id === stepId)
    const target = Math.max(0, Math.min(steps.length - 1, index + delta))
    if (index === target) return
    const [step] = steps.splice(index, 1)
    steps.splice(target, 0, step!)
    await saveTemplate(steps)
  }
  async function update(stepId: string, changes: Record<string, unknown>) {
    if (!workflow.data) return
    await window.transcendence.workspace.updateWorkflowStep(workflow.data.id, stepId, changes)
    if ('title' in changes || 'xpReward' in changes) {
      await saveTemplate(workflow.data.steps.map((step) => step.id === stepId ? { ...step, ...changes } : step))
    }
    await queryClient.invalidateQueries({ queryKey: ['workflow'] })
    await queryClient.invalidateQueries({ queryKey: ['gamification'] })
  }
  return <div className={`workspace-robot ${embedded ? 'embedded' : ''}`}>
    <div className="block-title"><div><span>DAILY EXECUTION</span><h2>Daily Workflow</h2></div><div>{editing && <Button variant="secondary" onClick={() => void addStep()}><Plus size={14} /> Add step</Button>}<Button variant="ghost" onClick={() => setEditing(!editing)}><Settings2 size={14} /> {editing ? 'Done editing' : 'Customize'}</Button></div></div>
    {workflow.data?.steps.sort((a, b) => a.sortOrder - b.sortOrder).map((step, index) => <div className="workflow-row" key={step.id}><GripVertical size={14} /><b>{index + 1}</b>{editing ? <input value={step.title} onChange={(event) => void update(step.id, { title: event.target.value })} /> : <strong>{step.title}</strong>}{editing && <label className="workflow-xp">XP <input type="number" min="0" value={step.xpReward ?? 5} onChange={(event) => void update(step.id, { xpReward: Number(event.target.value) })} /></label>}<select value={step.status} className={`status-select status-${statusTone(step.status)}`} onChange={(event) => void update(step.id, { status: event.target.value })}>{statuses.map((status) => <option key={status}>{status}</option>)}</select>{editing && <div className="workflow-row-actions"><button onClick={() => void moveStep(step.id, -1)}>↑</button><button onClick={() => void moveStep(step.id, 1)}>↓</button><button onClick={() => void removeStep(step.id)}><Trash2 size={13} /></button></div>}</div>)}
  </div>
}

export function NativeCalendar({ embedded = false }: { embedded?: boolean }) {
  const queryClient = useQueryClient()
  const [cursor, setCursor] = useState(startOfWeek(new Date()))
  const [mode, setMode] = useState<'day' | 'week' | 'month' | 'agenda'>('week')
  const [peek, setPeek] = useState<CalendarItem>()
  const [newEvent, setNewEvent] = useState<EntityRecord>()
  const [hiddenSources, setHiddenSources] = useState<Set<string>>(new Set())
  const workspace = useWorkspace()
  const sources = useEntities('calendarSources')
  const days = useMemo(() => mode === 'month' ? Array.from({ length: 35 }, (_, index) => addDays(startOfWeek(new Date(cursor.getFullYear(), cursor.getMonth(), 1)), index)) : mode === 'day' ? [cursor] : Array.from({ length: 7 }, (_, index) => addDays(cursor, index)), [cursor, mode])
  const from = dateKey(days[0]!)
  const to = `${dateKey(addDays(days.at(-1)!, 1))}T23:59:59.999Z`
  const items = useQuery({ queryKey: ['calendar-items', from, to], queryFn: () => window.transcendence.workspace.calendarItems(from, to) })
  const visibleItems = (items.data?.filter((item) => !hiddenSources.has(item.databaseId)) ?? []).sort((left, right) => {
    const day = dateKey(new Date(left.start)).localeCompare(dateKey(new Date(right.start)))
    return day || (left.planningOrder ?? Number.MAX_SAFE_INTEGER) - (right.planningOrder ?? Number.MAX_SAFE_INTEGER)
      || left.start.localeCompare(right.start)
  })
  const [calendarError, setCalendarError] = useState('')
  useEffect(() => {
    const refresh = () => { void queryClient.invalidateQueries({ queryKey: ['calendar-items'] }) }
    return window.transcendence.planning.onChanged(refresh)
  }, [queryClient])
  const database = workspace.data?.databases.find((item) => item.id === peek?.databaseId)
  const eventsDatabase = workspace.data?.databases.find((item) => item.id === 'db_events')
  const recordQuery = useWorkspaceRecords(peek?.databaseId)
  const record = recordQuery.records.find((item) => item.id === peek?.recordId)
  async function move(item: CalendarItem, day: Date) {
    if (item.databaseId === 'db_tasks') {
      try {
        await window.transcendence.planning.batchUpdateTasks({ ids: [item.recordId], date: dateKey(day) })
        await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
      } catch (caught) { setCalendarError(caught instanceof Error ? caught.message : 'Could not move task.') }
      return
    }
    const original = new Date(item.start)
    const next = new Date(day)
    next.setHours(original.getHours(), original.getMinutes())
    const duration = item.end ? new Date(item.end).getTime() - original.getTime() : 30 * 60_000
    await window.transcendence.workspace.reschedule(item.databaseId, item.recordId, next.toISOString(), new Date(next.getTime() + duration).toISOString())
    await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
    await queryClient.invalidateQueries({ queryKey: ['workspace-records'] })
  }
  async function reorderTask(source: CalendarItem, target: CalendarItem): Promise<void> {
    const day = dateKey(new Date(target.start))
    const ids = [...new Set(visibleItems.filter((item) => item.databaseId === 'db_tasks' && dateKey(new Date(item.start)) === day).map((item) => item.recordId))]
    setCalendarError('')
    try {
      await window.transcendence.planning.reorder('db_tasks', `day:${day}`, moveBefore(ids, source.recordId, target.recordId))
      await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
    } catch (caught) { setCalendarError(caught instanceof Error ? caught.message : 'Could not reorder tasks.') }
  }
  async function resize(item: CalendarItem, deltaMinutes: number) {
    const start = new Date(item.start)
    const currentEnd = item.end ? new Date(item.end) : new Date(start.getTime() + 30 * 60_000)
    const end = new Date(Math.max(start.getTime() + 15 * 60_000, currentEnd.getTime() + deltaMinutes * 60_000))
    await window.transcendence.workspace.reschedule(item.databaseId, item.recordId, start.toISOString(), end.toISOString())
    await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
    await queryClient.invalidateQueries({ queryKey: ['workspace-records'] })
  }
  function createEvent(): void {
    const start = new Date(cursor)
    start.setHours(9, 0, 0, 0)
    setNewEvent({
      id: crypto.randomUUID(),
      title: 'New event',
      status: 'Scheduled',
      scheduledStart: start.toISOString(),
      scheduledEnd: new Date(start.getTime() + 60 * 60_000).toISOString(),
      recurrence: 'None',
      reminderMinutes: 15
    })
  }
  return <div className={`native-calendar ${embedded ? 'embedded' : ''}`}>
    {calendarError && <p role="alert">{calendarError}</p>}
    <div className="calendar-toolbar"><div><Button variant="ghost" onClick={() => setCursor(addDays(cursor, mode === 'month' ? -28 : mode === 'day' ? -1 : -7))}><ChevronLeft size={16} /></Button><Button variant="ghost" onClick={() => setCursor(mode === 'day' ? new Date() : startOfWeek(new Date()))}>Today</Button><Button variant="ghost" onClick={() => setCursor(addDays(cursor, mode === 'month' ? 28 : mode === 'day' ? 1 : 7))}><ChevronRight size={16} /></Button><strong>{cursor.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</strong><Button onClick={createEvent}><Plus size={14} /> Event</Button></div><div>{(['day', 'week', 'month', 'agenda'] as const).map((view) => <button className={mode === view ? 'active' : ''} key={view} onClick={() => setMode(view)}>{view}</button>)}</div></div>
    {!embedded && <div className="calendar-sources">{sources.records.map((source) => <label key={source.id}><input type="checkbox" checked={!hiddenSources.has(String(source.databaseId))} onChange={(event) => setHiddenSources((current) => { const next = new Set(current); if (event.target.checked) next.delete(String(source.databaseId)); else next.add(String(source.databaseId)); return next })} /><i style={{ background: String(source.color) }} />{String(source.name)}</label>)}</div>}
    {mode === 'agenda' ? <div className="calendar-agenda">{visibleItems.map((item) => <button className={item.conflict ? 'conflict' : ''} key={item.id} onClick={() => setPeek(item)}><time>{new Date(item.start).toLocaleString()}</time><i style={{ background: item.color }} /><strong>{item.title}{item.recurring ? ` · ${item.recurrence}` : ''}</strong><span>{item.conflict ? 'Conflict' : item.status}{item.reminderMinutes ? ` · ${item.reminderMinutes}m reminder` : ''}</span></button>)}</div>
      : <div className={`calendar-grid mode-${mode}`}>{days.map((day) => <section key={dateKey(day)} className={dateKey(day) === dateKey(new Date()) ? 'today' : ''} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { const item = visibleItems.find((candidate) => candidate.id === event.dataTransfer.getData('calendar-item')); if (item) void move(item, day) }}><header><span>{day.toLocaleDateString(undefined, { weekday: 'short' })}</span><b>{day.getDate()}</b></header>{visibleItems.filter((item) => dateKey(new Date(item.start)) === dateKey(day)).map((item) => <div className={`calendar-event ${item.conflict ? 'conflict' : ''}`} draggable onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('calendar-item', item.id) }} onDragOver={(event) => { if (item.databaseId === 'db_tasks' && event.dataTransfer.types.includes('calendar-item')) event.preventDefault() }} onDrop={(event) => { const source = visibleItems.find((candidate) => candidate.id === event.dataTransfer.getData('calendar-item')); if (source?.databaseId === 'db_tasks' && item.databaseId === 'db_tasks' && dateKey(new Date(source.start)) === dateKey(new Date(item.start))) { event.preventDefault(); event.stopPropagation(); void reorderTask(source, item) } }} style={{ borderLeftColor: item.color }} key={item.id}><button onClick={() => setPeek(item)}><time>{new Date(item.start).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time><strong>{item.title}</strong>{item.recurring && <small>{item.recurrence}</small>}</button><div><button title="Shorten by 15 minutes" onClick={() => void resize(item, -15)}>-</button><button title="Extend by 15 minutes" onClick={() => void resize(item, 15)}>+</button></div></div>)}</section>)}</div>}
    <Modal open={Boolean(peek && record && database)} onOpenChange={(open) => !open && setPeek(undefined)} title="">{peek && record && database && <RecordPeek database={database} record={record} close={() => setPeek(undefined)} />}</Modal>
    <Modal open={Boolean(newEvent && eventsDatabase)} onOpenChange={(open) => !open && setNewEvent(undefined)} title="New event">{newEvent && eventsDatabase && <RecordPeek database={eventsDatabase} record={newEvent} close={() => setNewEvent(undefined)} />}</Modal>
  </div>
}

function EditableBlock({ block, editing, update, remove, move }: { block: PageBlock; editing: boolean; update: (block: PageBlock) => void; remove: () => void; move: (sourceId: string, targetId: string, column: number) => void }) {
  const text = String(block.content.text ?? '')
  const pages = useWorkspacePages()
  function beginResize(event: ReactPointerEvent<HTMLButtonElement>): void {
    event.preventDefault()
    event.stopPropagation()
    const card = event.currentTarget.closest<HTMLElement>('.workspace-block')
    const grid = event.currentTarget.closest<HTMLElement>('.workspace-block-grid')
    if (!card || !grid) return
    const startX = event.clientX
    const startY = event.clientY
    const startWidth = block.width
    const startHeight = block.height
    let nextWidth = startWidth
    let nextHeight = startHeight
    const movePointer = (pointer: PointerEvent): void => {
      const columnWidth = grid.getBoundingClientRect().width / 12
      nextWidth = Math.max(1, Math.min(12 - block.column, Math.round(startWidth + (pointer.clientX - startX) / columnWidth)))
      nextHeight = Math.max(1, Math.min(20, Math.round(startHeight + (pointer.clientY - startY) / 58)))
      card.style.gridColumn = `${block.column + 1} / span ${nextWidth}`
      card.style.minHeight = `${nextHeight * 58}px`
    }
    const endPointer = (): void => {
      document.removeEventListener('pointermove', movePointer)
      document.removeEventListener('pointerup', endPointer)
      update({ ...block, width: nextWidth, height: nextHeight })
    }
    document.addEventListener('pointermove', movePointer)
    document.addEventListener('pointerup', endPointer)
  }
  return <Card draggable={editing} onDragStart={(event) => event.dataTransfer.setData('page-block', block.id)} onDragOver={(event) => editing && event.preventDefault()} onDrop={(event) => {
    const grid = event.currentTarget.closest<HTMLElement>('.workspace-block-grid')
    const bounds = grid?.getBoundingClientRect()
    const column = bounds ? Math.max(0, Math.min(11, Math.floor((event.clientX - bounds.left) / (bounds.width / 12)))) : block.column
    move(event.dataTransfer.getData('page-block'), block.id, column)
  }} className={`workspace-block type-${block.type}`} style={{ gridColumn: `${block.column + 1} / span ${Math.min(block.width, 12 - block.column)}`, minHeight: `${block.height * 58}px` }}>
    {editing && <div className="block-controls"><GripVertical size={14} /><select aria-label="Convert block" value={block.type} onChange={(event) => update({ ...block, type: event.target.value as PageBlock['type'] })}>{(['text', 'heading', 'bulleted_list', 'numbered_list', 'quote', 'todo', 'toggle', 'callout', 'divider', 'bookmark', 'page_link', 'image', 'file', 'pdf', 'database_view', 'calendar', 'chart', 'engine', 'embed'] as PageBlock['type'][]).map((type) => <option key={type}>{type}</option>)}</select><span>Width</span><button onClick={() => update({ ...block, width: Math.max(3, block.width - 1) })}>-</button><button onClick={() => update({ ...block, width: Math.min(12, block.width + 1) })}>+</button><span>Height</span><button onClick={() => update({ ...block, height: Math.max(1, block.height - 1) })}>-</button><button onClick={() => update({ ...block, height: Math.min(14, block.height + 1) })}>+</button><button onClick={remove}><Trash2 size={13} /></button></div>}
    {block.type === 'callout' && <div className="workspace-callout" contentEditable={editing} suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text}</div>}
    {block.type === 'text' && <div className="workspace-text" contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })} data-placeholder="Type '/' for blocks">{text}</div>}
    {block.type === 'heading' && <h2 contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'Heading'}</h2>}
    {block.type === 'bulleted_list' && <div className="document-list-row"><List size={15} /><div contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'List item'}</div></div>}
    {block.type === 'numbered_list' && <div className="document-list-row"><ListOrdered size={15} /><div contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'Numbered item'}</div></div>}
    {block.type === 'quote' && <blockquote contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'Quote'}</blockquote>}
    {block.type === 'todo' && <label className="document-todo"><input type="checkbox" checked={Boolean(block.content.checked)} onChange={(event) => update({ ...block, content: { ...block.content, checked: event.target.checked } })} /><span contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'To-do'}</span></label>}
    {block.type === 'toggle' && <details className="document-toggle" open={Boolean(block.content.open)} onToggle={(event) => editing && update({ ...block, content: { ...block.content, open: event.currentTarget.open } })}><summary contentEditable={editing} suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, title: event.currentTarget.textContent ?? '' } })}>{String(block.content.title ?? 'Toggle')}</summary><div contentEditable suppressContentEditableWarning onBlur={(event) => update({ ...block, content: { ...block.content, text: event.currentTarget.textContent ?? '' } })}>{text || 'Hidden details'}</div></details>}
    {block.type === 'divider' && <hr />}
    {block.type === 'bookmark' && <a className="document-bookmark" href={String(block.content.url ?? '#')} target="_blank" rel="noreferrer"><Link2 size={18} /><div><strong>{String(block.content.title ?? block.content.url ?? 'Bookmark')}</strong><small>{String(block.content.url ?? 'Add a URL')}</small></div></a>}
    {block.type === 'page_link' && <div className="document-page-link">{editing ? <select value={String(block.content.pageId ?? '')} onChange={(event) => update({ ...block, content: { ...block.content, pageId: event.target.value } })}><option value="">Choose a page</option>{pages.pages.map((page) => <option key={page.id} value={page.id}>{page.title}</option>)}</select> : (() => { const page = pages.pages.find((candidate) => candidate.id === block.content.pageId); return page ? <Link to={`/page/${page.id}`}><FileText size={16} /> {page.title}</Link> : <span>Missing linked page</span> })()}</div>}
    {block.type === 'image' && <div className="document-media">{editing && <input placeholder="Image URL or local file path" defaultValue={String(block.content.url ?? '')} onBlur={(event) => update({ ...block, content: { ...block.content, url: event.target.value } })} />}{block.content.url ? <img src={String(block.content.url)} alt={String(block.content.caption ?? '')} /> : <Empty><Image size={18} /> Add an image URL.</Empty>}</div>}
    {block.type === 'file' && <div className="document-file"><File size={18} /><div><strong>{String(block.content.name ?? 'File')}</strong><small>{String(block.content.url ?? 'Add a local path or URL')}</small></div>{editing && <input placeholder="File URL or path" defaultValue={String(block.content.url ?? '')} onBlur={(event) => update({ ...block, content: { ...block.content, url: event.target.value } })} />}</div>}
    {block.type === 'pdf' && <div className="document-media">{editing && <input placeholder="PDF URL or local file path" defaultValue={String(block.content.url ?? '')} onBlur={(event) => update({ ...block, content: { ...block.content, url: event.target.value } })} />}{block.content.url ? <iframe title="PDF" src={String(block.content.url)} /> : <Empty><FileText size={18} /> Add a PDF path.</Empty>}</div>}
    {block.type === 'database_view' && <LinkedDatabase databaseId={String(block.content.databaseId)} compact />}
    {block.type === 'calendar' && <NativeCalendar embedded />}
    {block.type === 'chart' && <div className="document-chart">{(Array.isArray(block.content.values) ? block.content.values : [42, 68, 55, 82, 74]).map((value, index) => <i key={index} style={{ height: `${Math.max(5, Number(value))}%` }} />)}</div>}
    {block.type === 'engine' && block.content.engine === 'robot' && <RobotWorkspace embedded />}
    {block.type === 'embed' && <SecureEmbed block={block} editing={editing} update={update} />}
    {editing && <button aria-label="Resize block" className="block-resize-handle" onPointerDown={beginResize} />}
  </Card>
}

function SecureEmbed({ block, editing, update }: { block: PageBlock; editing: boolean; update: (block: PageBlock) => void }) {
  const target = useRef<HTMLDivElement>(null)
  const url = String(block.content.url ?? '')
  const persistent = block.content.persistent !== false
  const [zoom, setZoom] = useState(Number(block.content.zoom ?? 1))
  useEffect(() => {
    const content = document.querySelector<HTMLElement>('.content')
    if (!target.current || !content || !url || editing) {
      void window.transcendence.embeds.hide(block.id)
      return
    }
    let frame = 0
    const position = (): void => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        if (!target.current) return
        const bounds = target.current.getBoundingClientRect()
        const viewport = content.getBoundingClientRect()
        const left = Math.max(bounds.left, viewport.left)
        const top = Math.max(bounds.top, viewport.top)
        const right = Math.min(bounds.right, viewport.right)
        const bottom = Math.min(bounds.bottom, viewport.bottom)
        const visible = right - left > 120 && bottom - top > 80 && !document.querySelector('.dialog-overlay')
        if (!visible) {
          void window.transcendence.embeds.hide(block.id)
          return
        }
        const clipped = { x: Math.round(left), y: Math.round(top), width: Math.round(right - left), height: Math.round(bottom - top) }
        void window.transcendence.embeds.show(block.id, url, clipped, persistent).then(() => window.transcendence.embeds.setZoom(block.id, zoom))
      })
    }
    const observer = new ResizeObserver(position)
    observer.observe(target.current)
    observer.observe(content)
    content.addEventListener('scroll', position, { passive: true })
    window.addEventListener('resize', position)
    position()
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      content.removeEventListener('scroll', position)
      window.removeEventListener('resize', position)
      void window.transcendence.embeds.hide(block.id)
    }
  }, [block.id, editing, persistent, url, zoom])
  async function changeZoom(delta: number): Promise<void> {
    const next = await window.transcendence.embeds.setZoom(block.id, Number((zoom + delta).toFixed(2)))
    setZoom(next)
    update({ ...block, content: { ...block.content, zoom: next } })
  }
  return <div className="secure-embed">
    <div className="secure-embed-toolbar">
      {editing ? <input placeholder="https://..." defaultValue={url} onBlur={(event) => update({ ...block, content: { ...block.content, url: event.target.value } })} /> : <small>{url || 'Add a secure URL in edit mode'}</small>}
      <button onClick={() => void window.transcendence.embeds.reload(block.id)}>Reload</button>
      <button onClick={() => void changeZoom(-0.1)}>-</button><span>{Math.round(zoom * 100)}%</span><button onClick={() => void changeZoom(0.1)}>+</button>
      {editing && <label><input type="checkbox" checked={persistent} onChange={(event) => update({ ...block, content: { ...block.content, persistent: event.target.checked } })} /> Persistent session</label>}
    </div>
    <div ref={target} className="secure-embed-target">{!url && <span>Configure an http, https, or file URL.</span>}</div>
  </div>
}

export function WorkspacePage() {
  const { pageId = 'page_home' } = useParams()
  const pages = useWorkspacePages()
  const blocks = usePageBlocks(pageId)
  const allBlocks = useEntities('pageBlocks')
  const navigate = useNavigate()
  const page = pages.pages.find((item) => item.id === pageId)
  const [editing, setEditing] = useState(false)
  const [slashOpen, setSlashOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const undoStack = useRef<PageBlock[][]>([])
  const redoStack = useRef<PageBlock[][]>([])
  const [historyState, setHistoryState] = useState({ undo: 0, redo: 0 })
  useEffect(() => {
    const keyboard = (event: KeyboardEvent): void => {
      if (!(event.ctrlKey || event.metaKey)) return
      if (event.key.toLowerCase() === 'z' && !event.shiftKey) {
        event.preventDefault()
        document.querySelector<HTMLButtonElement>('[aria-label="Undo"]')?.click()
      }
      if (event.key.toLowerCase() === 'y' || (event.key.toLowerCase() === 'z' && event.shiftKey)) {
        event.preventDefault()
        document.querySelector<HTMLButtonElement>('[aria-label="Redo"]')?.click()
      }
    }
    window.addEventListener('keydown', keyboard)
    return () => window.removeEventListener('keydown', keyboard)
  }, [])
  if (page?.kind === 'database' && page.databaseId) return <LinkedDatabase databaseId={page.databaseId} />
  async function addBlock(type: PageBlock['type']) {
    if (!page) return
    remember()
    const content = type === 'database_view' ? { databaseId: 'db_tasks' } : type === 'engine' ? { engine: 'robot' } : type === 'chart' ? { values: [42, 68, 55, 82, 74] } : { text: '' }
    await blocks.save({ id: crypto.randomUUID(), workspaceId: page.workspaceId, pageId: page.id, type, content, sortOrder: blocks.blocks.length, column: 0, width: 12, height: ['calendar', 'pdf', 'embed'].includes(type) ? 6 : 2, archived: false })
    setSlashOpen(false)
  }
  async function updatePageTitle(title: string) {
    if (page) await pages.save({ ...page, title })
  }
  async function moveBlock(sourceId: string, targetId: string, column: number) {
    if (!sourceId || sourceId === targetId) return
    const ordered = [...blocks.blocks]
    const sourceIndex = ordered.findIndex((item) => item.id === sourceId)
    const targetIndex = ordered.findIndex((item) => item.id === targetId)
    if (sourceIndex < 0 || targetIndex < 0) return
    remember()
    const [source] = ordered.splice(sourceIndex, 1)
    if (!source) return
    ordered.splice(targetIndex, 0, { ...source, column: Math.min(column, 12 - source.width) })
    await Promise.all(ordered.map((item, sortOrder) => blocks.save({ ...item, sortOrder })))
  }
  function remember(): void {
    undoStack.current.push(structuredClone(blocks.blocks))
    if (undoStack.current.length > 30) undoStack.current.shift()
    redoStack.current = []
    setHistoryState({ undo: undoStack.current.length, redo: 0 })
  }
  async function applySnapshot(snapshot: PageBlock[]): Promise<void> {
    const ids = new Set(snapshot.map((block) => block.id))
    await Promise.all(blocks.blocks.filter((block) => !ids.has(block.id)).map((block) => blocks.archive(block.id)))
    await Promise.all(snapshot.map((block) => blocks.save({ ...block, archived: false })))
  }
  async function undo(): Promise<void> {
    const snapshot = undoStack.current.pop()
    if (!snapshot) return
    redoStack.current.push(structuredClone(blocks.blocks))
    await applySnapshot(snapshot)
    setHistoryState({ undo: undoStack.current.length, redo: redoStack.current.length })
  }
  async function redo(): Promise<void> {
    const snapshot = redoStack.current.pop()
    if (!snapshot) return
    undoStack.current.push(structuredClone(blocks.blocks))
    await applySnapshot(snapshot)
    setHistoryState({ undo: undoStack.current.length, redo: redoStack.current.length })
  }
  async function updateBlock(next: PageBlock): Promise<void> {
    remember()
    await blocks.save(next)
  }
  async function removeBlock(id: string): Promise<void> {
    remember()
    await blocks.archive(id)
  }
  async function duplicatePage(): Promise<void> {
    if (!page) return
    const duplicate = await pages.duplicate(page.id)
    navigate(`/page/${duplicate.id}`)
  }
  async function trashPage(): Promise<void> {
    if (!page || page.id === 'page_home') return
    await pages.archive(page.id)
    navigate('/')
  }
  const backlinks = allBlocks.records.filter((block) => block.archived !== true && (block.content as Record<string, unknown> | undefined)?.pageId === pageId)
  return <div className="workspace-page">
    {page?.cover && <div className="workspace-page-cover" style={{ backgroundImage: `url("${page.cover}")` }} />}
    <div className="workspace-page-actions"><Button aria-label="Undo" variant="ghost" disabled={!historyState.undo} onClick={() => void undo()}><Undo2 size={15} /></Button><Button aria-label="Redo" variant="ghost" disabled={!historyState.redo} onClick={() => void redo()}><Redo2 size={15} /></Button><Button variant="ghost" onClick={() => setEditing(!editing)}><Settings2 size={15} /> {editing ? 'Finish editing' : 'Customize page'}</Button><Button variant="ghost" onClick={() => navigate('/revisions')}><RotateCcw size={15} /> History</Button><Button aria-label="Page settings" variant="ghost" onClick={() => setSettingsOpen(true)}><MoreHorizontal size={16} /></Button></div>
    <div className="workspace-page-icon">{page?.icon ?? 'page'}</div>
    <input className="workspace-page-title" value={page?.title ?? ''} onChange={(event) => void updatePageTitle(event.target.value)} />
    <div className="workspace-block-grid">{blocks.blocks.map((block) => <EditableBlock key={block.id} block={block} editing={editing} update={(next) => void updateBlock(next)} remove={() => void removeBlock(block.id)} move={(sourceId, targetId, column) => void moveBlock(sourceId, targetId, column)} />)}</div>
    <div className="slash-add"><button onClick={() => setSlashOpen(!slashOpen)}><Plus size={14} /> Add block</button>{slashOpen && <div className="slash-menu">{(['text', 'heading', 'bulleted_list', 'numbered_list', 'quote', 'todo', 'toggle', 'callout', 'divider', 'bookmark', 'page_link', 'image', 'file', 'pdf', 'database_view', 'calendar', 'chart', 'engine', 'embed'] as PageBlock['type'][]).map((type) => <button key={type} onClick={() => void addBlock(type)}><span>{type === 'database_view' ? 'DB' : type[0]?.toUpperCase()}</span><div><strong>{type.replaceAll('_', ' ')}</strong><small>Add to this page</small></div></button>)}</div>}</div>
    {backlinks.length > 0 && <div className="page-backlinks"><span>BACKLINKS</span>{backlinks.map((backlink) => { const source = pages.pages.find((candidate) => candidate.id === backlink.pageId); return source ? <Link key={backlink.id} to={`/page/${source.id}`}><Link2 size={13} /> {source.title}</Link> : null })}</div>}
    <Modal open={settingsOpen} onOpenChange={setSettingsOpen} title="Page settings" description="Visible page metadata remains fully editable.">{page && <div className="stack-form"><label className="field"><span>Icon</span><input value={page.icon} onChange={(event) => void pages.save({ ...page, icon: event.target.value })} /></label><label className="field"><span>Cover image URL</span><input value={page.cover ?? ''} onChange={(event) => void pages.save({ ...page, cover: event.target.value || undefined })} /></label><label className="field"><span>Parent page</span><select value={page.parentId ?? ''} onChange={(event) => void pages.save({ ...page, parentId: event.target.value || undefined })}><option value="">Top level</option>{pages.pages.filter((candidate) => candidate.id !== page.id).map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.title}</option>)}</select></label><Button variant="secondary" onClick={() => void pages.save({ ...page, favorite: !page.favorite })}><Star size={15} /> {page.favorite ? 'Remove from favorites' : 'Add to favorites'}</Button><Button variant="secondary" onClick={() => void duplicatePage()}><Copy size={15} /> Duplicate page</Button>{page.id !== 'page_home' && <Button variant="danger" onClick={() => void trashPage()}><Trash2 size={15} /> Move page to trash</Button>}</div>}</Modal>
  </div>
}

export function TrashPage() {
  const trash = useQuery({ queryKey: ['trash'], queryFn: () => window.transcendence.workspace.listTrash() })
  const queryClient = useQueryClient()
  return <div className="workspace-page"><div className="workspace-page-icon">trash</div><h1>Trash</h1><div className="revision-list">{trash.data?.map((entry) => <Card key={entry.id}><div><strong>{String((entry.snapshot as EntityRecord | undefined)?.title ?? entry.entityType)}</strong><span>{String(entry.entityType)} · {new Date(String(entry.deletedAt)).toLocaleString()}</span></div><Button variant="secondary" onClick={async () => { await window.transcendence.workspace.restoreTrash(entry.id); await queryClient.invalidateQueries() }}>Restore</Button></Card>)}{!trash.data?.length && <Empty>Trash is empty.</Empty>}</div></div>
}

export function RevisionsPage() {
  const revisions = useQuery({ queryKey: ['revisions'], queryFn: () => window.transcendence.workspace.listRevisions() })
  const queryClient = useQueryClient()
  return <div className="workspace-page"><div className="workspace-page-icon">history</div><h1>Revision history</h1><div className="revision-list">{revisions.data?.slice(0, 100).map((revision) => <Card key={revision.id}><div><strong>{revision.entityType}</strong><span>{revision.operation} · {new Date(revision.createdAt).toLocaleString()}</span></div><Button variant="secondary" disabled={!revision.before} onClick={async () => { await window.transcendence.workspace.restoreRevision(revision.id); await queryClient.invalidateQueries() }}>Restore</Button></Card>)}</div></div>
}

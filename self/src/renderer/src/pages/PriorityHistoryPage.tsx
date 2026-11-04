import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Check, Circle, ListChecks, RefreshCw } from 'lucide-react'
import type { GoogleCalendarTaskPriority, PriorityDayLog, PriorityHistoryTask } from '@shared/contracts'
import { Button, Empty, ErrorNotice, PageHeader } from '../components/ui'
import '../priority-history.css'

const priorityCopy: Record<GoogleCalendarTaskPriority, { title: string; note: string }> = {
  mit: { title: 'MITs', note: 'Must move today' },
  secondary: { title: 'Secondary', note: 'Important after MITs' },
  delegate: { title: 'Delegate / Delay', note: 'Can move later' }
}

function dateLabel(date: string): string {
  return new Date(`${date}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
}

function taskTime(task: PriorityHistoryTask, timezone: string): string {
  if (task.allDay) return 'All day'
  const formatter = new Intl.DateTimeFormat(undefined, { timeZone: timezone, hour: 'numeric', minute: '2-digit' })
  const start = new Date(task.start)
  const end = new Date(task.end)
  if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime())) return ''
  return `${formatter.format(start)}–${formatter.format(end)}`
}

export function PriorityHistoryPage() {
  const [selectedDate, setSelectedDate] = useState('')
  const history = useQuery({
    queryKey: ['priority-history'],
    queryFn: async () => window.transcendence.entities.list('priorityDayLogs') as Promise<PriorityDayLog[]>,
    refetchInterval: 30_000
  })
  const days = [...(history.data ?? [])].sort((left, right) => right.date.localeCompare(left.date))
  const selected = days.find((day) => day.date === selectedDate) ?? days[0]

  async function refresh(): Promise<void> {
    await window.transcendence.googleCalendar.refresh()
    await history.refetch()
  }

  return <div className="priority-history-page">
    <PageHeader
      eyebrow="CALENDAR PRIORITY DATABASE"
      title="Priority history"
      description="Each operational day is preserved automatically. The live HUD still shows only today."
      actions={<Button variant="secondary" disabled={history.isFetching} onClick={() => void refresh()}><RefreshCw className={history.isFetching ? 'is-spinning' : ''} size={14} /> Refresh</Button>}
    />
    <ErrorNotice error={history.error} />
    {!history.isLoading && !days.length && <Empty>Connect Google Calendar and use a red, orange, or yellow event. Today’s priority record will appear here automatically.</Empty>}
    {selected && <div className="priority-history-layout">
      <aside className="priority-history-days" aria-label="Priority days">
        <header><CalendarDays size={14} /><strong>Days</strong><span>{days.length}</span></header>
        <div>{days.map((day) => <button type="button" className={day.date === selected.date ? 'is-active' : ''} key={day.id} onClick={() => setSelectedDate(day.date)}>
          <span><strong>{dateLabel(day.date)}</strong><small>{day.completed}/{day.total} completed</small></span>
          <b>{day.total ? Math.round(day.completed / day.total * 100) : 0}%</b>
        </button>)}</div>
      </aside>

      <section className="priority-history-record">
        <header>
          <div><span>DAILY RECORD</span><h2>{dateLabel(selected.date)}</h2><small>Last captured {new Date(selected.capturedAt).toLocaleString()}</small></div>
          <div className="priority-history-score"><strong>{selected.completed}/{selected.total}</strong><span>completed</span></div>
        </header>
        <div className="priority-history-summary">
          <article><span>MITs</span><strong>{selected.mitCount}</strong></article>
          <article><span>Secondary</span><strong>{selected.secondaryCount}</strong></article>
          <article><span>Delegate / Delay</span><strong>{selected.delegateCount}</strong></article>
          <article><span>Completion</span><strong>{selected.total ? Math.round(selected.completed / selected.total * 100) : 0}%</strong></article>
        </div>
        <div className="priority-history-groups">{(['mit', 'secondary', 'delegate'] as const).map((priority) => {
          const tasks = selected.tasks.filter((task) => task.priority === priority)
          return <section className={`priority-history-group is-${priority}`} key={priority}>
            <header><div><ListChecks size={13} /><strong>{priorityCopy[priority].title}</strong></div><span>{priorityCopy[priority].note}</span><b>{tasks.filter((task) => task.done).length}/{tasks.length}</b></header>
            <div>{tasks.map((task) => <article className={task.done ? 'is-done' : ''} key={task.id}>
              {task.done ? <Check size={13} /> : <Circle size={13} />}
              <div><strong>{task.title}</strong><small>{taskTime(task, selected.timezone)}</small></div>
              <span>{task.done ? 'Done' : 'Open'}</span>
            </article>)}{!tasks.length && <p>No tasks in this tier.</p>}</div>
          </section>
        })}</div>
      </section>
    </div>}
  </div>
}

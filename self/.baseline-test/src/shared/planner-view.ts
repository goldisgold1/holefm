import type { ProjectStage } from './project-workflow.js'

export const PLANNER_VIEW_KEY = 'war-map-view-v2'
export type PlannerTab = 'week' | 'month' | 'war-map' | 'backlog' | 'projects' | 'history'
export type ProjectView = ProjectStage | 'all'
export type PlannerViewState = {
  tab: PlannerTab
  workspaceView: 'mine' | 'company' | 'all'
  taskFilter: 'all' | 'open' | 'done'
  projectView: ProjectView
  taskSearch: string
  expandedProjectId: string
  calendarMember: string
  weekDate: string
  monthDate: string
  planningYearOverride?: number
  quarterView: 'all' | 'current'
}
type ViewStorage = { getItem: (key: string) => string | null; setItem: (key: string, value: string) => void }

function choice<T extends string>(value: unknown, choices: readonly T[], fallback: T): T {
  return choices.includes(value as T) ? value as T : fallback
}

export function parsePlannerView(raw: string | null, today: string): PlannerViewState {
  let values: Partial<PlannerViewState> = {}
  try {
    const parsed: unknown = JSON.parse(raw ?? '{}')
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) values = parsed
  } catch { /* Invalid preferences never hide the planner. */ }
  const workspaceView = choice(values.workspaceView, ['mine', 'company', 'all'], 'all')
  const date = (value: unknown) => {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return today
    const milliseconds = Date.parse(`${value}T12:00:00Z`)
    return !Number.isNaN(milliseconds) && new Date(milliseconds).toISOString().slice(0, 10) === value ? value : today
  }
  return {
    tab: choice(values.tab, ['week', 'month', 'war-map', 'backlog', 'projects', 'history'], 'week'),
    workspaceView,
    taskFilter: choice(values.taskFilter, ['all', 'open', 'done'], 'all'),
    projectView: choice(values.projectView, ['active', 'scheduled', 'inbox', 'paused', 'completed', 'all'], 'active'),
    taskSearch: typeof values.taskSearch === 'string' ? values.taskSearch : '',
    expandedProjectId: typeof values.expandedProjectId === 'string' ? values.expandedProjectId : '',
    calendarMember: typeof values.calendarMember === 'string' && values.calendarMember ? values.calendarMember : workspaceView === 'mine' ? 'me' : 'everyone',
    weekDate: date(values.weekDate),
    monthDate: date(values.monthDate),
    planningYearOverride: Number.isInteger(values.planningYearOverride) && Number(values.planningYearOverride) >= 1900
      && Number(values.planningYearOverride) <= 9998 ? values.planningYearOverride : undefined,
    quarterView: choice(values.quarterView, ['all', 'current'], 'all')
  }
}

// The main page wins when both old views exist; Map-only users retain their
// saved view. Migration is saved on the next interaction, never to project data.
function legacyPlannerView(storage: ViewStorage, today: string): PlannerViewState {
  const read = (suffix: string) => storage.getItem(`tasks-projects-${suffix}-v1`)
    ?? storage.getItem(`tasks-projects-map-${suffix}-v1`)
  return parsePlannerView(JSON.stringify({
    tab: read('tab'), workspaceView: read('workspace'), taskFilter: read('status'),
    projectView: read('project-view'), expandedProjectId: read('expanded'),
    quarterView: storage.getItem('war-map-quarter-view-v1')
  }), today)
}

export function createPlannerViewStore(getStorage: () => ViewStorage, getToday: () => string, notify: () => void) {
  let fallback: string | undefined
  let volatile = false
  function getSnapshot(): string {
    if (volatile && fallback) return fallback
    try {
      const storage = getStorage()
      const raw = storage.getItem(PLANNER_VIEW_KEY)
      return JSON.stringify(raw === null ? legacyPlannerView(storage, getToday()) : parsePlannerView(raw, getToday()))
    } catch { return fallback ?? JSON.stringify(parsePlannerView(null, getToday())) }
  }
  function update(patch: Partial<PlannerViewState>): void {
    // Read the latest state: navigation in one window must not overwrite a
    // workspace/status change made in another with an old renderer closure.
    const previous = getSnapshot()
    const next = JSON.stringify(parsePlannerView(JSON.stringify({ ...parsePlannerView(previous, getToday()), ...patch }), getToday()))
    if (next === previous) return
    fallback = next
    try { getStorage().setItem(PLANNER_VIEW_KEY, next); volatile = false }
    catch { volatile = true /* Restricted storage must not break navigation. */ }
    notify()
  }
  return { getSnapshot, update }
}

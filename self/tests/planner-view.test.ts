import { describe, expect, it, vi } from 'vitest'
import { createPlannerViewStore, parsePlannerView, PLANNER_VIEW_KEY } from '../src/shared/planner-view.js'

const today = '2026-10-04'
function storage(values: Record<string, string> = {}) {
  const data = new Map(Object.entries(values))
  return { data, getItem: (key: string) => data.get(key) ?? null,
    setItem: vi.fn((key: string, value: string) => { data.set(key, value) }) }
}

describe('one War Map view for page and HUD', () => {
  it('migrates the page preference ahead of the old independent HUD preference', () => {
    const saved = storage({
      'tasks-projects-tab-v1': 'projects', 'tasks-projects-map-tab-v1': 'war-map',
      'tasks-projects-project-view-v1': 'scheduled', 'tasks-projects-map-project-view-v1': 'active',
      'tasks-projects-workspace-v1': 'company', 'tasks-projects-map-workspace-v1': 'mine',
      'war-map-quarter-view-v1': 'current'
    })
    const page = createPlannerViewStore(() => saved, () => today, vi.fn())
    const hud = createPlannerViewStore(() => saved, () => today, vi.fn())
    expect(hud.getSnapshot()).toBe(page.getSnapshot())
    expect(JSON.parse(hud.getSnapshot())).toMatchObject({ tab: 'projects', projectView: 'scheduled', workspaceView: 'company', quarterView: 'current' })
    expect(saved.setItem).not.toHaveBeenCalled()
    hud.update({ projectView: 'all' })
    expect(JSON.parse(page.getSnapshot()).projectView).toBe('all')
    expect(saved.setItem).toHaveBeenCalledWith(PLANNER_VIEW_KEY, hud.getSnapshot())
  })

  it('preserves preferences for users who only used the HUD Map', () => {
    const saved = storage({ 'tasks-projects-map-tab-v1': 'month', 'tasks-projects-map-workspace-v1': 'mine',
      'tasks-projects-map-status-v1': 'done', 'tasks-projects-map-project-view-v1': 'completed',
      'tasks-projects-map-expanded-v1': 'project-one' })
    const view = createPlannerViewStore(() => saved, () => today, vi.fn())
    expect(JSON.parse(view.getSnapshot())).toMatchObject({ tab: 'month', workspaceView: 'mine', taskFilter: 'done',
      projectView: 'completed', expandedProjectId: 'project-one', calendarMember: 'me' })
  })

  it('shares filters, dates, search, project expansion, session times and quarter selection in both directions', () => {
    const saved = storage()
    const page = createPlannerViewStore(() => saved, () => today, vi.fn())
    const hud = createPlannerViewStore(() => saved, () => today, vi.fn())
    page.update({ tab: 'month', monthDate: '2026-11-01', workspaceView: 'company', taskFilter: 'open', calendarMember: 'cmo' })
    expect(hud.getSnapshot()).toBe(page.getSnapshot())
    hud.update({ tab: 'war-map', weekDate: '2026-10-09', planningYearOverride: 2027, quarterView: 'current',
      projectView: 'all', expandedProjectId: 'project-two', taskSearch: 'Macro' })
    expect(page.getSnapshot()).toBe(hud.getSnapshot())
    expect(JSON.parse(page.getSnapshot())).toMatchObject({ monthDate: '2026-11-01', workspaceView: 'company',
      taskFilter: 'open', calendarMember: 'cmo', weekDate: '2026-10-09', planningYearOverride: 2027, quarterView: 'current',
      projectView: 'all', expandedProjectId: 'project-two', taskSearch: 'Macro' })
    // A third newly opened window restores the same view, not its old defaults.
    expect(createPlannerViewStore(() => saved, () => today, vi.fn()).getSnapshot()).toBe(page.getSnapshot())
    page.update({ planningYearOverride: undefined })
    expect(JSON.parse(hud.getSnapshot()).planningYearOverride).toBeUndefined()
  })

  it('merges a change with the latest other-window state, not a stale full snapshot', () => {
    const saved = storage()
    const page = createPlannerViewStore(() => saved, () => today, vi.fn())
    const hud = createPlannerViewStore(() => saved, () => today, vi.fn())
    hud.getSnapshot()
    page.update({ workspaceView: 'company', projectView: 'scheduled' })
    hud.update({ tab: 'projects' })
    expect(JSON.parse(page.getSnapshot())).toMatchObject({ tab: 'projects', workspaceView: 'company', projectView: 'scheduled' })
  })

  it('does not write or notify on an unchanged view and only stores view preferences', () => {
    const saved = storage()
    const changed = vi.fn()
    const view = createPlannerViewStore(() => saved, () => today, changed)
    view.update({ tab: 'week' })
    expect(changed).not.toHaveBeenCalled()
    view.update({ tab: 'projects' })
    expect(changed).toHaveBeenCalledTimes(1)
    view.update({ tab: 'projects' })
    expect(changed).toHaveBeenCalledTimes(1)
    expect([...saved.data.keys()]).toEqual([PLANNER_VIEW_KEY])
    expect(JSON.parse(view.getSnapshot())).not.toHaveProperty('projects')
  })

  it('ignores malformed JSON, invalid statuses/dates and unknown settings', () => {
    expect(parsePlannerView('{bad', today).tab).toBe('week')
    expect(parsePlannerView('null', today).tab).toBe('week')
    expect(parsePlannerView('[]', today).tab).toBe('week')
    expect(parsePlannerView(JSON.stringify({ tab: 'missing', projectView: 'gone', monthDate: '2026-02-31',
      weekDate: 'nope', planningYearOverride: -1, projects: ['must-not-copy'] }), today)).toMatchObject({
      tab: 'week', projectView: 'active', monthDate: today, weekDate: today, planningYearOverride: undefined
    })
    expect(parsePlannerView(JSON.stringify({ projects: ['must-not-copy'] }), today)).not.toHaveProperty('projects')
  })

  it('remains usable when storage access is denied', () => {
    const view = createPlannerViewStore(() => { throw new Error('denied') }, () => today, vi.fn())
    view.update({ tab: 'projects', projectView: 'all' })
    expect(JSON.parse(view.getSnapshot())).toMatchObject({ tab: 'projects', projectView: 'all' })
    view.update({ workspaceView: 'company' })
    expect(JSON.parse(view.getSnapshot())).toMatchObject({ tab: 'projects', projectView: 'all', workspaceView: 'company' })
  })

  it('uses an in-memory fallback for failed writes even when reads still succeed', () => {
    const saved = storage()
    saved.setItem.mockImplementation(() => { throw new Error('quota exceeded') })
    const view = createPlannerViewStore(() => saved, () => today, vi.fn())
    view.update({ tab: 'month' })
    expect(JSON.parse(view.getSnapshot()).tab).toBe('month')
    view.update({ projectView: 'scheduled' })
    expect(JSON.parse(view.getSnapshot())).toMatchObject({ tab: 'month', projectView: 'scheduled' })
    saved.setItem.mockImplementation((key, value) => { saved.data.set(key, value) })
    view.update({ monthDate: '2026-12-01' })
    expect(JSON.parse(saved.getItem(PLANNER_VIEW_KEY)!)).toMatchObject({ tab: 'month', projectView: 'scheduled', monthDate: '2026-12-01' })
  })
})

import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { localDateKey } from '../src/shared/dates.js'

const directories: string[] = []

function createDatabase(): AppDatabase {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-time-'))
  directories.push(directory)
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  database.seed(join(directory, 'missing-doctrine'))
  return database
}

afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('local-first time tracking', () => {
  it('idempotently seeds editable label and planned-session workspace databases without a migration', () => {
    const database = createDatabase()
    expect(database.migrationCount()).toBe(14)
    expect(database.get('workspaceDatabases', 'db_time_labels')).toMatchObject({ systemType: 'time_labels', archived: false })
    expect(database.get('workspaceDatabases', 'db_time_sessions')).toMatchObject({ systemType: 'time_sessions', archived: false })
    expect(database.getTimeTrackingDashboard().labels.map((label) => label.title)).toEqual(expect.arrayContaining(['Deep Work', 'Meetings', 'Admin', 'Break']))
    expect(database.getTimeTrackingSettings()).toEqual({
      watcherEnabled: true,
      trackingPaused: false,
      automaticTrackingEnabled: true,
      automaticCountdownEnabled: false,
      automaticCountdownMinutes: 60,
      autoStartThresholdSeconds: 180,
      autoStopGraceSeconds: 300,
      nonFocusLabelIds: ['time_label_entertainment', 'time_label_gaming', 'time_label_shopping', 'time_label_social_media'],
      distractionBlockerMode: 'off',
      distractionLabelIds: [],
      distractionThresholdSeconds: 30,
      godModeExitDifficulty: 1,
      idleThresholdSeconds: 300,
      persistWindowTitles: true,
      persistFullUrls: true
    })
    database.saveTimeLabel({ id: 'custom_label', title: 'Custom', focusClass: 'focus', color: '#111111' })
    database.seed(join(tmpdir(), 'missing-doctrine'))
    expect(database.getTimeTrackingDashboard().labels.some((label) => label.id === 'custom_label')).toBe(true)
    database.close()
  })

  it('opens and closes contiguous focus segments while keeping legacy sessions virtual and unmodified', () => {
    const database = createDatabase()
    const started = database.startFocusSession({ title: 'Write', labelId: 'time_label_deep_work', targetMinutes: 30 })
    const sessionId = String(started.active?.id)
    expect(started.active).toMatchObject({ labelId: 'time_label_deep_work', labelSource: 'manual', labelLocked: true })
    expect(database.list('focusSegments').filter((segment) => segment.sessionId === sessionId && !segment.endedAt)).toHaveLength(1)
    database.pauseFocusSession()
    expect(database.list('focusSegments').filter((segment) => segment.sessionId === sessionId && segment.endedAt)).toHaveLength(1)
    database.resumeFocusSession()
    expect(database.list('focusSegments').filter((segment) => segment.sessionId === sessionId && !segment.endedAt)).toHaveLength(1)
    database.stopFocusSession()
    expect(database.list('focusSegments').filter((segment) => segment.sessionId === sessionId && segment.endedAt)).toHaveLength(2)

    database.upsert('focusSessions', {
      id: 'legacy_session',
      date: '2026-08-20',
      title: 'Imported legacy focus',
      taskTitle: 'Imported legacy focus',
      mode: 'focus',
      status: 'completed',
      elapsedSeconds: 3600,
      endedAt: '2026-08-20T11:00:00.000Z'
    })
    const report = database.getTimeTrackingDashboard('2026-08-20')
    expect(report.entries.find((entry) => entry.id === 'legacy_session')).toMatchObject({ elapsedSeconds: 3600 })
    expect(report.segments.find((segment) => segment.sessionId === 'legacy_session')).toMatchObject({ virtual: true, elapsedSeconds: 3600 })
    expect(database.list('focusSegments').some((segment) => segment.sessionId === 'legacy_session')).toBe(false)
    database.close()
  })

  it('extends only the active countdown while preserving its elapsed time', () => {
    const database = createDatabase()
    const started = database.startFocusSession({ title: 'Timed block', targetMinutes: 50, timerStyle: 'countdown' })
    const sessionId = String(started.active?.id)
    database.upsert('focusSessions', { ...started.active!, elapsedSeconds: 125, startedAt: null, status: 'paused' })

    const extended = database.extendFocusSession(10)
    expect(extended.active).toMatchObject({ id: sessionId, targetMinutes: 60, elapsedSeconds: 125, status: 'paused' })

    database.stopFocusSession()
    database.startFocusSession({ title: 'Open clock', timerStyle: 'stopwatch' })
    expect(() => database.extendFocusSession(5)).toThrow('Only an active countdown can be extended.')
    expect(() => database.extendFocusSession(0)).toThrow('Only an active countdown can be extended.')
    database.close()
  })

  it('keeps Fitness and custom Area sessions out of Work-hour reports while retaining their entries', () => {
    const database = createDatabase()
    for (const session of [
      { id: 'work_area_session', areaId: 'area_work', startedAt: '2026-08-21T02:00:00.000Z', endedAt: '2026-08-21T03:00:00.000Z' },
      { id: 'fitness_area_session', areaId: 'area_fitness', startedAt: '2026-08-21T03:00:00.000Z', endedAt: '2026-08-21T04:00:00.000Z' }
    ]) {
      database.upsert('focusSessions', { ...session, date: '2026-08-21', title: session.id, taskTitle: session.id, labelId: 'time_label_deep_work', labelSource: 'rule', status: 'completed', mode: 'focus', elapsedSeconds: 3600 })
      database.upsert('focusSegments', { id: `segment_${session.id}`, sessionId: session.id, startedAt: session.startedAt, endedAt: session.endedAt, elapsedSeconds: 3600 })
    }

    const dashboard = database.getTimeTrackingDashboard('2026-08-21')
    expect(dashboard.totalSeconds).toBe(3600)
    expect(dashboard.entries.map((entry) => entry.id)).toEqual(expect.arrayContaining(['work_area_session', 'fitness_area_session']))
    expect(dashboard.entries.find((entry) => entry.id === 'fitness_area_session')).toMatchObject({
      title: 'Fitness',
      areaId: 'area_fitness',
      areaTitle: 'Fitness',
      areaKind: 'fitness',
      labelId: undefined,
      labelLocked: true
    })
    const activeFitness = database.startFocusSession({ areaId: 'area_fitness', mode: 'production', title: 'This title must not leak', labelId: 'time_label_deep_work' })
    expect(activeFitness.active).toMatchObject({ title: 'Fitness', taskTitle: 'Fitness', areaId: 'area_fitness', labelId: null, labelSource: 'default', labelLocked: true })
    expect(() => database.assignFocusSessionLabel('time_label_deep_work')).toThrow('Fitness timers do not use Work labels')
    database.stopFocusSession()
    database.close()
  })

  it('does not count metrics from unassigned or inactive Goals as inherited Work metrics', () => {
    const database = createDatabase()
    database.saveWorkspaceRecord('db_metrics', { id: 'metric_assigned_work', title: 'Assigned work', status: 'Active', valueType: 'number' })
    database.saveWorkspaceRecord('db_metrics', { id: 'metric_unassigned', title: 'Unassigned', status: 'Active', valueType: 'number' })
    database.saveWorkspaceRecord('db_metrics', { id: 'metric_archived_goal', title: 'Archived owner', status: 'Active', valueType: 'number' })
    database.saveWorkspaceRecord('db_goals', {
      id: 'goal_assigned_work', title: 'Assigned Work goal', status: 'Active', areaId: 'area_work', metricIds: ['metric_assigned_work'], target: 1, completionCriteria: 'Complete assigned work.'
    })
    database.saveWorkspaceRecord('db_goals', {
      id: 'goal_without_area', title: 'No Area goal', status: 'Active', metricIds: ['metric_unassigned'], target: 1, completionCriteria: 'Complete unassigned work.'
    })
    database.saveWorkspaceRecord('db_goals', {
      id: 'goal_archived_work', title: 'Archived Work goal', status: 'Archived', areaId: 'area_work', metricIds: ['metric_archived_goal'], target: 1, completionCriteria: 'Archived.'
    })

    const work = database.getAreaOverview().areas.find((area) => area.id === 'area_work')
    expect(work?.metricIds).toContain('metric_assigned_work')
    expect(work?.metricIds).not.toContain('metric_unassigned')
    expect(work?.metricIds).not.toContain('metric_archived_goal')
    database.close()
  })

  it('allows any timer Area to log an optional completion metric and stores its selected priority', () => {
    const database = createDatabase()
    database.saveWorkspaceRecord('db_metrics', {
      id: 'metric_pages_read',
      title: 'Pages read',
      status: 'Active',
      unit: 'pages',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum'
    })
    database.saveWorkspaceRecord('db_metrics', {
      id: 'metric_chapter_done',
      title: 'Chapter done',
      status: 'Active',
      unit: 'done',
      valueType: 'boolean',
      direction: 'higher_better',
      aggregation: 'last'
    })
    const started = database.startFocusSession({
      areaId: 'area_fitness',
      mode: 'focus',
      completionMetricIds: ['metric_pages_read', 'metric_chapter_done'],
      priorityTaskKey: 'primary:event_1',
      priorityTaskTitle: 'Read the chapter'
    })
    expect(started.active).toMatchObject({
      areaId: 'area_fitness',
      completionMetricIds: ['metric_pages_read', 'metric_chapter_done'],
      priorityTaskKey: 'primary:event_1',
      priorityTaskTitle: 'Read the chapter'
    })
    const stopped = database.stopFocusSession(true)
    expect(stopped.pendingCompletionReview).toMatchObject({ id: started.active?.id, completionReviewPending: true })
    expect(database.list('observations')).not.toContainEqual(expect.objectContaining({ metricId: 'metric_pages_read' }))
    database.completeFocusReview(String(started.active?.id), [
      { metricId: 'metric_pages_read', numericValue: 12 },
      { metricId: 'metric_chapter_done', booleanValue: true }
    ])
    expect(database.list('observations')).toContainEqual(expect.objectContaining({
      metricId: 'metric_pages_read',
      date: localDateKey(),
      numericValue: 12,
      source: 'area_timer'
    }))
    expect(database.list('observations')).toContainEqual(expect.objectContaining({
      metricId: 'metric_chapter_done',
      date: localDateKey(),
      booleanValue: true,
      source: 'area_timer'
    }))
    expect(database.getFocusState().pendingCompletionReview).toBeNull()
    database.close()
  })

  it('mirrors plans into the calendar and creates, edits, and deletes manual entries through focus sessions', () => {
    const database = createDatabase()
    const plan = database.saveTimePlan({
      id: 'plan_write',
      title: 'Writing block',
      labelId: 'time_label_deep_work',
      scheduledStart: '2026-08-21T02:00:00.000Z',
      scheduledEnd: '2026-08-21T03:00:00.000Z'
    })
    expect(plan.targetMinutes).toBe(60)
    expect(database.calendarItems('2026-08-21T00:00:00.000Z', '2026-08-22T00:00:00.000Z'))
      .toContainEqual(expect.objectContaining({ databaseId: 'db_time_sessions', recordId: 'plan_write', title: 'Writing block' }))

    const entry = database.saveManualTimeEntry({
      id: 'manual_write',
      title: 'Actual writing',
      labelId: 'time_label_deep_work',
      startedAt: '2026-08-21T02:00:00.000Z',
      endedAt: '2026-08-21T03:00:00.000Z'
    })
    expect(entry).toMatchObject({ elapsedSeconds: 3600, manual: true, labelSource: 'manual', labelLocked: true })
    expect(database.getTimeTrackingDashboard('2026-08-21').totalSeconds).toBe(3600)
    expect(database.getTimeTrackingReport({ start: '2026-08-21T00:00:00.000Z', end: '2026-08-22T00:00:00.000Z' }).focusEvidence)
      .toMatchObject({ observedSeconds: 3600, scoredSeconds: 3600, focusSeconds: 3600, focusPercent: 100 })
    const edited = database.saveManualTimeEntry({
      id: 'manual_write',
      title: 'Actual writing',
      labelId: 'time_label_deep_work',
      startedAt: '2026-08-21T02:00:00.000Z',
      endedAt: '2026-08-21T04:00:00.000Z'
    })
    expect(edited.elapsedSeconds).toBe(7200)
    expect(database.list('focusSegments').filter((segment) => segment.sessionId === 'manual_write')).toHaveLength(1)
    const corrected = database.updateTimeEntry({
      id: 'manual_write',
      labelId: 'time_label_break',
      startedAt: '2026-08-21T03:00:00.000Z',
      endedAt: '2026-08-21T04:30:00.000Z'
    })
    expect(corrected).toMatchObject({ labelId: 'time_label_break', labelSource: 'manual', labelLocked: true, elapsedSeconds: 5400 })
    expect(database.getTimeTrackingReport({ start: '2026-08-21T00:00:00.000Z', end: '2026-08-22T00:00:00.000Z' }).focusEvidence)
      .toMatchObject({ observedSeconds: 5400, scoredSeconds: 0, neutralSeconds: 5400, focusPercent: 0 })
    expect(database.list('focusSegments').find((segment) => segment.sessionId === 'manual_write')).toMatchObject({
      startedAt: '2026-08-21T03:00:00.000Z',
      endedAt: '2026-08-21T04:30:00.000Z'
    })
    database.deleteManualTimeEntry('manual_write')
    expect(database.get('focusSessions', 'manual_write')).toBeUndefined()
    database.close()
  })

  it('exposes captured activity per entry and safely deletes completed automatic or manual logs', () => {
    const database = createDatabase()
    const started = database.startFocusSession({ title: 'Investigate timeline', labelId: 'time_label_deep_work' })
    const sessionId = String(started.active?.id)
    const base = Date.now()
    database.ingestActivitySample({ capturedAt: new Date(base + 1_000).toISOString(), app: 'Code.exe', windowTitle: 'TimeTrackingPage.tsx' })
    database.ingestActivitySample({ capturedAt: new Date(base + 31_000).toISOString(), app: 'chrome.exe', siteHost: 'docs.example.com', windowTitle: 'Calendar API' })

    expect(() => database.deleteTimeEntry(sessionId)).toThrow('Stop the active focus session before deleting it.')
    database.stopFocusSession(false, new Date(base + 61_000))
    expect(database.getTimeEntryActivity(sessionId)).toEqual(expect.arrayContaining([
      expect.objectContaining({ sessionId, app: 'Code.exe', windowTitle: 'TimeTrackingPage.tsx' }),
      expect.objectContaining({ sessionId, app: 'chrome.exe', siteHost: 'docs.example.com' })
    ]))

    database.deleteTimeEntry(sessionId)
    expect(database.get('focusSessions', sessionId)).toBeUndefined()
    expect(database.list('focusSegments').some((segment) => segment.sessionId === sessionId)).toBe(false)
    expect(database.list('activitySegments').some((segment) => segment.sessionId === sessionId)).toBe(false)
    database.close()
  })

  it('classifies app, domain, and URL activity, quietly merges samples, and computes real focus percent', () => {
    const database = createDatabase()
    database.saveActivityRule({
      id: 'rule_code', title: 'Editor', target: 'app', match: 'exact', pattern: 'Code.exe',
      labelId: 'time_label_deep_work', focusClass: 'focus', priority: 20
    })
    database.saveActivityRule({
      id: 'rule_youtube_watch', title: 'YouTube watch pages', target: 'site', match: 'contains', pattern: '/watch',
      labelId: 'time_label_social_media', focusClass: 'distracting', priority: 10
    })
    database.saveActivityRule({
      id: 'rule_youtube', title: 'YouTube domain', target: 'site', match: 'exact', pattern: 'youtube.com',
      labelId: 'time_label_break', focusClass: 'neutral', priority: 1
    })
    database.setTimeTrackingSettings({ distractionBlockerMode: 'popup', distractionLabelIds: ['time_label_social_media'] })
    const state = database.startFocusSession({ title: 'Build tracker' })
    const sessionId = String(state.active?.id)
    const base = Date.now()
    database.ingestActivitySample({ capturedAt: new Date(base).toISOString(), app: 'Code.exe', windowTitle: 'database.ts' })
    const afterFirst = database.list('auditEvents').length
    database.ingestActivitySample({ capturedAt: new Date(base + 10_000).toISOString(), app: 'Code.exe', windowTitle: 'database.ts' })
    expect(database.list('auditEvents')).toHaveLength(afterFirst)
    const beforeCheckpoint = database.list('auditEvents').length
    database.checkpointFocusSession(new Date(base + 10_000))
    expect(database.list('auditEvents')).toHaveLength(beforeCheckpoint)
    database.ingestActivitySample({
      capturedAt: new Date(base + 20_000).toISOString(), app: 'chrome.exe',
      url: 'https://youtube.com/watch?v=abc', windowTitle: 'A video'
    })
    database.ingestActivitySample({
      capturedAt: new Date(base + 30_000).toISOString(), app: 'chrome.exe',
      url: 'https://youtube.com/feed/subscriptions', windowTitle: 'Subscriptions'
    })
    database.ingestActivitySample({ capturedAt: new Date(base + 40_000).toISOString(), app: '', idle: true })
    const range = { start: new Date(base - 1000).toISOString(), end: new Date(base + 41_000).toISOString() }
    const dashboard = database.getTimeTrackingDashboard(range)
    expect(dashboard.focusEvidence).toMatchObject({ observedSeconds: 40, scoredSeconds: 30, focusSeconds: 20, neutralSeconds: 10, distractingSeconds: 10, focusPercent: 66.7 })
    const browser = database.list('activitySegments').find((segment) => segment.sessionId === sessionId && segment.ruleId === 'rule_youtube_watch')
    expect(browser).toMatchObject({ ruleId: 'rule_youtube_watch', siteHost: 'youtube.com', url: 'https://youtube.com/watch?v=abc', windowTitle: 'A video' })
    expect(database.list('activitySegments')).toContainEqual(expect.objectContaining({ ruleId: 'rule_youtube', url: 'https://youtube.com/feed/subscriptions' }))
    database.stopFocusSession()
    expect(database.get('focusSessions', sessionId)).toMatchObject({ labelId: 'time_label_deep_work', labelSource: 'rule', labelLocked: false })
    database.close()
  })

  it('falls back safely from corrupt settings and keeps a cross-midnight active session visible', () => {
    const database = createDatabase()
    database.setSetting('time_tracking_settings_v1', JSON.stringify({ watcherEnabled: 'yes', persistWindowTitles: 1, idleThresholdSeconds: 'bad' }))
    expect(database.getTimeTrackingSettings()).toEqual({
      watcherEnabled: true,
      trackingPaused: false,
      automaticTrackingEnabled: true,
      autoStartThresholdSeconds: 180,
      automaticCountdownEnabled: false,
      automaticCountdownMinutes: 60,
      autoStopGraceSeconds: 300,
      nonFocusLabelIds: [],
      distractionBlockerMode: 'off',
      distractionLabelIds: [],
      distractionThresholdSeconds: 30,
      godModeExitDifficulty: 1,
      idleThresholdSeconds: 300,
      persistWindowTitles: true,
      persistFullUrls: true
    })
    const active = database.startFocusSession({ title: 'Late session' }).active!
    const yesterday = new Date()
    yesterday.setDate(yesterday.getDate() - 1)
    database.upsert('focusSessions', { ...active, date: localDateKey(yesterday) })
    expect(database.getFocusState(localDateKey()).active?.id).toBe(active.id)
    database.recoverInterruptedTracking()
    expect(database.get('focusSessions', active.id)).toMatchObject({ status: 'paused', pauseReason: 'app_interrupted' })
    database.close()
  })

  it('backdates automatic work after the threshold, excludes configured non-focus labels, and only auto-stops automatic sessions', () => {
    const database = createDatabase()
    database.setTimeTrackingSettings({ autoStartThresholdSeconds: 10, autoStopGraceSeconds: 10 })
    database.saveActivityRule({
      id: 'auto_code', title: 'Code', target: 'app', match: 'exact', pattern: 'Code.exe',
      labelId: 'time_label_code', focusClass: 'focus', priority: 10
    })
    database.saveActivityRule({
      id: 'auto_social', title: 'Social', target: 'app', match: 'exact', pattern: 'Social.exe',
      labelId: 'time_label_social_media', focusClass: 'distracting', priority: 10
    })
    const base = Date.now()
    database.ingestActivitySample({ capturedAt: new Date(base).toISOString(), app: 'Code.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base + 5_000).toISOString(), app: 'Code.exe' })
    expect(database.getTimeTrackingDashboard().trackingStatus).toMatchObject({ state: 'detecting', detectionSeconds: 5, thresholdSeconds: 10 })
    database.ingestActivitySample({ capturedAt: new Date(base + 10_000).toISOString(), app: 'Code.exe' })
    const automatic = database.getFocusState().active!
    expect(automatic).toMatchObject({ automatic: true, godMode: false, labelId: 'time_label_code' })
    const range = { start: new Date(base).toISOString(), end: new Date(base + 11_000).toISOString() }
    expect(database.getTimeTrackingDashboard(range)).toMatchObject({ totalSeconds: 10, focusEvidence: { observedSeconds: 10, focusSeconds: 10 } })
    expect(database.list('activitySegments').find((segment) => segment.sessionId === automatic.id)?.startedAt).toBe(new Date(base).toISOString())
    database.ingestActivitySample({ capturedAt: new Date(base + 11_000).toISOString(), app: 'Social.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base + 21_000).toISOString(), app: 'Social.exe' })
    expect(database.get('focusSessions', String(automatic.id))?.status).toBe('stopped')

    database.ingestActivitySample({ capturedAt: new Date(base + 30_000).toISOString(), app: 'Social.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base + 50_000).toISOString(), app: 'Social.exe' })
    expect(database.getFocusState().active).toBeNull()
    const manual = database.startFocusSession({ title: 'Manual priority' }).active!
    database.ingestActivitySample({ capturedAt: new Date(base + 60_000).toISOString(), app: 'Social.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base + 80_000).toISOString(), app: 'Social.exe' })
    expect(database.getFocusState().active).toMatchObject({ id: manual.id, automatic: false, status: 'running' })
    database.stopFocusSession()
    database.close()
  })

  it('emits one-shot distraction prompts and immediate GOD MODE blocks without conflating their category lists', () => {
    const database = createDatabase()
    database.setTimeTrackingSettings({
      distractionBlockerMode: 'popup',
      distractionLabelIds: ['time_label_social_media'],
      distractionThresholdSeconds: 10,
      nonFocusLabelIds: ['time_label_entertainment']
    })
    database.saveActivityRule({ id: 'social_prompt', title: 'Social', target: 'app', match: 'exact', pattern: 'Social.exe', labelId: 'time_label_social_media', focusClass: 'distracting', priority: 10 })
    database.saveActivityRule({ id: 'entertainment_block', title: 'Entertainment', target: 'app', match: 'exact', pattern: 'TV.exe', labelId: 'time_label_entertainment', focusClass: 'distracting', priority: 10 })
    database.saveActivityRule({ id: 'allowed_code', title: 'Code', target: 'app', match: 'exact', pattern: 'Code.exe', labelId: 'time_label_code', focusClass: 'focus', priority: 10 })
    database.saveActivityRule({ id: 'overbroad_activity_rule', title: 'Overbroad activity rule', target: 'app', match: 'contains', pattern: 'aw-', labelId: 'time_label_entertainment', focusClass: 'distracting', priority: 100 })
    const base = Date.now()
    database.setTimeTrackingSettings({ watcherEnabled: false })
    expect(() => database.startFocusSession({ title: 'Unsafe GOD MODE', godMode: true })).toThrow('GOD MODE requires Activity Tracking')
    database.setTimeTrackingSettings({ watcherEnabled: true })
    database.startFocusSession({ title: 'Manual', godMode: true })
    expect(() => database.startFocusSession({ title: 'Replacement' })).toThrow('GOD MODE is already running')
    expect(() => database.setTimeTrackingSettings({ watcherEnabled: false })).toThrow('GOD MODE cannot disable Activity Tracking')
    expect(() => database.setTimeTrackingSettings({ nonFocusLabelIds: [] })).toThrow('GOD MODE cannot change Non-Focus Categories')
    expect(() => database.saveActivityRule({ id: 'loophole', title: 'Loophole', target: 'app', match: 'exact', pattern: 'TV.exe', labelId: 'time_label_code', focusClass: 'focus' })).toThrow('GOD MODE cannot change Activity Rules')
    expect(() => database.archiveActivityRule('entertainment_block')).toThrow('GOD MODE cannot change Activity Rules')
    expect(() => database.saveTimeLabel({ id: 'time_label_entertainment', title: 'Renamed', focusClass: 'focus' })).toThrow('GOD MODE cannot change Time Labels')
    database.ingestActivitySample({ capturedAt: new Date(base).toISOString(), app: 'Social.exe' })
    expect(database.consumeDistractionAlert()).toBeNull()
    expect(database.consumeGodModeBlock()).toBeNull()
    database.ingestActivitySample({ capturedAt: new Date(base + 10_000).toISOString(), app: 'Social.exe' })
    expect(database.consumeDistractionAlert()).toMatchObject({ labelId: 'time_label_social_media', durationSeconds: 10, mode: 'popup' })
    expect(database.consumeDistractionAlert()).toBeNull()
    database.ingestActivitySample({ capturedAt: new Date(base + 20_000).toISOString(), app: 'Social.exe' })
    expect(database.consumeDistractionAlert()).toBeNull()

    database.ingestActivitySample({ capturedAt: new Date(base + 21_000).toISOString(), app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toMatchObject({ labelId: 'time_label_entertainment', app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toBeNull()
    database.ingestActivitySample({ capturedAt: new Date(base + 22_000).toISOString(), app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toBeNull()
    database.ingestActivitySample({ capturedAt: new Date(base + 23_000).toISOString(), app: 'Code.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base + 24_000).toISOString(), app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toMatchObject({ labelId: 'time_label_entertainment' })
    database.ingestActivitySample({ capturedAt: new Date(base + 25_000).toISOString(), app: 'aw-qt.exe' })
    expect(database.consumeGodModeBlock()).toBeNull()
    expect(() => database.pauseFocusSession()).toThrow('GOD MODE cannot be paused')
    expect(() => database.setTimeTrackingSettings({ trackingPaused: true })).toThrow('GOD MODE cannot enable Pause Tracking')
    database.stopFocusSession()
    expect(database.consumeGodModeBlock()).toBeNull()
    database.close()
  })

  it('binds universal GOD MODE to a target without creating a focus entry', () => {
    const database = createDatabase()
    database.setTimeTrackingSettings({ watcherEnabled: true, trackingPaused: false, nonFocusLabelIds: ['time_label_entertainment'] })
    database.saveActivityRule({ id: 'universal_tv', title: 'TV', target: 'app', match: 'exact', pattern: 'TV.exe', labelId: 'time_label_entertainment', focusClass: 'distracting', priority: 10 })
    const base = new Date()
    expect(database.startUniversalGodMode({ kind: 'daily_kpi', id: 'reels_posted', title: 'Reels posted' }, base)).toMatchObject({ active: true, targetKind: 'daily_kpi', targetId: 'reels_posted', targetTitle: 'Reels posted' })
    expect(database.getFocusState().active).toBeNull()
    database.ingestActivitySample({ capturedAt: new Date(base.getTime() + 1_000).toISOString(), app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toMatchObject({ scope: 'universal', labelId: 'time_label_entertainment', app: 'TV.exe' })
    expect(database.getTimeTrackingDashboard({ start: base.toISOString(), end: new Date(base.getTime() + 2_000).toISOString() }).totalSeconds).toBe(0)
    const recordedBeforePause = database.list('activityReviewItems').length
    expect(() => database.setTimeTrackingSettings({ trackingPaused: true })).not.toThrow()
    expect(database.getTimeTrackingSettings().trackingPaused).toBe(true)
    database.ingestActivitySample({ capturedAt: new Date(base.getTime() + 2_000).toISOString(), app: 'Code.exe' })
    database.ingestActivitySample({ capturedAt: new Date(base.getTime() + 3_000).toISOString(), app: 'TV.exe' })
    expect(database.consumeGodModeBlock()).toMatchObject({ scope: 'universal', labelId: 'time_label_entertainment', app: 'TV.exe' })
    expect(database.list('activityReviewItems')).toHaveLength(recordedBeforePause)
    expect(database.list('focusSessions')).toHaveLength(0)
    expect(() => database.setTimeTrackingSettings({ nonFocusLabelIds: [] })).toThrow('GOD MODE cannot change Non-Focus Categories')
    expect(database.getUniversalGodMode()).toMatchObject({ active: true, targetId: 'reels_posted' })
    expect(() => database.endUniversalGodMode()).toThrow('Type GIVE UP exactly')
    expect(database.endUniversalGodMode({ confirmation: 'GIVE UP' }).active).toBe(false)
    database.close()
  })

  it('enforces the snapshotted Level 3 reflection and hashed exit password', () => {
    const database = createDatabase()
    database.setTimeTrackingSettings({ watcherEnabled: true, nonFocusLabelIds: ['time_label_entertainment'], godModeExitDifficulty: 3 })
    const password = 'A7!bC8@dE9#fG2$hJ3%k'
    const reflection = Array.from({ length: 10 }, (_, index) => `Sentence ${index + 1} explains why completing this assigned goal matters to my future.`).join(' ')
    expect(database.startUniversalGodMode({ kind: 'daily_kpi', id: 'reels_posted', title: 'Reels posted' }, new Date(), password)).toMatchObject({ active: true, exitDifficulty: 3 })
    expect(() => database.setTimeTrackingSettings({ godModeExitDifficulty: 1 })).toThrow('cannot change its exit difficulty')
    expect(() => database.endUniversalGodMode({ reflection, password: 'A7!bC8@dE9#fG2$hJ3&x' })).toThrow('password is incorrect')
    expect(database.endUniversalGodMode({ reflection, password }).active).toBe(false)
    database.close()
  })

  it('captures bounded recent activity before a timer and applies optional title constraints as an AND condition', () => {
    const database = createDatabase()
    database.saveActivityRule({
      id: 'code_project', title: 'Project code', target: 'app', match: 'exact', pattern: 'Code.exe',
      titlePattern: 'Project Alpha', titleMatch: 'contains', labelId: 'time_label_code', focusClass: 'focus', priority: 10
    })
    const base = Date.now()
    database.ingestActivitySample({ capturedAt: new Date(base).toISOString(), app: 'Chrome.exe', windowTitle: 'Project Alpha' })
    database.ingestActivitySample({ capturedAt: new Date(base + 1_000).toISOString(), app: 'Code.exe', windowTitle: 'Inbox' })
    database.ingestActivitySample({ capturedAt: new Date(base + 2_000).toISOString(), app: 'Code.exe', windowTitle: 'Project Alpha' })
    const count = database.list('activityReviewItems').length
    database.ingestActivitySample({ capturedAt: new Date(base + 3_000).toISOString(), app: 'Code.exe', windowTitle: 'Project Alpha' })
    expect(database.list('activityReviewItems')).toHaveLength(count)
    const recent = database.getTimeTrackingDashboard().recentActivity
    expect(recent.find((item) => item.app === 'Chrome.exe')?.labelId).toBeUndefined()
    expect(recent.find((item) => item.app === 'Code.exe' && item.windowTitle === 'Inbox')?.labelId).toBeUndefined()
    expect(recent.find((item) => item.app === 'Code.exe' && item.windowTitle === 'Project Alpha')).toMatchObject({ labelId: 'time_label_code', ruleId: 'code_project' })
    database.setTimeTrackingSettings({ trackingPaused: true })
    database.ingestActivitySample({ capturedAt: new Date(base + 4_000).toISOString(), app: 'Other.exe' })
    expect(database.list('activityReviewItems')).toHaveLength(count)
    database.close()
  })
})

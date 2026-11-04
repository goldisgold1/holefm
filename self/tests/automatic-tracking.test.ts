import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'

const temporaryDirectories: string[] = []

type DatabaseFixture = {
  database: AppDatabase
  directory: string
  path: string
}

function createDatabase(): DatabaseFixture {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-automatic-time-'))
  const path = join(directory, 'test.sqlite')
  temporaryDirectories.push(directory)
  const database = new AppDatabase(path)
  database.seed(join(directory, 'missing-doctrine'))
  return { database, directory, path }
}

function iso(base: number, seconds: number): string {
  return new Date(base + seconds * 1000).toISOString()
}

function addStandardRules(database: AppDatabase): void {
  database.saveActivityRule({
    id: 'rule_work',
    title: 'Development work',
    target: 'app',
    match: 'exact',
    pattern: 'Code.exe',
    labelId: 'time_label_deep_work',
    focusClass: 'focus',
    priority: 100
  })
  database.saveActivityRule({
    id: 'rule_break',
    title: 'Entertainment break',
    target: 'app',
    match: 'exact',
    pattern: 'Entertainment.exe',
    labelId: 'time_label_break',
    focusClass: 'distracting',
    priority: 100
  })
}

function addSecondFocusRule(database: AppDatabase): void {
  database.saveActivityRule({
    id: 'rule_research',
    title: 'Research work',
    target: 'app',
    match: 'exact',
    pattern: 'Research.exe',
    labelId: 'time_label_research',
    focusClass: 'focus',
    priority: 100
  })
}

function ingest(database: AppDatabase, capturedAt: string, app: string): void {
  database.ingestActivitySample({ capturedAt, app, windowTitle: `${app} foreground window` })
}

function ingestContinuous(database: AppDatabase, base: number, startSeconds: number, endSeconds: number, app: string): void {
  for (let second = startSeconds; second < endSeconds; second += 10) ingest(database, iso(base, second), app)
  ingest(database, iso(base, endSeconds), app)
}

afterEach(() => {
  for (const directory of temporaryDirectories.splice(0)) {
    rmSync(directory, { recursive: true, force: true })
  }
})

describe('Rize-style automatic focus detection', () => {
  it('does not detect while globally disabled and starts detecting again when enabled', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T01:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: false,
        trackingPaused: false,
        autoStartThresholdSeconds: 180
      })

      ingest(database, iso(base, 0), 'Code.exe')
      ingest(database, iso(base, 180), 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(0)

      database.setTimeTrackingSettings({ automaticTrackingEnabled: true })
      ingestContinuous(database, base, 300, 480, 'Code.exe')

      expect(database.list('focusSessions')).toHaveLength(1)
      expect(database.getTimeTrackingDashboard({ start: iso(base, 300), end: iso(base, 480) }).entries[0]).toMatchObject({
        automatic: true,
        labelId: 'time_label_deep_work',
        labelSource: 'rule',
        status: 'running'
      })
    } finally {
      database.close()
    }
  })

  it('suppresses candidates while tracking is paused and requires a fresh continuous candidate after resume', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T02:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: true,
        autoStartThresholdSeconds: 180
      })

      ingest(database, iso(base, 0), 'Code.exe')
      ingest(database, iso(base, 300), 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(0)

      database.setTimeTrackingSettings({ trackingPaused: false })
      ingestContinuous(database, base, 600, 779, 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(0)
      ingest(database, iso(base, 780), 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(1)
    } finally {
      database.close()
    }
  })

  it('starts at exactly three continuous minutes and backdates Work Hours to the candidate start', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T03:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180
      })

      ingestContinuous(database, base, 0, 179, 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(0)

      ingest(database, iso(base, 180), 'Code.exe')
      const session = database.list('focusSessions')[0]
      expect(session).toMatchObject({
        automatic: true,
        labelId: 'time_label_deep_work',
        labelSource: 'rule',
        status: 'running',
        sessionStartedAt: iso(base, 0)
      })
      expect(database.list('focusSegments')).toContainEqual(expect.objectContaining({
        sessionId: session?.id,
        startedAt: iso(base, 0),
        endedAt: null
      }))
      expect(database.getTimeTrackingDashboard({ start: iso(base, 0), end: iso(base, 180) }).totalSeconds).toBe(180)
    } finally {
      database.close()
    }
  })

  it('keeps detecting across a cluster of focus apps and labels while universal God Mode is active', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      addSecondFocusRule(database)
      database.saveWorkspaceRecord('db_goals', {
        id: 'goal_cluster_parent',
        title: 'Cluster focus parent',
        status: 'Active',
        target: 1,
        completionCriteria: 'Complete the focus cluster'
      })
      database.saveWorkspaceRecord('db_input_goals', {
        id: 'input_cluster_target',
        title: 'Finish the focus cluster',
        status: 'Active',
        goalId: 'goal_cluster_parent',
        progressMode: 'average_completion'
      })
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        nonFocusLabelIds: ['time_label_break']
      })
      database.startUniversalGodMode({ kind: 'input_goal', id: 'input_cluster_target', title: 'Finish the focus cluster' })
      const base = Date.parse('2026-08-21T03:15:00.000Z')

      for (let second = 0; second <= 180; second += 10) {
        ingest(database, iso(base, second), second % 20 === 0 ? 'Code.exe' : 'Research.exe')
        if (second === 60) {
          ingest(database, iso(base, 62), 'TransientBrowserTab.exe')
          ingest(database, iso(base, 64), 'Research.exe')
        }
        if (second === 120) {
          expect(database.getTimeTrackingDashboard().trackingStatus).toMatchObject({
            state: 'detecting',
            detectionSeconds: 120
          })
        }
      }

      expect(database.getUniversalGodMode().active).toBe(true)
      expect(database.list('focusSessions')[0]).toMatchObject({
        automatic: true,
        status: 'running',
        sessionStartedAt: iso(base, 0)
      })
    } finally {
      database.close()
    }
  })

  it('requires fresh heartbeats for the candidate and splits a running automatic session at a sample gap', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T03:30:00.000Z')
      database.setTimeTrackingSettings({ automaticTrackingEnabled: true, trackingPaused: false, autoStartThresholdSeconds: 180 })

      ingest(database, iso(base, 0), 'Code.exe')
      ingest(database, iso(base, 16), 'Code.exe')
      expect(database.list('focusSessions')).toHaveLength(0)
      expect(database.getTimeTrackingDashboard().trackingStatus).toMatchObject({ state: 'detecting', detectionSeconds: 0 })

      ingestContinuous(database, base, 16, 196, 'Code.exe')
      const first = database.list('focusSessions')[0]!
      expect(first).toMatchObject({ status: 'running', automatic: true, sessionStartedAt: iso(base, 16) })

      ingest(database, iso(base, 212), 'Code.exe')
      expect(database.get('focusSessions', first.id)).toMatchObject({ status: 'stopped', endedAt: iso(base, 196) })
      expect(database.getFocusState().active).toBeNull()
      expect(database.getTimeTrackingDashboard().trackingStatus).toMatchObject({ state: 'detecting', detectionSeconds: 0 })
    } finally {
      database.close()
    }
  })

  it('periodically expires a running automatic stopwatch at its last activity observation', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T03:45:00.000Z')
      database.setTimeTrackingSettings({ automaticTrackingEnabled: true, trackingPaused: false, autoStartThresholdSeconds: 180 })
      ingestContinuous(database, base, 0, 180, 'Code.exe')
      const session = database.list('focusSessions')[0]!

      database.expireStaleAutomaticTracking(new Date(iso(base, 196)))

      expect(database.get('focusSessions', session.id)).toMatchObject({ status: 'stopped', endedAt: iso(base, 180) })
      expect(database.getFocusState().active).toBeNull()
    } finally {
      database.close()
    }
  })

  it('never auto-starts from a label selected as non-focus', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T04:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        nonFocusLabelIds: ['time_label_break']
      })

      ingest(database, iso(base, 0), 'Entertainment.exe')
      ingest(database, iso(base, 180), 'Entertainment.exe')
      ingest(database, iso(base, 600), 'Entertainment.exe')

      expect(database.list('focusSessions')).toHaveLength(0)
      expect(database.getTimeTrackingDashboard({ start: iso(base, 0), end: iso(base, 601) }).totalSeconds).toBe(0)
    } finally {
      database.close()
    }
  })

  it('auto-stops only after the configured non-focus grace has remained continuous', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T05:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        autoStopGraceSeconds: 300,
        nonFocusLabelIds: ['time_label_break'],
        distractionLabelIds: ['time_label_break']
      })

      ingestContinuous(database, base, 0, 180, 'Code.exe')
      const sessionId = database.list('focusSessions')[0]?.id
      ingest(database, iso(base, 190), 'Code.exe')
      ingestContinuous(database, base, 200, 499, 'Entertainment.exe')
      expect(database.get('focusSessions', String(sessionId))).toMatchObject({ status: 'running' })

      ingest(database, iso(base, 500), 'Entertainment.exe')
      expect(database.get('focusSessions', String(sessionId))).toMatchObject({
        automatic: true,
        status: 'stopped',
        endedAt: iso(base, 500)
      })
      expect(database.list('focusSegments')).toContainEqual(expect.objectContaining({
        sessionId,
        startedAt: iso(base, 0),
        endedAt: iso(base, 500),
        elapsedSeconds: 500
      }))
      expect(database.getTimeTrackingDashboard({ start: iso(base, 0), end: iso(base, 501) }).totalSeconds).toBe(500)
    } finally {
      database.close()
    }
  })

  it('keeps a brief distraction inside the automatic entry as evidence and lowers its focus score', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const base = Date.parse('2026-08-21T06:00:00.000Z')
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        autoStopGraceSeconds: 300,
        nonFocusLabelIds: ['time_label_break'],
        distractionLabelIds: ['time_label_break']
      })

      ingestContinuous(database, base, 0, 180, 'Code.exe')
      ingest(database, iso(base, 190), 'Code.exe')
      ingestContinuous(database, base, 200, 220, 'Entertainment.exe')
      ingest(database, iso(base, 230), 'Code.exe')

      const report = database.getTimeTrackingReport({ start: iso(base, 0), end: iso(base, 231) })
      expect(database.list('focusSessions')[0]).toMatchObject({ status: 'running', automatic: true })
      expect(database.list('activitySegments')).toContainEqual(expect.objectContaining({
        app: 'Entertainment.exe',
        labelId: 'time_label_break',
        focusClass: 'distracting',
        startedAt: iso(base, 200),
        endedAt: iso(base, 230)
      }))
      expect(report.focusEvidence.distractingSeconds).toBe(30)
      expect(report.focusEvidence.focusSeconds).toBeGreaterThan(0)
      expect(report.focusEvidence.focusPercent).toBeGreaterThan(0)
      expect(report.focusEvidence.focusPercent).toBeLessThan(100)
    } finally {
      database.close()
    }
  })

  it('never replaces or auto-stops an explicit manual session', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        autoStopGraceSeconds: 300,
        nonFocusLabelIds: ['time_label_break']
      })
      const manual = database.startFocusSession({ title: 'Explicit manual work', labelId: 'time_label_deep_work' }).active!
      const base = Date.now() + 1000

      ingest(database, iso(base, 0), 'Code.exe')
      ingest(database, iso(base, 200), 'Code.exe')
      ingest(database, iso(base, 220), 'Entertainment.exe')
      ingest(database, iso(base, 600), 'Entertainment.exe')

      expect(database.list('focusSessions')).toHaveLength(1)
      const savedManual = database.get('focusSessions', manual.id)
      expect(savedManual).toMatchObject({
        id: manual.id,
        status: 'running',
        automatic: false,
        labelLocked: true
      })
    } finally {
      database.close()
    }
  })

  it('recovers an interrupted automatic stopwatch without losing its backdated time', () => {
    const fixture = createDatabase()
    let reopened: AppDatabase | undefined
    try {
      addStandardRules(fixture.database)
      fixture.database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180
      })
      const threshold = Date.now()
      ingestContinuous(fixture.database, threshold, -180, 0, 'Code.exe')
      const session = fixture.database.list('focusSessions')[0]
      expect(session).toMatchObject({ automatic: true, status: 'running' })
      fixture.database.close()

      reopened = new AppDatabase(fixture.path)
      reopened.seed(join(fixture.directory, 'missing-doctrine'))
      reopened.recoverInterruptedTracking()

      expect(reopened.get('focusSessions', String(session?.id))).toMatchObject({
        automatic: true,
        status: 'stopped',
        stopReason: 'app_interrupted'
      })
      const recoveredSegments = reopened.list('focusSegments').filter((segment) => segment.sessionId === session?.id)
      expect(recoveredSegments).toHaveLength(1)
      expect(recoveredSegments[0]).toMatchObject({ startedAt: iso(threshold, -180) })
      expect(recoveredSegments[0]?.endedAt).toBeTruthy()
      expect(Number(recoveredSegments[0]?.elapsedSeconds)).toBeGreaterThanOrEqual(180)
      expect(reopened.list('activitySegments').filter((segment) => segment.sessionId === session?.id && !segment.endedAt)).toHaveLength(0)
    } finally {
      reopened?.close()
    }
  })

  it('emits one distraction alert at the exact threshold, then rearms only after allowed work resumes', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        distractionBlockerMode: 'popup',
        distractionLabelIds: ['time_label_break'],
        distractionThresholdSeconds: 30,
        nonFocusLabelIds: ['time_label_break']
      })
      const session = database.startFocusSession({ title: 'Manual work', labelId: 'time_label_deep_work' }).active!
      const base = Date.now() + 1000

      ingest(database, iso(base, 0), 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toBeNull()
      ingestContinuous(database, base, 10, 29, 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toBeNull()
      ingest(database, iso(base, 30), 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toMatchObject({
        sessionId: session.id,
        labelId: 'time_label_break',
        labelTitle: 'Break',
        app: 'Entertainment.exe',
        durationSeconds: 30,
        detectedAt: iso(base, 30),
        mode: 'popup'
      })
      expect(database.consumeDistractionAlert()).toBeNull()

      ingest(database, iso(base, 60), 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toBeNull()
      ingest(database, iso(base, 61), 'Code.exe')
      expect(database.consumeDistractionAlert()).toBeNull()
      ingestContinuous(database, base, 62, 92, 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toMatchObject({
        sessionId: session.id,
        durationSeconds: 30,
        detectedAt: iso(base, 92),
        mode: 'popup'
      })
    } finally {
      database.close()
    }
  })

  it('does not prompt outside an active work session or for a non-focus label not selected for blocking', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: false,
        trackingPaused: false,
        distractionBlockerMode: 'notification',
        distractionLabelIds: [],
        distractionThresholdSeconds: 30,
        nonFocusLabelIds: ['time_label_break']
      })
      const base = Date.now() + 1000

      ingest(database, iso(base, 0), 'Entertainment.exe')
      ingest(database, iso(base, 60), 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toBeNull()

      database.startFocusSession({ title: 'Manual work', labelId: 'time_label_deep_work' })
      ingest(database, iso(base, 70), 'Entertainment.exe')
      ingest(database, iso(base, 130), 'Entertainment.exe')
      expect(database.consumeDistractionAlert()).toBeNull()
    } finally {
      database.close()
    }
  })

  it.each([
    { kind: 'neutral', app: 'Meeting.exe' },
    { kind: 'raw unmatched', app: 'Mystery.exe' }
  ])('starts and completes auto-stop grace for persistent $kind activity', ({ kind, app }) => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.saveActivityRule({
        id: 'rule_meeting',
        title: 'Neutral meeting',
        target: 'app',
        match: 'exact',
        pattern: 'Meeting.exe',
        labelId: 'time_label_meetings',
        focusClass: 'neutral',
        priority: 100
      })
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180,
        autoStopGraceSeconds: 300,
        nonFocusLabelIds: [],
        distractionLabelIds: []
      })
      const base = Date.parse('2026-08-21T08:00:00.000Z')
      ingestContinuous(database, base, 0, 180, 'Code.exe')
      const sessionId = database.list('focusSessions')[0]?.id

      ingest(database, iso(base, 190), 'Code.exe')
      ingestContinuous(database, base, 200, 499, app)
      expect(database.get('focusSessions', String(sessionId))).toMatchObject({ status: 'running', automatic: true })
      ingest(database, iso(base, 500), app)

      expect(database.get('focusSessions', String(sessionId))).toMatchObject({
        status: 'stopped',
        automatic: true,
        endedAt: iso(base, 500)
      })
      const evidence = database.getTimeTrackingReport({ start: iso(base, 0), end: iso(base, 501) }).focusEvidence
      if (kind === 'neutral') expect(evidence.neutralSeconds).toBe(300)
      else expect(evidence.uncategorizedSeconds).toBe(300)
    } finally {
      database.close()
    }
  })

  it('keeps a paused manual session authoritative and never starts a second automatic session', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180
      })
      const manual = database.startFocusSession({ title: 'Paused manual session', labelId: 'time_label_deep_work' }).active!
      database.pauseFocusSession()
      const base = Date.parse('2026-08-21T09:00:00.000Z')

      ingestContinuous(database, base, 0, 180, 'Code.exe')
      ingest(database, iso(base, 600), 'Code.exe')

      expect(database.list('focusSessions')).toHaveLength(1)
      expect(database.get('focusSessions', manual.id)).toMatchObject({ id: manual.id, automatic: false, status: 'paused' })
      expect(database.getTimeTrackingDashboard().trackingStatus).toMatchObject({ state: 'waiting', detectionSeconds: 0 })
    } finally {
      database.close()
    }
  })

  it('does not backdate manual-session activity evidence across a stale sample gap', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const session = database.startFocusSession({ title: 'Manual evidence', labelId: 'time_label_deep_work' }).active!
      const base = Date.now() + 1_000

      ingest(database, iso(base, 0), 'Code.exe')
      ingest(database, iso(base, 30), 'Code.exe')
      ingest(database, iso(base, 40), 'Code.exe')

      const segments = database.list('activitySegments').filter((segment) => segment.sessionId === session.id)
      expect(segments).toHaveLength(2)
      expect(segments).toContainEqual(expect.objectContaining({ startedAt: iso(base, 0), endedAt: iso(base, 0), elapsedSeconds: 0 }))
      expect(segments).toContainEqual(expect.objectContaining({ startedAt: iso(base, 30), lastSeenAt: iso(base, 40), endedAt: null }))
    } finally {
      database.close()
    }
  })

  it('persists recent unclassified app, title, and full-URL review evidence before any session exists', () => {
    const fixture = createDatabase()
    let current: AppDatabase | undefined = fixture.database
    try {
      current.setTimeTrackingSettings({ automaticTrackingEnabled: false, persistWindowTitles: true, persistFullUrls: true })
      const capturedAt = '2026-08-21T10:00:00.000Z'
      current.ingestActivitySample({
        capturedAt,
        app: 'chrome.exe',
        siteHost: 'unclassified.example',
        url: 'https://unclassified.example/private/path?review=1',
        windowTitle: 'Unclassified research tab'
      })

      expect(current.list('focusSessions')).toHaveLength(0)
      expect(current.getTimeTrackingDashboard().recentUnclassified).toContainEqual(expect.objectContaining({
        app: 'chrome.exe',
        siteHost: 'unclassified.example',
        url: 'https://unclassified.example/private/path?review=1',
        windowTitle: 'Unclassified research tab',
        firstSeenAt: capturedAt,
        lastSeenAt: capturedAt,
        focusClass: 'uncategorized'
      }))

      current.close()
      current = undefined
      current = new AppDatabase(fixture.path)
      current.seed(join(fixture.directory, 'missing-doctrine'))
      expect(current.getTimeTrackingDashboard().recentUnclassified).toContainEqual(expect.objectContaining({
        app: 'chrome.exe',
        url: 'https://unclassified.example/private/path?review=1',
        windowTitle: 'Unclassified research tab',
        lastSeenAt: capturedAt
      }))
    } finally {
      current?.close()
    }
  })
})

describe('GOD MODE focus enforcement', () => {
  it('hard-blocks selected non-focus labels immediately, only once until allowed activity clears the latch', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.saveActivityRule({
        id: 'rule_admin',
        title: 'Neutral admin',
        target: 'app',
        match: 'exact',
        pattern: 'Admin.exe',
        labelId: 'time_label_admin',
        focusClass: 'neutral',
        priority: 100
      })
      database.setTimeTrackingSettings({
        nonFocusLabelIds: ['time_label_break'],
        distractionLabelIds: [],
        distractionBlockerMode: 'off'
      })
      const session = database.startFocusSession({
        title: 'Unbreakable work',
        labelId: 'time_label_deep_work',
        godMode: true
      }).active!
      const base = Date.now() + 1000
      expect(database.get('focusSessions', session.id)).toMatchObject({ automatic: false, godMode: true, status: 'running' })

      ingest(database, iso(base, 0), 'Code.exe')
      expect(database.consumeGodModeBlock()).toBeNull()
      ingest(database, iso(base, 1), 'Admin.exe')
      expect(database.consumeGodModeBlock()).toBeNull()
      ingest(database, iso(base, 2), 'Unmatched.exe')
      expect(database.consumeGodModeBlock()).toBeNull()

      ingest(database, iso(base, 3), 'Entertainment.exe')
      expect(database.consumeGodModeBlock()).toMatchObject({
        sessionId: session.id,
        labelId: 'time_label_break',
        labelTitle: 'Break',
        app: 'Entertainment.exe',
        detectedAt: iso(base, 3)
      })
      ingest(database, iso(base, 4), 'Entertainment.exe')
      expect(database.consumeGodModeBlock()).toBeNull()

      ingest(database, iso(base, 5), 'Code.exe')
      expect(database.consumeGodModeBlock()).toBeNull()
      ingest(database, iso(base, 6), 'Entertainment.exe')
      expect(database.consumeGodModeBlock()).toMatchObject({ sessionId: session.id, detectedAt: iso(base, 6) })

      database.stopFocusSession(false, new Date(iso(base, 7)))
      expect(database.consumeGodModeBlock()).toBeNull()
    } finally {
      database.close()
    }
  })

  it('rejects every pause reason but permits both stop and completion', () => {
    const { database } = createDatabase()
    try {
      const first = database.startFocusSession({ title: 'GOD MODE stop', godMode: true }).active!
      for (const reason of ['manual', 'idle', 'suspend', 'app_exit', 'tracking_paused']) {
        expect(() => database.pauseFocusSession(reason, 300)).toThrowError('GOD MODE cannot be paused. Stop or complete the session instead.')
      }
      expect(database.get('focusSessions', first.id)).toMatchObject({ status: 'running', godMode: true })
      expect(() => database.stopFocusSession(false)).not.toThrow()
      expect(database.get('focusSessions', first.id)).toMatchObject({ status: 'stopped', godMode: true })

      const second = database.startFocusSession({ title: 'GOD MODE complete', godMode: true }).active!
      expect(() => database.stopFocusSession(true)).not.toThrow()
      expect(database.get('focusSessions', second.id)).toMatchObject({ status: 'completed', godMode: true })
    } finally {
      database.close()
    }
  })

  it('rejects restoring a Time Labels schema revision while GOD MODE is running', () => {
    const { database } = createDatabase()
    try {
      const original = database.workspaceBundle().databases.find((item) => item.id === 'db_time_labels')!
      database.saveWorkspaceDatabase({ ...original, name: 'Modified Time Labels' })
      const revision = database.listRevisions('databaseSchema', 'db_time_labels')[0]!
      database.startFocusSession({ title: 'Protected labels', godMode: true })

      expect(() => database.restoreRevision(revision.id)).toThrowError('GOD MODE cannot change Time Labels. Stop or complete the session first.')
      expect(database.workspaceBundle().databases.find((item) => item.id === 'db_time_labels')).toMatchObject({ name: 'Modified Time Labels' })
    } finally {
      database.close()
    }
  })

  it('suspends only GOD MODE accounting and reopens it on the next non-idle sample', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      const session = database.startFocusSession({ title: 'GOD MODE accounting', godMode: true }).active!
      const base = Date.now() + 1_000
      ingest(database, iso(base, 0), 'Code.exe')

      database.suspendFocusAccounting('idle', 60, new Date(iso(base, 120)))
      expect(database.get('focusSessions', session.id)).toMatchObject({
        status: 'running',
        godMode: true,
        accountingSuspended: true,
        accountingSuspendReason: 'idle',
        accountingSuspendedAt: iso(base, 60)
      })
      expect(database.list('focusSegments').filter((segment) => segment.sessionId === session.id && !segment.endedAt)).toHaveLength(0)
      expect(() => database.suspendFocusAccounting('idle')).not.toThrow()

      database.ingestActivitySample({ capturedAt: iso(base, 121), app: 'Code.exe', idle: true })
      expect(database.list('focusSegments').filter((segment) => segment.sessionId === session.id && !segment.endedAt)).toHaveLength(0)
      ingest(database, iso(base, 122), 'Code.exe')
      expect(database.get('focusSessions', session.id)).toMatchObject({ status: 'running', accountingSuspended: false })
      expect(database.list('focusSegments')).toContainEqual(expect.objectContaining({ sessionId: session.id, startedAt: iso(base, 122), endedAt: null }))
    } finally {
      database.close()
    }
  })

  it('recovers interrupted GOD MODE as running with accounting suspended', () => {
    const fixture = createDatabase()
    let reopened: AppDatabase | undefined
    try {
      addStandardRules(fixture.database)
      const session = fixture.database.startFocusSession({ title: 'Persistent GOD MODE', godMode: true }).active!
      const checkpoint = new Date()
      fixture.database.checkpointFocusSession(checkpoint)
      fixture.database.close()

      reopened = new AppDatabase(fixture.path)
      reopened.seed(join(fixture.directory, 'missing-doctrine'))
      reopened.recoverInterruptedTracking()
      expect(reopened.get('focusSessions', session.id)).toMatchObject({
        status: 'running',
        godMode: true,
        accountingSuspended: true,
        accountingSuspendReason: 'app_interrupted'
      })
      expect(reopened.list('focusSegments').filter((segment) => segment.sessionId === session.id && !segment.endedAt)).toHaveLength(0)

      const resumedAt = new Date(checkpoint.getTime() + 1_000)
      reopened.ingestActivitySample({ capturedAt: resumedAt.toISOString(), app: 'Code.exe' })
      expect(reopened.get('focusSessions', session.id)).toMatchObject({ status: 'running', accountingSuspended: false })
      expect(reopened.list('focusSegments')).toContainEqual(expect.objectContaining({ sessionId: session.id, startedAt: resumedAt.toISOString(), endedAt: null }))
    } finally {
      reopened?.close()
    }
  })

  it('never marks an automatically detected session as GOD MODE', () => {
    const { database } = createDatabase()
    try {
      addStandardRules(database)
      database.setTimeTrackingSettings({
        automaticTrackingEnabled: true,
        trackingPaused: false,
        autoStartThresholdSeconds: 180
      })
      const base = Date.parse('2026-08-21T07:00:00.000Z')
      ingestContinuous(database, base, 0, 180, 'Code.exe')

      expect(database.list('focusSessions')).toContainEqual(expect.objectContaining({ automatic: true, godMode: false, status: 'running' }))
      expect(database.consumeGodModeBlock()).toBeNull()
    } finally {
      database.close()
    }
  })
})

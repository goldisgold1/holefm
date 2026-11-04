import type {
  RuntimeInfo,
  AppEntity,
  BrowserViewBounds,
  BrowserViewState,
  CoachRequest,
  Dashboard,
  EntityRecord,
  FormulaNode,
  HabitDefinition,
  MealEstimateRequest,
  MetricObservation,
  PresetPack,
  QuickCaptureKind,
  RobotState,
  SavedView,
  TranscendenceApi,
  WorkspaceDatabase,
  WorkspacePage,
  PageBlock,
  WorkflowTemplate,
  FocusStartOptions,
  FocusCompletionResult,
  HudResistanceContinueInput,
  HudResistanceDefeatInput,
  HudResistanceFeltInput,
  TimeTrackingRange,
  TimeLabelInput,
  TimePlanInput,
  TimeEntryInput,
  TimeEntryUpdateInput,
  TimeTrackingSettings,
  ActivityRuleInput,
  UniversalGodModeStartInput,
  UniversalGodModeExitChallenge
} from './contracts.js'

// One mapping from the typed TranscendenceApi to IPC channel names, shared by
// the Electron preload (ipcRenderer transport) and the browser build (HTTP
// transport). Add new API methods here; never call channels by hand.
export interface TranscendenceTransport {
  invoke(channel: string, ...args: unknown[]): Promise<any>
  subscribe(channel: string, listener: (...args: any[]) => void): () => void
}

export function createTranscendenceApi(transport: TranscendenceTransport, runtime: RuntimeInfo): TranscendenceApi {
  return {
    runtime,
    bootstrap: () => transport.invoke('app:bootstrap'),
    accounting: {
      dashboard: (bookId, month) => transport.invoke('accounting:dashboard', bookId, month),
      motivation: () => transport.invoke('accounting:motivation'),
      post: (input) => transport.invoke('accounting:post', input),
      postDraft: (id) => transport.invoke('accounting:post-draft', id),
      reverse: (id, reason) => transport.invoke('accounting:reverse', id, reason),
      deleteEntry: (id) => transport.invoke('accounting:delete-entry', id),
      latestUsdVnd: (refresh) => transport.invoke('accounting:latest-usd-vnd', refresh),
      saveAccount: (input) => transport.invoke('accounting:save-account', input),
      archiveAccount: (id) => transport.invoke('accounting:archive-account', id),
      saveCategory: (input) => transport.invoke('accounting:save-category', input),
      archiveCategory: (id) => transport.invoke('accounting:archive-category', id),
      saveBudget: (input) => transport.invoke('accounting:save-budget', input),
      deleteBudget: (id) => transport.invoke('accounting:delete-budget', id),
      saveBudgetGoal: (input) => transport.invoke('accounting:save-budget-goal', input),
      archiveBudgetGoal: (id) => transport.invoke('accounting:archive-budget-goal', id),
      allocateBudgetGoals: (month) => transport.invoke('accounting:allocate-budget-goals', month),
      moveBudgetGoalFunds: (input) => transport.invoke('accounting:move-budget-goal-funds', input),
      fundBudgetGoal: (input) => transport.invoke('accounting:fund-budget-goal', input),
      saveMetricMapping: (input) => transport.invoke('accounting:save-metric-mapping', input),
      closeWeek: (input) => transport.invoke('accounting:close-week', input),
      exportCsv: (kind, bookId) => transport.invoke('accounting:export-csv', kind, bookId),
      exportJson: () => transport.invoke('accounting:export-json'),
      importJson: () => transport.invoke('accounting:import-json'),
      openSyncWindow: () => transport.invoke('accounting:sync-open'),
      syncStatus: () => transport.invoke('accounting:sync-status'),
      stopSync: () => transport.invoke('accounting:sync-stop'),
      syncNow: () => transport.invoke('accounting:sync-now'),
      createPairingCode: () => transport.invoke('accounting:pair-create'),
      joinPairing: (code) => transport.invoke('accounting:pair-join', code),
      revokePeer: () => transport.invoke('accounting:pair-revoke'),
      resolveConflict: (id, choice) => transport.invoke('accounting:resolve-conflict', id, choice)
    },
    morningRoutine: {
      overview: (date) => transport.invoke('morning:overview', date),
      save: (item) => transport.invoke('morning:save', item),
      remove: (id) => transport.invoke('morning:remove', id),
      check: (input) => transport.invoke('morning:check', input),
      feelResistance: (input) => transport.invoke('morning:resistance', input)
    },
    sleep: {
      overview: (date) => transport.invoke('sleep:overview', date),
      save: (input) => transport.invoke('sleep:save', input),
      remove: (id) => transport.invoke('sleep:remove', id)
    },
    entities: {
      list: (entity: AppEntity) => transport.invoke('entity:list', entity),
      upsert: (entity: AppEntity, record: EntityRecord) =>
        transport.invoke('entity:upsert', entity, record),
      remove: (entity: AppEntity, id: string) => transport.invoke('entity:remove', entity, id)
    },
    presets: {
      exportCurrent: () => transport.invoke('preset:export'),
      importPack: (pack: PresetPack) => transport.invoke('preset:import', pack),
      reset: () => transport.invoke('preset:reset')
    },
    metrics: {
      log: (observation: Omit<MetricObservation, 'createdAt' | 'updatedAt'>) =>
        transport.invoke('metric:log', observation),
      calculateFloors: (date?: string) => transport.invoke('metric:floors', date),
      evaluateLevel: (date?: string) => transport.invoke('metric:level', date),
      analyzeOscillation: (metricId: string, rangeDays?: number, date?: string) =>
        transport.invoke('metric:oscillation', metricId, rangeDays, date),
      floorPromotions: (date?: string) => transport.invoke('metric:floor-promotions', date),
      decideFloorPromotion: (floorId, suggestedFloor, accept) => transport.invoke('metric:decide-floor-promotion', floorId, suggestedFloor, accept)
    },
    workspace: {
      get: () => transport.invoke('workspace:get'),
      saveDatabase: (database: WorkspaceDatabase) => transport.invoke('workspace:save-database', database),
      archiveDatabase: (id: string) => transport.invoke('workspace:archive-database', id),
      listRecords: (databaseId: string) => transport.invoke('workspace:list-records', databaseId),
      saveRecord: (databaseId: string, record: EntityRecord) =>
        transport.invoke('workspace:save-record', databaseId, record),
      archiveRecord: (databaseId: string, id: string) =>
        transport.invoke('workspace:archive-record', databaseId, id),
      saveView: (view: SavedView) => transport.invoke('workspace:save-view', view),
      saveDashboard: (dashboard: Dashboard) => transport.invoke('workspace:save-dashboard', dashboard),
      installTemplate: (templateId: string) => transport.invoke('workspace:install-template', templateId),
      listPages: () => transport.invoke('workspace:list-pages'),
      savePage: (page: WorkspacePage) => transport.invoke('workspace:save-page', page),
      archivePage: (id: string) => transport.invoke('workspace:archive-page', id),
      duplicatePage: (id: string) => transport.invoke('workspace:duplicate-page', id),
      listTrash: () => transport.invoke('workspace:list-trash'),
      restoreTrash: (id: string) => transport.invoke('workspace:restore-trash', id),
      listBlocks: (pageId: string) => transport.invoke('workspace:list-blocks', pageId),
      saveBlock: (block: PageBlock) => transport.invoke('workspace:save-block', block),
      archiveBlock: (id: string) => transport.invoke('workspace:archive-block', id),
      listRevisions: (entityType?: string, entityId?: string) => transport.invoke('workspace:list-revisions', entityType, entityId),
      restoreRevision: (revisionId: string) => transport.invoke('workspace:restore-revision', revisionId),
      calendarItems: (from: string, to: string) => transport.invoke('workspace:calendar-items', from, to),
      reschedule: (databaseId: string, recordId: string, start: string, end?: string) => transport.invoke('workspace:reschedule', databaseId, recordId, start, end),
      getWorkflow: (date?: string) => transport.invoke('workspace:get-workflow', date),
      saveWorkflowTemplate: (template: WorkflowTemplate) => transport.invoke('workspace:save-workflow-template', template),
      updateWorkflowStep: (runId: string, stepId: string, changes: Record<string, unknown>) => transport.invoke('workspace:update-workflow-step', runId, stepId, changes)
    },
    planning: {
      list: (date?: string, syncCalendar?: boolean, view?: 'week' | 'month') => transport.invoke('planning:list', date, syncCalendar, view),
      weekTasks: (date?: string) => transport.invoke('planning:week-tasks', date),
      saveTask: (record: EntityRecord) => transport.invoke('planning:save-task', record),
      saveWorkBlock: (record: EntityRecord) => transport.invoke('planning:save-work-block', record),
      archiveWorkBlock: (id: string) => transport.invoke('planning:archive-work-block', id),
      batchUpdateTasks: (input: { ids: string[]; projectId?: string | null; date?: string }) => transport.invoke('planning:batch-update-tasks', input),
      saveProject: (record: EntityRecord) => transport.invoke('planning:save-project', record),
      reorderCompany: (databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => transport.invoke('planning:reorder-company', databaseId, groupKey, ids),
      reorder: (databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => transport.invoke('planning:reorder', databaseId, groupKey, ids),
      archiveTask: (id: string, removeCalendar: boolean) => transport.invoke('planning:archive-task', id, removeCalendar),
      archiveProject: (id: string) => transport.invoke('planning:archive-project', id),
      resolveConflict: (id: string, choice: 'local' | 'calendar') => transport.invoke('planning:resolve-conflict', id, choice),
      onChanged: (callback: () => void) => transport.subscribe('planning:changed', () => callback())
    },
    company: {
      status: () => transport.invoke('company:status'),
      members: () => transport.invoke('company:members'),
      renameMember: (deviceId: string, name: string) => transport.invoke('company:rename-member', deviceId, name),
      conflicts: () => transport.invoke('company:conflicts'),
      resolveConflict: (id: string, choice: 'local' | 'incoming') => transport.invoke('company:resolve-conflict', id, choice),
      createPairingCode: () => transport.invoke('company:pair-create'),
      joinPairing: (code: string) => transport.invoke('company:pair-join', code),
      revokePeer: () => transport.invoke('company:pair-revoke'),
      openSync: () => transport.invoke('company:sync-open'),
      stopSync: () => transport.invoke('company:sync-stop'),
      sharePreview: (databaseId: string, id: string) => transport.invoke('company:share-preview', databaseId, id),
      share: (databaseId: string, id: string) => transport.invoke('company:share', databaseId, id),
      unshare: (databaseId: string, id: string) => transport.invoke('company:unshare', databaseId, id),
      onChanged: (callback: () => void) => transport.subscribe('company:changed', () => callback()),
      onDataChanged: (callback: () => void) => transport.subscribe('company:data-changed', () => callback())
    },
    habits: {
      list: () => transport.invoke('habit:list'),
      save: (habit: HabitDefinition) => transport.invoke('habit:save', habit),
      log: (habitId: string, date: string, value: number | boolean, skipped?: boolean) =>
        transport.invoke('habit:log', habitId, date, value, skipped)
    },
    formulas: {
      evaluate: (ast: FormulaNode, context: Record<string, unknown>) =>
        transport.invoke('formula:evaluate', ast, context)
    },
    automations: {
      run: (triggerType: string, payload: Record<string, unknown>, dryRun?: boolean) =>
        transport.invoke('automation:run', triggerType, payload, dryRun)
    },
    execution: {
      commandCenter: (date?: string) => transport.invoke('execution:command-center', date),
      guide: (date?: string) => transport.invoke('execution:guide', date),
      quickCapture: (kind: QuickCaptureKind, payload: Record<string, unknown>) =>
        transport.invoke('execution:quick-capture', kind, payload),
      getRobotState: (date?: string) => transport.invoke('execution:robot', date),
      advanceRobotState: (state: RobotState, date?: string) =>
        transport.invoke('execution:advance', state, date),
      generateMissions: () => transport.invoke('execution:missions'),
      closeDay: (date?: string) => transport.invoke('execution:close-day', date),
      runWeeklyReview: (weekStart: string) => transport.invoke('execution:weekly', weekStart),
      gamification: (date?: string) => transport.invoke('execution:gamification', date)
    },
    progression: {
      getSummary: () => transport.invoke('progression:summary'),
      getSettings: () => transport.invoke('progression:settings'),
      updateSettings: (patch) => transport.invoke('progression:update-settings', patch),
      listRewards: () => transport.invoke('progression:list-rewards'),
      saveReward: (reward) => transport.invoke('progression:save-reward', reward),
      deleteReward: (id) => transport.invoke('progression:delete-reward', id),
      claimReward: (input) => transport.invoke('progression:claim-reward', input),
      confirmSafeConsequence: (input) => transport.invoke('progression:confirm-safe-consequence', input),
      recalculate: (input) => transport.invoke('progression:recalculate', input),
      reset: (input) => transport.invoke('progression:reset', input),
      resetLatestPenalty: (input) => transport.invoke('progression:reset-latest-penalty', input),
      completeOutcomeGoal: (input) => transport.invoke('progression:complete-outcome-goal', input)
    },
    areas: {
      overview: (date?: string) => transport.invoke('areas:overview', date)
    },
    performance: {
      overview: (date?: string) => transport.invoke('performance:overview', date),
      endWeek: (date?: string) => transport.invoke('performance:end-week', date),
      deleteWeek: (id: string) => transport.invoke('performance:delete-week', id)
    },
    focus: {
      state: (date?: string) => transport.invoke('focus:state', date),
      start: (input?: string | FocusStartOptions, targetMinutes?: number, mode?: 'focus' | 'production') => transport.invoke('focus:start', input, targetMinutes, mode),
      pause: (reason?: string) => transport.invoke('focus:pause', reason),
      resume: () => transport.invoke('focus:resume'),
      extend: (minutes: number) => transport.invoke('focus:extend', minutes),
      assignTask: (taskId?: string) => transport.invoke('focus:assign-task', taskId),
      assignPriorityTask: (priorityTaskKey?: string, priorityTaskTitle?: string) => transport.invoke('focus:assign-priority-task', priorityTaskKey, priorityTaskTitle),
      assignLabel: (labelId?: string) => transport.invoke('focus:assign-label', labelId),
      stop: (complete?: boolean) => transport.invoke('focus:stop', complete),
      completeReview: (sessionId: string, results: FocusCompletionResult[]) => transport.invoke('focus:complete-review', sessionId, results),
      logOutput: (metricId: string, value: number) => transport.invoke('focus:log-output', metricId, value),
      showHud: () => transport.invoke('focus:hud-show'),
      hideHud: () => transport.invoke('focus:hud-hide'),
      showMap: () => transport.invoke('focus:map-show'),
      hideMap: () => transport.invoke('focus:map-hide'),
      toggleClickThrough: () => transport.invoke('focus:hud-click-through'),
      onChanged: (callback: () => void) => transport.subscribe('focus:changed', () => callback()),
      onClickThrough: (callback: (enabled: boolean) => void) => transport.subscribe('focus:click-through', (enabled) => callback(enabled as boolean))
    },
    timeTracking: {
      dashboard: (input?: string | TimeTrackingRange) => transport.invoke('time-tracking:dashboard', input),
      report: (range: TimeTrackingRange) => transport.invoke('time-tracking:report', range),
      saveLabel: (input: TimeLabelInput) => transport.invoke('time-tracking:save-label', input),
      archiveLabel: (id: string) => transport.invoke('time-tracking:archive-label', id),
      savePlan: (input: TimePlanInput) => transport.invoke('time-tracking:save-plan', input),
      archivePlan: (id: string) => transport.invoke('time-tracking:archive-plan', id),
      saveManualEntry: (input: TimeEntryInput) => transport.invoke('time-tracking:save-manual-entry', input),
      updateEntry: (input: TimeEntryUpdateInput) => transport.invoke('time-tracking:update-entry', input),
      entryActivity: (id: string) => transport.invoke('time-tracking:entry-activity', id),
      deleteEntry: (id: string) => transport.invoke('time-tracking:delete-entry', id),
      deleteManualEntry: (id: string) => transport.invoke('time-tracking:delete-manual-entry', id),
      getSettings: () => transport.invoke('time-tracking:get-settings'),
      setSettings: (patch: Partial<TimeTrackingSettings>) => transport.invoke('time-tracking:set-settings', patch),
      getUniversalGodMode: () => transport.invoke('time-tracking:get-universal-god-mode'),
      startUniversalGodMode: (input: UniversalGodModeStartInput) => transport.invoke('time-tracking:start-universal-god-mode', input),
      endUniversalGodMode: (challenge: UniversalGodModeExitChallenge) => transport.invoke('time-tracking:end-universal-god-mode', challenge),
      getLaunchOnStartup: () => transport.invoke('time-tracking:get-launch-on-startup'),
      setLaunchOnStartup: (enabled: boolean) => transport.invoke('time-tracking:set-launch-on-startup', enabled),
      saveRule: (input: ActivityRuleInput) => transport.invoke('time-tracking:save-rule', input),
      archiveRule: (id: string) => transport.invoke('time-tracking:archive-rule', id),
      onChanged: (callback: () => void) => transport.subscribe('time-tracking:changed', () => callback())
    },
    hud: {
      getSnapshot: () => transport.invoke('hud:snapshot'),
      setMode: (mode) => transport.invoke('hud:set-mode', mode),
      fitContent: (size) => transport.invoke('hud:fit-content', size),
      setMetric: (input) => transport.invoke('hud:set-metric', input),
      defeatResistance: (input: HudResistanceDefeatInput) => transport.invoke('hud:defeat-resistance', input),
      feelResistance: (input: HudResistanceFeltInput) => transport.invoke('hud:feel-resistance', input),
      continueResistance: (input: HudResistanceContinueInput) => transport.invoke('hud:continue-resistance', input),
      failResistance: (input: HudResistanceContinueInput) => transport.invoke('hud:fail-resistance', input),
      setPreferences: (patch) => transport.invoke('hud:set-preferences', patch),
      onChanged: (callback) => transport.subscribe('hud:changed', () => callback())
    },
    googleCalendar: {
      importCredentials: () => transport.invoke('google-calendar:import-credentials'),
      connect: () => transport.invoke('google-calendar:connect'),
      setSelectedCalendarIds: (ids) => transport.invoke('google-calendar:set-selected-calendars', ids),
      setEventDone: (calendarId, eventId, done, priority) => transport.invoke('google-calendar:set-event-done', calendarId, eventId, done, priority),
      setEventPriority: (calendarId, eventId, priority) => transport.invoke('google-calendar:set-event-priority', calendarId, eventId, priority),
      createPriorityTask: (input) => transport.invoke('google-calendar:create-priority-task', input),
      refresh: () => transport.invoke('google-calendar:refresh'),
      disconnect: () => transport.invoke('google-calendar:disconnect'),
      onChanged: (callback) => transport.subscribe('google-calendar:changed', () => callback())
    },
    settings: {
      get: () => transport.invoke('settings:get'),
      set: (key: string, value: string) => transport.invoke('settings:set', key, value),
      setSecret: (key, value) => transport.invoke('settings:set-secret', key, value),
      hasSecret: (key) => transport.invoke('settings:has-secret', key)
    },
    soundtrack: {
      state: () => transport.invoke('soundtrack:state'),
      importMp3: () => transport.invoke('soundtrack:import'),
      remove: (trackId) => transport.invoke('soundtrack:remove', trackId),
      select: (trackId, play) => transport.invoke('soundtrack:select', trackId, play),
      setPlaying: (playing) => transport.invoke('soundtrack:set-playing', playing),
      setVolume: (volume) => transport.invoke('soundtrack:set-volume', volume),
      next: () => transport.invoke('soundtrack:next'),
      previous: () => transport.invoke('soundtrack:previous'),
      onChanged: (callback) => transport.subscribe('soundtrack:changed', (state) => callback(state as Parameters<typeof callback>[0]))
    },
    browser: {
      show: (tabId: string) => transport.invoke('browser:show', tabId),
      hide: () => transport.invoke('browser:hide'),
      setLayout: (insets: { top?: number; left?: number; right?: number; bottom?: number }) =>
        transport.invoke('browser:layout', insets),
      setBounds: (bounds: BrowserViewBounds) => transport.invoke('browser:bounds', bounds),
      navigate: (url: string) => transport.invoke('browser:navigate', url),
      back: () => transport.invoke('browser:back'),
      forward: () => transport.invoke('browser:forward'),
      reload: () => transport.invoke('browser:reload'),
      setZoom: (factor: number) => transport.invoke('browser:zoom', factor),
      setAttackMode: (enabled: boolean) => transport.invoke('browser:attack', enabled),
      onState: (callback: (state: BrowserViewState) => void) => transport.subscribe('browser:state', (state) => callback(state as BrowserViewState))
    },
    embeds: {
      show: (id, url, bounds, persistent) => transport.invoke('embed:show', id, url, bounds, persistent),
      hide: (id) => transport.invoke('embed:hide', id),
      setBounds: (id, bounds) => transport.invoke('embed:bounds', id, bounds),
      getBounds: (id) => transport.invoke('embed:get-bounds', id),
      getUrl: (id) => transport.invoke('embed:get-url', id),
      reload: (id) => transport.invoke('embed:reload', id),
      navigate: (id, url) => transport.invoke('embed:navigate', id, url),
      setZoom: (id, factor) => transport.invoke('embed:zoom', id, factor)
    },
    zoom: {
      get: () => transport.invoke('app:zoom:get'),
      set: (factor: number) => transport.invoke('app:zoom:set', factor)
    },
    integrations: {
      coach: (request: CoachRequest) => transport.invoke('integration:coach', request),
      estimateMeal: (request: MealEstimateRequest) => transport.invoke('integration:estimate-meal', request),
      importDoctrinePdf: () => transport.invoke('integration:import-pdf'),
      searchDoctrine: (query: string) => transport.invoke('integration:search-doctrine', query),
      notionStatus: () => transport.invoke('integration:notion-status'),
      notionDiscover: () => transport.invoke('integration:notion-discover'),
      notionPush: (databaseId, dataSourceId) => transport.invoke('integration:notion-push', databaseId, dataSourceId),
      notionReview: (databaseId, dataSourceId) => transport.invoke('integration:notion-review', databaseId, dataSourceId),
      notionApply: (reviewId) => transport.invoke('integration:notion-apply', reviewId)
    },
    data: {
      backup: () => transport.invoke('data:backup'),
      restore: () => transport.invoke('data:restore'),
      exportJson: () => transport.invoke('data:export'),
      resetTrackedStats: () => transport.invoke('data:reset-tracked-stats'),
      compact: () => transport.invoke('data:compact')
    }
  }
}

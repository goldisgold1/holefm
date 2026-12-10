import { copyFileSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { basename } from 'node:path'
import type {
  HudSeasonInput,
  AppEntity,
  MorningRoutineItem,
  BrowserViewBounds,
  BrowserViewState,
  CoachRequest,
  Dashboard,
  EntityRecord,
  FormulaNode,
  HabitDefinition,
  GoogleCalendarTaskCreateInput,
  GoogleCalendarTaskPriority,
  GoogleCalendarHudState,
  HudContentSize,
  HudMetricMutation,
  HudMode,
  HudPreferences,
  HudResistanceContinueInput,
  HudResistanceDefeatInput,
  HudResistanceFeltInput,
  HudWindowFitResult,
  MealEstimateRequest,
  MetricObservation,
  PresetPack,
  QuickCaptureKind,
  RobotState,
  SavedView,
  WorkspaceDatabase,
  WorkspacePage,
  PageBlock,
  WorkflowTemplate,
  FocusStartOptions,
  FocusCompletionResult,
  TimeTrackingRange,
  TimeLabelInput,
  TimePlanInput,
  TimeEntryInput,
  TimeEntryUpdateInput,
  TimeTrackingSettings,
  ActivityRuleInput,
  UniversalGodModeStartInput,
  UniversalGodModeExitChallenge,
  LevelingSettingsPatch,
  OutcomeGoalCompletionInput,
  RewardCatalogItem,
  RewardClaimInput,
  AccountingAccountInput,
  AccountingBudgetInput,
  AccountingBudgetGoalInput,
  AccountingBudgetFundingInput,
  AccountingBudgetBucketTransferInput,
  AccountingCategoryInput,
  AccountingMetricMapping,
  AccountingTransactionInput,
  AccountingWeeklyCloseInput,
  SleepLogInput
} from '../shared/contracts.js'
import type { AppDatabase } from './database.js'
import { EXECUTION_WEEK_ANCHOR_SETTING } from '../shared/dates.js'
import type { BrowserManager } from './browser-manager.js'
import { estimateMeal, extractPdfText, runCoach } from './integrations.js'
import { NotionIntegration } from './notion.js'
import { defaultPreset } from '../shared/default-preset.js'
import { localDateKey } from '../shared/dates.js'
import { PLANNING_YEAR_START_DATE_SETTING, validPlanningDate } from '../shared/planning-period.js'
import type { HudService } from './hud-service.js'
import { markTextsSeen, setActiveJob } from './game-state.js'
import type { AccountingService } from './accounting-service.js'
import type { AccountingSyncService } from './accounting-sync.js'
import type { SoundtrackService } from './soundtrack-service.js'
import type { CompanyService } from './company-service.js'
import type { CompanyDatabaseId } from '../shared/company.js'
import { PlanningService, type PlannerCalendar } from './planning-service.js'
import { decryptSecret, type IpcPlatform } from './ipc-host.js'

type GoogleCalendarController = PlannerCalendar & {
  state: () => Promise<GoogleCalendarHudState>
  importCredentials: (input: unknown) => Promise<GoogleCalendarHudState>
  connect: () => Promise<GoogleCalendarHudState>
  setSelectedCalendarIds: (ids: string[]) => Promise<GoogleCalendarHudState>
  setEventDone: (calendarId: string, eventId: string, done: boolean) => Promise<GoogleCalendarHudState>
  setEventPriority: (calendarId: string, eventId: string, priority: GoogleCalendarTaskPriority) => Promise<GoogleCalendarHudState>
  createPriorityTask: (input: GoogleCalendarTaskCreateInput) => Promise<GoogleCalendarHudState>
  refresh: () => Promise<GoogleCalendarHudState>
  disconnect: () => Promise<GoogleCalendarHudState>
}

// The method sets the handlers call. The desktop passes the full services; the
// server passes organization-backed or browser-less implementations.
export type BrowserController = Pick<BrowserManager, 'show' | 'hide' | 'setLayout' | 'setBounds' | 'navigate' | 'back' | 'forward'
  | 'reload' | 'setZoom' | 'setAttackMode' | 'showEmbed' | 'hideEmbed' | 'setEmbedBounds' | 'getEmbedBounds' | 'getEmbedUrl'
  | 'reloadEmbed' | 'navigateEmbed' | 'setEmbedZoom'>
export type AccountingSyncController = Pick<AccountingSyncService, 'openWindow' | 'status' | 'stop' | 'syncNow'
  | 'createPairingCode' | 'joinPairing' | 'revoke'>
export type CompanyController = Pick<CompanyService, 'status' | 'members' | 'renameMember' | 'conflicts' | 'resolveConflict'
  | 'createPairingCode' | 'joinPairing' | 'revoke' | 'openLive' | 'sharePreview' | 'share' | 'unshare'>

export function registerIpc(
  platform: IpcPlatform,
  database: AppDatabase,
  browser: BrowserController,
  hud?: {
    show: () => void
    hide: (senderId: number) => void
    showMap: () => void
    hideMap: () => void
    toggleClickThrough: () => boolean
    setPreferences: (preferences: Pick<HudPreferences, 'mode' | 'windowScale'>) => void
    fitContent: (senderId: number, size: HudContentSize) => HudWindowFitResult
    changed: () => void
  },
  hudService?: HudService,
  googleCalendar?: GoogleCalendarController,
  accounting?: AccountingService,
  accountingSync?: AccountingSyncController,
  soundtrack?: SoundtrackService,
  company?: CompanyController
): PlanningService {
  const decrypt = (key: string): string | undefined => decryptSecret(platform.secrets, database.getSecret(key))
  const notifyPlannerViews = (): void => platform.broadcast('planning:changed')
  const planning = new PlanningService(database, googleCalendar, () => {
    notifyPlannerViews()
    hud?.changed()
  })
  if (company) {
    platform.handle('company:status', () => company.status())
    platform.handle('company:members', () => company.members())
    platform.handle('company:rename-member', (_event, deviceId: string, name: string) => company.renameMember(deviceId, name))
    platform.handle('company:conflicts', () => company.conflicts())
    platform.handle('company:resolve-conflict', (_event, id: string, choice: 'local' | 'incoming') => company.resolveConflict(id, choice))
    platform.handle('company:pair-create', () => company.createPairingCode())
    platform.handle('company:pair-join', (_event, code: string) => company.joinPairing(code))
    platform.handle('company:pair-revoke', () => company.revoke())
    platform.handle('company:sync-open', () => company.openLive())
    platform.handle('company:sync-stop', () => company.status())
    platform.handle('company:share-preview', (_event, databaseId: CompanyDatabaseId, id: string) => company.sharePreview(databaseId, id))
    platform.handle('company:share', (_event, databaseId: CompanyDatabaseId, id: string) => company.share(databaseId, id))
    platform.handle('company:unshare', (_event, databaseId: CompanyDatabaseId, id: string) => company.unshare(databaseId, id))
  }
  const godModeIsRunning = (): boolean => {
    return database.isGodModeEnforced()
  }
  const assertGodModeAllowsGenericMutation = (entity: AppEntity, record?: EntityRecord, id?: string): void => {
    if (!godModeIsRunning()) return
    const protectedEntity = ['focusSessions', 'focusSegments', 'activitySegments', 'activityRules'].includes(entity)
    const workspaceRecordId = id ?? record?.id
    const existingWorkspaceRecord = entity === 'workspaceRecords' && workspaceRecordId
      ? database.get('workspaceRecords', workspaceRecordId)
      : undefined
    const protectedTimeLabel = entity === 'workspaceRecords' && (
      record?.databaseId === 'db_time_labels' || existingWorkspaceRecord?.databaseId === 'db_time_labels'
    )
    const protectedLabelDatabase = entity === 'workspaceDatabases' && (record?.id === 'db_time_labels' || id === 'db_time_labels')
    if (protectedEntity || protectedTimeLabel || protectedLabelDatabase) {
      throw new Error('GOD MODE cannot mutate focus enforcement state. Stop or complete the session first.')
    }
  }
  const assertGodModeAllowsRestore = (): void => {
    if (godModeIsRunning()) throw new Error('GOD MODE cannot restore a backup. Stop or complete the session first.')
  }

  platform.handle('app:bootstrap', () => database.bootstrap(platform.version))
  if (accounting && accountingSync) {
    const accountingChanged = <T>(value: T): T => {
      accounting.refreshCompanyMetrics()
      accounting.invalidateMotivation()
      hudService?.invalidate()
      hud?.changed()
      return value
    }
    const accountingChangedAsync = async <T>(work: () => Promise<T>): Promise<T> => accountingChanged(await work())
    platform.handle('accounting:dashboard', (_event, bookId?: string, month?: string) => accounting.dashboard(bookId, month))
    platform.handle('accounting:motivation', () => accounting.motivationSummary())
    platform.handle('accounting:post', (_event, input: AccountingTransactionInput) => accountingChanged(accounting.post(input)))
    platform.handle('accounting:post-draft', (_event, id: string) => accountingChanged(accounting.postDraft(id)))
    platform.handle('accounting:reverse', (_event, id: string, reason: string) => accountingChanged(accounting.reverse(id, reason)))
    platform.handle('accounting:delete-entry', (_event, id: string) => accountingChanged(accounting.deleteEntry(id)))
    platform.handle('accounting:latest-usd-vnd', (_event, refresh?: boolean) => accounting.latestUsdVnd(Boolean(refresh)))
    platform.handle('accounting:save-account', (_event, input: AccountingAccountInput) => accounting.saveAccount(input))
    platform.handle('accounting:archive-account', (_event, id: string) => accountingChanged(accounting.archiveAccount(id)))
    platform.handle('accounting:save-category', (_event, input: AccountingCategoryInput) => accounting.saveCategory(input))
    platform.handle('accounting:archive-category', (_event, id: string) => accounting.archiveCategory(id))
    platform.handle('accounting:save-budget', (_event, input: AccountingBudgetInput) => accounting.saveBudget(input))
    platform.handle('accounting:delete-budget', (_event, id: string) => accountingChanged(accounting.deleteBudget(id)))
    platform.handle('accounting:save-budget-goal', (_event, input: AccountingBudgetGoalInput) => accountingChanged(accounting.saveBudgetGoal(input)))
    platform.handle('accounting:archive-budget-goal', (_event, id: string) => accountingChanged(accounting.archiveBudgetGoal(id)))
    platform.handle('accounting:allocate-budget-goals', (_event, month: string) => accountingChanged(accounting.allocateBudgetGoals(month)))
    platform.handle('accounting:move-budget-goal-funds', (_event, input: AccountingBudgetBucketTransferInput) => accountingChanged(accounting.moveBudgetGoalFunds(input)))
    platform.handle('accounting:fund-budget-goal', (_event, input: AccountingBudgetFundingInput) => accountingChanged(accounting.fundBudgetGoal(input)))
    platform.handle('accounting:save-metric-mapping', (_event, input: AccountingMetricMapping) => accounting.saveMetricMapping(input))
    platform.handle('accounting:close-week', (_event, input: AccountingWeeklyCloseInput) => accounting.closeWeek(input))
    platform.handle('accounting:export-csv', (event, kind: 'transactions' | 'ledger' | 'balances' | 'budgets' | 'cashflow', bookId?: string) => event.saveFile(
      { title: `Export accounting ${kind}`, defaultPath: `accounting-${kind}-${localDateKey()}.csv`, filters: [{ name: 'CSV', extensions: ['csv'] }] },
      (filePath) => writeFileSync(filePath, accounting.csv(kind, bookId), 'utf8')
    ))
    platform.handle('accounting:export-json', (event) => event.saveFile(
      { title: 'Export Accounting', defaultPath: `accounting-export-${localDateKey()}.json`, filters: [{ name: 'JSON', extensions: ['json'] }] },
      (filePath) => writeFileSync(filePath, JSON.stringify(accounting.exportSnapshot(), null, 2), 'utf8')
    ))
    platform.handle('accounting:import-json', async (event) => {
      const [source] = await event.openFiles({ title: 'Import Accounting', filters: [{ name: 'JSON', extensions: ['json'] }] })
      if (!source) return false
      accounting.importSnapshot(JSON.parse(readFileSync(source, 'utf8')) as Record<string, unknown>)
      return accountingChanged(true)
    })
    platform.handle('accounting:sync-open', () => accountingChangedAsync(() => accountingSync.openWindow()))
    platform.handle('accounting:sync-status', () => accountingSync.status())
    platform.handle('accounting:sync-stop', () => accountingSync.stop())
    platform.handle('accounting:sync-now', () => accountingChangedAsync(() => accountingSync.syncNow()))
    platform.handle('accounting:pair-create', () => accountingSync.createPairingCode())
    platform.handle('accounting:pair-join', (_event, code: string) => accountingSync.joinPairing(code))
    platform.handle('accounting:pair-revoke', () => accountingSync.revoke())
    platform.handle('accounting:resolve-conflict', (_event, id: string, choice: 'local' | 'incoming') => accountingChanged(accounting.resolveConflict(id, choice)))
  }
  platform.handle('entity:list', (_event, entity: AppEntity) => database.list(entity))
  platform.handle('entity:upsert', (_event, entity: AppEntity, record: EntityRecord) => {
    if (['rewardEvents', 'rewardCatalog', 'characterStates', 'levelEpochs', 'weekGameResults', 'identityRepDebt'].includes(entity)) throw new Error('Use the progression API for progression data.')
    assertGodModeAllowsGenericMutation(entity, record)
    return database.upsert(entity, record)
  })
  platform.handle('entity:remove', (_event, entity: AppEntity, id: string) => {
    if (['rewardEvents', 'rewardCatalog', 'characterStates', 'levelEpochs', 'weekGameResults', 'identityRepDebt'].includes(entity)) throw new Error('Use the progression API for progression data.')
    assertGodModeAllowsGenericMutation(entity, undefined, id)
    return database.remove(entity, id)
  })
  platform.handle('data:reset-tracked-stats', () => database.resetTrackedStats())
  platform.handle('data:compact', () => database.compactDatabase())
  platform.handle('preset:export', () => database.exportPreset())
  platform.handle('preset:import', (_event, pack: PresetPack) => database.importPreset(pack))
  platform.handle('preset:reset', () => database.importPreset(defaultPreset))
  platform.handle('metric:log', (_event, observation: Omit<MetricObservation, 'createdAt' | 'updatedAt'>) => {
    const saved = database.logObservation(observation)
    hud?.changed()
    return saved
  })
  platform.handle('metric:floors', (_event, date?: string) => database.calculateFloors(date))
  platform.handle('metric:level', (_event, date?: string) => database.evaluateLevel(date))
  platform.handle(
    'metric:oscillation',
    (_event, metricId: string, rangeDays?: number, date?: string) =>
      database.analyzeMetricOscillation(metricId, rangeDays, date)
  )
  platform.handle('metric:floor-promotions', (_event, date?: string) => database.floorPromotionCandidates(date))
  platform.handle('metric:decide-floor-promotion', (_event, floorId: string, suggestedFloor: number, accept: boolean) => {
    const result = database.decideFloorPromotion(floorId, suggestedFloor, accept)
    hud?.changed()
    return result
  })
  platform.handle('workspace:get', () => database.workspaceBundle())
  platform.handle('planning:list', (_event, date?: string, syncCalendar?: boolean, view?: 'week' | 'month') => planning.list(date, syncCalendar === true, view === 'month' ? 'month' : 'week'))
  platform.handle('planning:week-tasks', (_event, date?: string) => planning.weekTasks(date))
  platform.handle('planning:save-task', (_event, record: EntityRecord) => planning.saveTask(record))
  platform.handle('planning:save-work-block', (_event, record: EntityRecord) => planning.saveWorkBlock(record))
  platform.handle('planning:archive-work-block', (_event, id: string) => planning.archiveWorkBlock(id))
  platform.handle('planning:batch-update-tasks', (_event, input: { ids: string[]; projectId?: string | null; date?: string }) => planning.batchUpdateTasks(input))
  platform.handle('planning:save-project', (_event, record: EntityRecord) => planning.saveProject(record))
  platform.handle('planning:reorder-company', (_event, databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => planning.reorderCompanyRecords(databaseId, groupKey, ids))
  platform.handle('planning:reorder', (_event, databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => planning.reorderRecords(databaseId, groupKey, ids))
  platform.handle('planning:archive-task', (_event, id: string, removeCalendar: boolean) => planning.archiveTask(id, removeCalendar))
  platform.handle('planning:archive-project', (_event, id: string) => planning.archiveProject(id))
  platform.handle('planning:resolve-conflict', (_event, id: string, choice: 'local' | 'calendar') => planning.resolveConflict(id, choice))
  platform.handle('workspace:save-database', (_event, definition: WorkspaceDatabase) =>
    database.saveWorkspaceDatabase(definition)
  )
  platform.handle('workspace:archive-database', (_event, id: string) =>
    database.archiveWorkspaceDatabase(id)
  )
  platform.handle('workspace:list-records', (_event, databaseId: string) =>
    database.listWorkspaceRecords(databaseId)
  )
  platform.handle('workspace:save-record', (_event, databaseId: string, record: EntityRecord) => {
    const saved = database.saveWorkspaceRecord(databaseId, record)
    if (['db_areas', 'db_goals', 'db_input_goals', 'db_metrics', 'db_projects', 'db_tasks', 'db_war_notes'].includes(databaseId)) notifyPlannerViews()
    if (['db_areas', 'db_goals', 'db_input_goals', 'db_metrics', 'db_floors', 'db_identity_votes', 'db_drive_vacuum', 'db_resistance'].includes(databaseId)) hud?.changed()
    return saved
  })
  platform.handle('workspace:archive-record', (_event, databaseId: string, id: string) => {
    database.archiveWorkspaceRecord(databaseId, id)
    if (['db_areas', 'db_goals', 'db_input_goals', 'db_metrics', 'db_projects', 'db_tasks', 'db_war_notes'].includes(databaseId)) notifyPlannerViews()
    if (['db_areas', 'db_goals', 'db_input_goals', 'db_metrics', 'db_floors', 'db_identity_votes', 'db_drive_vacuum', 'db_resistance'].includes(databaseId)) hud?.changed()
  })
  platform.handle('workspace:save-view', (_event, view: SavedView) =>
    database.saveWorkspaceView(view)
  )
  platform.handle('workspace:save-dashboard', (_event, dashboard: Dashboard) =>
    database.saveWorkspaceDashboard(dashboard)
  )
  platform.handle('workspace:install-template', (_event, templateId: string) =>
    database.installWorkspaceTemplate(templateId)
  )
  platform.handle('workspace:list-pages', () => database.listWorkspacePages())
  platform.handle('workspace:save-page', (_event, page: WorkspacePage) => database.saveWorkspacePage(page))
  platform.handle('workspace:archive-page', (_event, id: string) => database.archiveWorkspacePage(id))
  platform.handle('workspace:duplicate-page', (_event, id: string) => database.duplicateWorkspacePage(id))
  platform.handle('workspace:list-trash', () => database.listTrash())
  platform.handle('workspace:restore-trash', (_event, id: string) => {
    database.restoreTrash(id)
    hud?.changed()
  })
  platform.handle('workspace:list-blocks', (_event, pageId: string) => database.listPageBlocks(pageId))
  platform.handle('workspace:save-block', (_event, block: PageBlock) => database.savePageBlock(block))
  platform.handle('workspace:archive-block', (_event, id: string) => database.archivePageBlock(id))
  platform.handle('workspace:list-revisions', (_event, entityType?: string, entityId?: string) => database.listRevisions(entityType, entityId))
  platform.handle('workspace:restore-revision', (_event, id: string) => database.restoreRevision(id))
  platform.handle('workspace:calendar-items', (_event, from: string, to: string) => database.calendarItems(from, to))
  platform.handle('workspace:reschedule', (_event, databaseId: string, recordId: string, start: string, end?: string) => database.rescheduleRecord(databaseId, recordId, start, end))
  platform.handle('workspace:get-workflow', (_event, date?: string) => database.getWorkflowRun(date))
  platform.handle('workspace:save-workflow-template', (_event, template: WorkflowTemplate) => database.saveWorkflowTemplate(template))
  platform.handle('workspace:update-workflow-step', (_event, runId: string, stepId: string, changes: Record<string, unknown>) => database.updateWorkflowStep(runId, stepId, changes))
  platform.handle('habit:list', () => database.list('habits'))
  platform.handle('habit:save', (_event, habit: HabitDefinition) => database.saveHabit(habit))
  platform.handle('habit:log', (_event, habitId: string, date: string, value: number | boolean, skipped?: boolean) => {
    const saved = database.logHabit(habitId, date, value, skipped)
    hud?.changed()
    return saved
  })
  platform.handle('formula:evaluate', (_event, ast: FormulaNode, context: Record<string, unknown>) =>
    database.evaluateWorkspaceFormula(ast, context)
  )
  platform.handle(
    'automation:run',
    (_event, triggerType: string, payload: Record<string, unknown>, dryRun?: boolean) =>
      database.runAutomations(triggerType, payload, dryRun)
  )
  platform.handle('execution:robot', (_event, date?: string) => database.getRobotState(date))
  platform.handle('execution:command-center', (_event, date?: string) =>
    database.getCommandCenterSummary(date)
  )
  platform.handle('execution:guide', (_event, date?: string) =>
    database.getGuideSummary(date)
  )
  platform.handle(
    'execution:quick-capture',
    (_event, kind: QuickCaptureKind, payload: Record<string, unknown>) => {
      const captured = database.quickCapture(kind, payload)
      if (kind === 'resistance') hud?.changed()
      return captured
    }
  )
  platform.handle('execution:advance', (_event, state: RobotState, date?: string) =>
    database.advanceRobot(state, date)
  )
  platform.handle('execution:missions', () => database.generateMissions())
  platform.handle('execution:close-day', (_event, date?: string) => database.closeDay(date))
  platform.handle('execution:weekly', (_event, weekStart: string) => database.runWeeklyReview(weekStart))
  platform.handle('execution:gamification', (_event, date?: string) => database.getGamificationSummary(date))
  platform.handle('progression:summary', () => database.getProgressionSummary(accounting?.motivationSummary()))
  platform.handle('areas:overview', (_event, date?: string) => database.getAreaOverview(date))
  platform.handle('sleep:overview', (_event, date?: string) => database.getSleepOverview(date))
  platform.handle('sleep:save', (_event, input: SleepLogInput) => {
    const result = database.saveSleepLog(input)
    hud?.changed()
    return result
  })
  platform.handle('sleep:remove', (_event, id: string) => {
    const result = database.removeSleepLog(id)
    hud?.changed()
    return result
  })
  platform.handle('morning:overview', (_event, date?: string) => database.getMorningRoutine(date))
  platform.handle('morning:save', (_event, item: MorningRoutineItem) => {
    const result = database.saveMorningRoutineItem(item)
    hud?.changed()
    return result
  })
  platform.handle('morning:remove', (_event, id: string) => {
    database.removeMorningRoutineItem(id)
    hud?.changed()
  })
  platform.handle('morning:check', (_event, input: { itemId: string; date: string; completed: boolean }) => {
    const result = database.setMorningRoutineCheck(input)
    hud?.changed()
    return result
  })
  platform.handle('morning:resistance', (_event, input: { itemId: string; date: string; thought: string }) => {
    const result = database.feelMorningRoutineResistance(input)
    hud?.changed()
    return result
  })
  platform.handle('progression:settings', () => database.getProgressionSettings())
  platform.handle('progression:update-settings', (_event, patch: LevelingSettingsPatch) => {
    const settings = database.updateProgressionSettings(patch)
    hud?.changed()
    return settings
  })
  platform.handle('progression:list-rewards', () => database.listProgressionRewards())
  platform.handle('progression:save-reward', (_event, reward: Partial<RewardCatalogItem> & Pick<RewardCatalogItem, 'id' | 'title' | 'costCoins'>) => {
    const saved = database.saveProgressionReward(reward)
    hud?.changed()
    return saved
  })
  platform.handle('progression:delete-reward', (_event, id: string) => {
    database.deleteProgressionReward(id)
    hud?.changed()
  })
  platform.handle('progression:claim-reward', (_event, input: RewardClaimInput) => {
    const result = database.claimProgressionReward(input, accounting?.motivationSummary(true))
    hud?.changed()
    return result
  })
  platform.handle('progression:confirm-safe-consequence', (_event, input: { mutationId: string }) => {
    const result = database.confirmSafeConsequence(input)
    hud?.changed()
    return result
  })
  platform.handle('progression:recalculate', (_event, input: { apply: boolean }) => {
    const result = database.recalculateProgression(input)
    if (input.apply) hud?.changed()
    return result
  })
  platform.handle('progression:reset', (_event, input: { mutationId: string }) => {
    const result = database.resetProgression(input)
    hud?.changed()
    return result
  })
  platform.handle('progression:reset-latest-penalty', (_event, input: { mutationId: string }) => {
    const result = database.resetLatestPenalty(input)
    hud?.changed()
    return result
  })
  platform.handle('progression:complete-outcome-goal', (_event, input: OutcomeGoalCompletionInput) => {
    const result = database.completeOutcomeGoal(input)
    hud?.changed()
    return result
  })
  platform.handle('performance:overview', (_event, date?: string) => database.getPerformanceOverview(date))
  platform.handle('performance:end-week', (_event, date?: string) => { const overview = database.endPerformanceWeek(date); hud?.changed(); return overview })
  platform.handle('performance:delete-week', (_event, id: string) => database.deletePerformanceWeek(id))
  platform.handle('focus:state', (_event, date?: string) => database.getFocusState(date))
  platform.handle('focus:start', (_event, input?: string | FocusStartOptions, targetMinutes?: number, mode?: 'focus' | 'production') => { const state = typeof input === 'object' && input !== null ? database.startFocusSession(input) : database.startFocusSession(input, targetMinutes, mode); notifyPlannerViews(); hud?.changed(); return state })
  platform.handle('focus:pause', (_event, reason?: string, excludedSeconds?: number) => { const state = database.pauseFocusSession(reason, excludedSeconds); hud?.changed(); return state })
  platform.handle('focus:resume', () => { const state = database.resumeFocusSession(); hud?.changed(); return state })
  platform.handle('focus:extend', (_event, minutes: number) => { const state = database.extendFocusSession(minutes); hud?.changed(); return state })
  platform.handle('focus:assign-task', (_event, taskId?: string) => { const state = database.assignFocusSessionTask(taskId); notifyPlannerViews(); hud?.changed(); return state })
  platform.handle('focus:assign-priority-task', (_event, priorityTaskKey?: string, priorityTaskTitle?: string) => { const state = database.assignFocusSessionPriorityTask(priorityTaskKey, priorityTaskTitle); hud?.changed(); return state })
  platform.handle('focus:assign-label', (_event, labelId?: string) => { const state = database.assignFocusSessionLabel(labelId); hud?.changed(); return state })
  platform.handle('focus:stop', async (_event, complete?: boolean) => {
    const taskId = database.getFocusState().active?.taskId
    const state = database.stopFocusSession(complete)
    if (complete && taskId) await planning.completeFromFocus(String(taskId))
    if (taskId) notifyPlannerViews()
    hud?.changed()
    return state
  })
  platform.handle('focus:complete-review', (_event, sessionId: string, results: FocusCompletionResult[]) => { const state = database.completeFocusReview(sessionId, results); hud?.changed(); return state })
  platform.handle('focus:log-output', (_event, metricId: string, value: number) => { const state = database.logFocusOutput(metricId, value); hud?.changed(); return state })
  platform.handle('focus:hud-show', () => hud?.show())
  platform.handle('focus:hud-hide', (event) => hud?.hide(event.senderId))
  platform.handle('focus:map-show', () => hud?.showMap())
  platform.handle('focus:map-hide', () => hud?.hideMap())
  platform.handle('focus:hud-click-through', (event) => {
    const enabled = hud?.toggleClickThrough() ?? false
    event.send('focus:click-through', enabled)
    return enabled
  })
  platform.handle('time-tracking:dashboard', (_event, input?: string | TimeTrackingRange) => database.getTimeTrackingDashboard(input))
  platform.handle('time-tracking:report', (_event, range: TimeTrackingRange) => database.getTimeTrackingReport(range))
  platform.handle('time-tracking:save-label', (_event, input: TimeLabelInput) => database.saveTimeLabel(input))
  platform.handle('time-tracking:archive-label', (_event, id: string) => database.archiveTimeLabel(id))
  platform.handle('time-tracking:save-plan', (_event, input: TimePlanInput) => database.saveTimePlan(input))
  platform.handle('time-tracking:archive-plan', (_event, id: string) => database.archiveTimePlan(id))
  platform.handle('time-tracking:save-manual-entry', (_event, input: TimeEntryInput) => { const entry = database.saveManualTimeEntry(input); hud?.changed(); return entry })
  platform.handle('time-tracking:update-entry', (_event, input: TimeEntryUpdateInput) => { const entry = database.updateTimeEntry(input); hud?.changed(); return entry })
  platform.handle('time-tracking:entry-activity', (_event, id: string) => database.getTimeEntryActivity(id))
  platform.handle('time-tracking:delete-entry', (_event, id: string) => { database.deleteTimeEntry(id); hud?.changed() })
  platform.handle('time-tracking:delete-manual-entry', (_event, id: string) => { database.deleteTimeEntry(id, true); hud?.changed() })
  platform.handle('time-tracking:get-settings', () => database.getTimeTrackingSettings())
  platform.handle('time-tracking:set-settings', (_event, patch: Partial<TimeTrackingSettings>) => {
    const settings = database.setTimeTrackingSettings(patch)
    hud?.changed()
    return settings
  })
  platform.handle('time-tracking:get-universal-god-mode', () => database.getUniversalGodMode())
  platform.handle('time-tracking:start-universal-god-mode', (_event, input: UniversalGodModeStartInput) => {
    const state = database.startUniversalGodMode(input.target, undefined, input.exitPassword)
    hud?.changed()
    return state
  })
  platform.handle('time-tracking:end-universal-god-mode', (_event, challenge: UniversalGodModeExitChallenge) => {
    const state = database.endUniversalGodMode(challenge)
    hud?.changed()
    return state
  })
  platform.handle('time-tracking:get-launch-on-startup', () => {
    const stored = database.getSetting('launch_on_startup')
    if (stored !== undefined) return stored !== '0'
    return process.platform === 'win32'
  })
  platform.handle('time-tracking:set-launch-on-startup', (_event, enabled: boolean) => {
    const next = enabled === true
    database.setSetting('launch_on_startup', next ? '1' : '0')
    platform.setLaunchOnStartup(next)
    return next
  })
  platform.handle('time-tracking:save-rule', (_event, input: ActivityRuleInput) => database.saveActivityRule(input))
  platform.handle('time-tracking:archive-rule', (_event, id: string) => database.archiveActivityRule(id))
  platform.handle('hud:snapshot', () => hudService?.getSnapshot())
  // Empire HUD: the Jobs tab's Start, texts opened, the cut goal. Replies need hole.fm, so the Self server handles hud:game-reply.
  platform.handle('hud:game-start', (_event, jobId: string | null) => { setActiveJob(database, typeof jobId === 'string' ? jobId : null); hud?.changed(); return hudService?.getSnapshot() })
  platform.handle('hud:game-seen', (_event, ids: string[]) => { markTextsSeen(database, Array.isArray(ids) ? ids.map(String).slice(0, 100) : []); hud?.changed(); return hudService?.getSnapshot() })
  platform.handle('hud:set-season', (_event, input: HudSeasonInput) => { database.setSeason(input); hud?.changed(); return hudService?.getSnapshot() })
  platform.handle('hud:end-season', () => { database.endSeason(); hud?.changed(); return hudService?.getSnapshot() })
  platform.handle('hud:game-reply', () => { throw new Error('Replies to bot texts go through the Self server.') })
  platform.handle('hud:set-mode', (_event, mode: HudMode) => {
    if (mode !== 'timer' && mode !== 'compact' && mode !== 'goals' && mode !== 'kpis' && mode !== 'expanded') throw new Error('Invalid HUD mode.')
    const snapshot = hudService?.setPreferences({ mode })
    if (snapshot) hud?.setPreferences(snapshot.preferences)
    hud?.changed()
    return snapshot
  })
  platform.handle('hud:fit-content', (event, size: HudContentSize) => hud?.fitContent(event.senderId, size) ?? {
    applied: false,
    mode: 'compact'
  } satisfies HudWindowFitResult)
  platform.handle('hud:set-preferences', async (_event, patch: Partial<HudPreferences>) => {
    let snapshot = hudService?.setPreferences(patch)
    if (snapshot && (patch.mode !== undefined || patch.windowScale !== undefined)) hud?.setPreferences(snapshot.preferences)
    if (snapshot && googleCalendar && (patch.dayStartTime !== undefined || patch.dayEndTime !== undefined)) {
      await googleCalendar.state()
      snapshot = hudService?.getSnapshot()
      void googleCalendar.refresh().catch(() => undefined)
    }
    hud?.changed()
    return snapshot
  })
  platform.handle('hud:set-metric', (_event, input: HudMetricMutation) => {
    const snapshot = hudService?.setMetric(input)
    hud?.changed()
    return snapshot
  })
  platform.handle('hud:defeat-resistance', (_event, input: HudResistanceDefeatInput) => {
    if (!hudService) throw new Error('The Focus HUD service is unavailable.')
    const snapshot = hudService.defeatResistance(input)
    hud?.changed()
    return snapshot
  })
  platform.handle('hud:feel-resistance', (_event, input: HudResistanceFeltInput) => {
    if (!hudService) throw new Error('The Focus HUD service is unavailable.')
    const result = hudService.feelResistance(input)
    hud?.changed()
    return result
  })
  platform.handle('hud:continue-resistance', (_event, input: HudResistanceContinueInput) => {
    if (!hudService) throw new Error('The Focus HUD service is unavailable.')
    const snapshot = hudService.continueResistance(input)
    hud?.changed()
    return snapshot
  })
  platform.handle('hud:fail-resistance', (_event, input: HudResistanceContinueInput) => {
    if (!hudService) throw new Error('The Focus HUD service is unavailable.')
    const snapshot = hudService.failResistance(input)
    hud?.changed()
    return snapshot
  })
  platform.handle('google-calendar:import-credentials', async (event) => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (!platform.secrets.isAvailable()) throw new Error('OS credential encryption is unavailable.')
    const [credentialsPath] = await event.openFiles({
      title: 'Import Google Desktop OAuth credentials',
      filters: [{ name: 'Google credentials', extensions: ['json'] }]
    })
    if (!credentialsPath) return googleCalendar.state()
    let input: unknown
    try {
      const file = statSync(credentialsPath)
      if (!file.isFile() || file.size > 64 * 1024) throw new Error('invalid-credentials-file')
      input = JSON.parse(readFileSync(credentialsPath, 'utf8')) as unknown
    } catch {
      throw new Error('The selected Google credentials file is invalid or too large.')
    }
    const state = await googleCalendar.importCredentials(input)
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:connect', async () => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (!platform.secrets.isAvailable()) throw new Error('OS credential encryption is unavailable.')
    const state = await googleCalendar.connect()
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:set-selected-calendars', async (_event, ids: unknown) => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (!Array.isArray(ids) || ids.some((id) => typeof id !== 'string')) throw new Error('Invalid Google calendar selection.')
    const state = await googleCalendar.setSelectedCalendarIds(ids)
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:set-event-done', async (_event, calendarId: unknown, eventId: unknown, done: unknown, priority: unknown) => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (typeof calendarId !== 'string' || typeof eventId !== 'string' || typeof done !== 'boolean' || !['mit', 'secondary', 'delegate'].includes(String(priority))) throw new Error('Invalid calendar task update.')
    const state = await googleCalendar.setEventDone(calendarId, eventId, done)
    const task = await planning.reconcileCalendarCompletion(calendarId, eventId, done)
    if (!task) database.setCalendarTaskCompletionReward({
      calendarId, eventId,
      done, date: localDateKey(), priority: priority as GoogleCalendarTaskPriority,
    })
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:set-event-priority', async (_event, calendarId: unknown, eventId: unknown, priority: unknown) => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (typeof calendarId !== 'string' || typeof eventId !== 'string' || !['mit', 'secondary', 'delegate'].includes(String(priority))) throw new Error('Invalid calendar task priority.')
    const state = await googleCalendar.setEventPriority(calendarId, eventId, priority as GoogleCalendarTaskPriority)
    const task = database.listWorkspaceRecords('db_tasks').find((candidate) => candidate.calendarId === calendarId && candidate.calendarEventKey === eventId)
    if (task) {
      const base = task.calendarBase && typeof task.calendarBase === 'object' ? task.calendarBase as Record<string, unknown> : {}
      const updated = state.priorities?.find((candidate) => candidate.id === eventId)
      database.saveWorkspaceRecord('db_tasks', { ...task, priority, calendarBase: { ...base, priority }, calendarEtag: updated?.etag ?? task.calendarEtag, calendarSyncStatus: 'synced' })
      notifyPlannerViews()
    }
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:create-priority-task', async (_event, input: unknown) => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    if (!input || typeof input !== 'object') throw new Error('Invalid calendar task.')
    const candidate = input as Partial<GoogleCalendarTaskCreateInput>
    if (typeof candidate.title !== 'string' || !['mit', 'secondary', 'delegate'].includes(String(candidate.priority))) throw new Error('Invalid calendar task.')
    const state = await googleCalendar.createPriorityTask({ title: candidate.title, priority: candidate.priority as GoogleCalendarTaskPriority })
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:refresh', async () => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    const state = await googleCalendar.refresh()
    hud?.changed()
    return state
  })
  platform.handle('google-calendar:disconnect', async () => {
    if (!googleCalendar) throw new Error('Google Calendar is unavailable.')
    const state = await googleCalendar.disconnect()
    hud?.changed()
    return state
  })
  platform.handle('settings:get', () => database.getSettings())
  platform.handle('settings:set', (_event, key: string, value: string) => {
    if (key === 'calendar_task_import_from_v1' && !validPlanningDate(value)) throw new Error('Choose a valid Calendar import start date.')
    if (key === EXECUTION_WEEK_ANCHOR_SETTING) database.setExecutionWeekAnchor(value)
    else database.setSetting(key, value)
    if (key === EXECUTION_WEEK_ANCHOR_SETTING) hud?.changed()
    if (key === PLANNING_YEAR_START_DATE_SETTING || key === 'planning_year_start_month_v1'
      || key === 'calendar_task_import_from_v1' || key === EXECUTION_WEEK_ANCHOR_SETTING) notifyPlannerViews()
  })
  platform.handle(
    'settings:set-secret',
    (_event, key: 'openai_api_key' | 'notion_api_key', value: string) => {
      if (!platform.secrets.isAvailable()) throw new Error('OS credential encryption is unavailable.')
      database.saveSecret(key, platform.secrets.encrypt(value))
    }
  )
  if (soundtrack) {
    platform.handle('soundtrack:state', () => soundtrack.state())
    platform.handle('soundtrack:import', async (event) => {
      const filePaths = await event.openFiles({
        title: 'Add work soundtracks',
        multiple: true,
        filters: [{ name: 'MP3 audio', extensions: ['mp3'] }]
      })
      return filePaths.length ? soundtrack.importFiles(filePaths) : soundtrack.state()
    })
    platform.handle('soundtrack:remove', (_event, trackId: string) => soundtrack.remove(trackId))
    platform.handle('soundtrack:select', (_event, trackId: string, play?: boolean) => soundtrack.select(trackId, play !== false))
    platform.handle('soundtrack:set-playing', (_event, playing: boolean) => soundtrack.setPlaying(Boolean(playing)))
    platform.handle('soundtrack:set-volume', (_event, volume: number) => soundtrack.setVolume(volume))
    platform.handle('soundtrack:next', () => soundtrack.next())
    platform.handle('soundtrack:previous', () => soundtrack.previous())
  }
  platform.handle('settings:has-secret', (_event, key: string) => Boolean(database.getSecret(key)))

  platform.handle('browser:show', (_event, tabId: string) => browser.show(tabId))
  platform.handle('browser:hide', () => browser.hide())
  platform.handle('browser:layout', (_event, insets: { top?: number; left?: number; right?: number; bottom?: number }) =>
    browser.setLayout(insets)
  )
  platform.handle('browser:bounds', (_event, bounds: BrowserViewBounds) => browser.setBounds(bounds))
  platform.handle('browser:navigate', (_event, url: string) => browser.navigate(url))
  platform.handle('browser:back', (): BrowserViewState => browser.back())
  platform.handle('browser:forward', (): BrowserViewState => browser.forward())
  platform.handle('browser:reload', (): BrowserViewState => browser.reload())
  platform.handle('browser:zoom', (_event, factor: number): BrowserViewState => browser.setZoom(factor))
  platform.handle('browser:attack', (_event, enabled: boolean): BrowserViewState =>
    browser.setAttackMode(enabled)
  )
  platform.handle('embed:show', (_event, id: string, url: string, bounds: BrowserViewBounds, persistent?: boolean) => browser.showEmbed(id, url, bounds, persistent))
  platform.handle('embed:hide', (_event, id: string) => browser.hideEmbed(id))
  platform.handle('embed:bounds', (_event, id: string, bounds: BrowserViewBounds) => browser.setEmbedBounds(id, bounds))
  platform.handle('embed:get-bounds', (_event, id: string) => browser.getEmbedBounds(id))
  platform.handle('embed:get-url', (_event, id: string) => browser.getEmbedUrl(id))
  platform.handle('embed:reload', (_event, id: string) => browser.reloadEmbed(id))
  platform.handle('embed:navigate', (_event, id: string, url: string) => browser.navigateEmbed(id, url))
  platform.handle('embed:zoom', (_event, id: string, factor: number) => browser.setEmbedZoom(id, factor))

  platform.handle('integration:coach', (_event, request: CoachRequest) =>
    runCoach(database, request, decrypt('openai_api_key'))
  )
  platform.handle('integration:estimate-meal', (_event, request: MealEstimateRequest) =>
    estimateMeal(database, request, decrypt('openai_api_key'))
  )
  platform.handle('app:zoom:get', (event) => event.getZoomFactor())
  platform.handle('app:zoom:set', (event, factor: number) => {
    const normalized = Number.isFinite(factor) && factor >= 0.75 && factor <= 1.5 ? Math.round(factor * 100) / 100 : 1
    event.setZoomFactor(normalized)
    database.setSetting('ui_zoom', String(normalized))
    return normalized
  })
  platform.handle('integration:import-pdf', async (event) => {
    const [path] = await event.openFiles({
      title: 'Import doctrine PDF',
      filters: [{ name: 'PDF documents', extensions: ['pdf'] }]
    })
    if (!path) return { imported: 0 }
    const extracted = await extractPdfText(path)
    const id = `doctrine_import_${Date.now()}`
    const content = extracted.pages.join('\n\n')
    database.upsert('doctrineDocs', {
      id,
      title: extracted.title || basename(path, '.pdf'),
      sourceFileName: basename(path),
      category: 'user_import',
      summary: content.slice(0, 320),
      content,
      pages: extracted.pages.length
    })
    database.indexDoctrine(id, extracted.title || basename(path, '.pdf'), content)
    return { imported: extracted.pages.length, title: extracted.title || basename(path, '.pdf') }
  })
  platform.handle('integration:search-doctrine', (_event, query: string) => database.doctrineSearch(query))
  const notion = (): NotionIntegration => {
    const token = decrypt('notion_api_key')
    if (!token) throw new Error('Add a Notion internal integration token in Settings first.')
    return new NotionIntegration(database, token)
  }
  platform.handle('integration:notion-status', () => notion().status())
  platform.handle('integration:notion-discover', () => notion().discover())
  platform.handle('integration:notion-push', (_event, databaseId: string, dataSourceId: string) => notion().push(databaseId, dataSourceId))
  platform.handle('integration:notion-review', (_event, databaseId: string, dataSourceId: string) => notion().review(databaseId, dataSourceId))
  platform.handle('integration:notion-apply', (_event, reviewId: string) => notion().apply(reviewId))
  platform.handle('data:backup', (event) => event.saveFile(
    { title: 'Back up TranscendenceOS', defaultPath: `transcendence-os-${localDateKey()}.sqlite` },
    (filePath) => database.backup(filePath)
  ))
  platform.handle('data:restore', async (event) => {
    assertGodModeAllowsRestore()
    const [source] = await event.openFiles({
      title: 'Restore TranscendenceOS backup',
      filters: [{ name: 'SQLite backup', extensions: ['sqlite', 'db'] }]
    })
    if (!source) return false
    assertGodModeAllowsRestore()
    accountingSync?.stop()
    accounting?.close()
    database.close()
    copyFileSync(source, database.path)
    platform.restart()
    return true
  })
  platform.handle('data:export', (event) => event.saveFile(
    { title: 'Export TranscendenceOS data', defaultPath: `transcendence-os-export-${localDateKey()}.json` },
    (filePath) => writeFileSync(filePath, JSON.stringify(database.exportAll(), null, 2))
  ))
  return planning
}

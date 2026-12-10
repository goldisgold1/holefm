import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { createHash, randomUUID, timingSafeEqual } from 'node:crypto'
import { planningOrder } from '../shared/planning-order.js'
import { hostname } from 'node:os'
import { COMPANY_DATABASE_IDS, isCompanyRecord, type CompanyConflict, type CompanyEvent, type CompanyEventKind } from '../shared/company.js'
import { backup as backupDatabase, DatabaseSync } from 'node:sqlite'
import type {
  AccountingMotivationSummary,
  AreaKind,
  MorningRoutineItem,
  MorningRoutineCheck,
  MorningRoutineOverview,
  AreaOverview,
  AreaProgress,
  AppEntity,
  BootstrapData,
  CommandCenterSummary,
  ConfigurableRule,
  DayGateContext,
  EntityRecord,
  FloorCalculation,
  FloorDefinition,
  FloorPromotionCandidate,
  FormulaNode,
  HabitDefinition,
  MetricDefinition,
  MetricObservation,
  OscillationAnalysis,
  PresetPack,
  QuickCaptureKind,
  RobotState,
  Dashboard,
  SavedView,
  WorkspaceDatabase,
  WorkspacePage,
  PageBlock,
  Revision,
  CalendarItem,
  WorkflowTemplate,
  WorkflowRun,
  GamificationSummary,
  GoogleCalendarTaskPriority,
  GoogleCalendarHudState,
  PriorityDayLog,
  PriorityHistoryTask,
  GuideCard,
  GuideSummary,
  EnergyLedgerEntry,
  FitnessSummary,
  SleepLog,
  SleepLogInput,
  SleepOverview,
  MealEstimateResponse,
  FocusSessionState,
  FocusStartOptions,
  FocusCompletionResult,
  TimeLabelSource,
  TimeFocusClass,
  TimeTrackingRange,
  TimeLabel,
  TimeLabelInput,
  TimePlan,
  TimePlanInput,
  TimeEntry,
  TimeEntryInput,
  TimeEntryUpdateInput,
  TimeSegment,
  ActivityRule,
  ActivityRuleInput,
  ActivitySample,
  ActivityEvidence,
  RecentActivityItem,
  TimeTrackingSettings,
  TimeTrackingDailyTotal,
  TimeTrackingByLabel,
  FocusEvidenceSummary,
  TimeTrackingReport,
  TimeTrackingDashboard,
  AutomaticTrackingStatus,
  DistractionAlert,
  GodModeBlockSignal,
  HudResistanceAnalytics,
  HudIdentityAdoption,
  IdentityEvidenceRule,
  PerformanceGoalSnapshot,
  PerformanceOverview,
  PerformanceWeekSnapshot,
  UniversalGodModeState,
  UniversalGodModeTarget,
  UniversalGodModeExitChallenge,
  CharacterState,
  HudPenaltySummary,
  HudProgressionSummary,
  IdentityRepDebt,
  LevelEpoch,
  LevelingDifficulty,
  LevelingSettings,
  LevelingSettingsPatch,
  OutcomeGoalCompletionInput,
  OutcomeGoalCompletionResult,
  ProgressionRecalculation,
  ProgressionResetResult,
  PenaltyResetResult,
  ProgressionSource,
  ProgressionSourceRule,
  ProgressionSummary,
  RewardCatalogItem,
  RewardClaimInput,
  RewardClaimResult,
  RewardEvent,
  RewardMarketSummary,
  HudSeasonInput,
  HudSeasonState,
  SafeConsequenceResult,
  WeekGameResult
} from '../shared/contracts.js'
import { defaultPreset } from '../shared/default-preset.js'
import { areaLevelState } from '../shared/area-mastery.js'
import { rewardFinancialLockState } from '../shared/reward-financial-lock.js'
import { SEASON_BAND_HALF_WIDTH, SEASON_HISTORY_KEY, SEASON_PACE_SLACK_KG, SEASON_PROTEIN_G_PER_KG_LEAN, SEASON_SETTING_KEY, SEASON_WEIGH_IN_DAYS, addDays as seasonAddDays, daysBetween as seasonDaysBetween, seasonGoal, seasonPlan, type SeasonHistoryRow, type SeasonKind, type SeasonRecord } from '../shared/season.js'
import { AREA_XP_REPAIR_KEY, buildAreaXpRepair, type AreaXpRepair } from './area-xp-repair.js'
import { identityEvidenceLogsInWindow } from '../shared/identity-evidence.js'
import { isProtectedActivityApp } from '../shared/protected-activity.js'
import { RESISTANCE_TYPES, isResistanceType, resistanceTypeLabel } from '../shared/resistance.js'
import {
  browserRuleSchema,
  configurableRuleSchema,
  dashboardWidgetDefinitionSchema,
  domainDefinitionSchema,
  floorDefinitionSchema,
  identityEvidenceRuleSchema,
  identityVoteDefinitionSchema,
  levelDefinitionSchema,
  metricDefinitionSchema,
  missionTemplateSchema,
  presetPackSchema,
  protocolDefinitionSchema,
  standardDefinitionSchema,
  automationDefinitionSchema,
  dashboardSchema,
  formulaDefinitionSchema,
  habitDefinitionSchema,
  savedViewSchema,
  workspaceDatabaseSchema,
  workspacePageSchema,
  pageBlockSchema,
  workflowTemplateSchema,
  workflowRunSchema
} from '../shared/contracts.js'
import { XP_DIFFICULTY_PRESETS } from '../shared/contracts.js'
import {
  advanceRobotContext,
  calculateFloor,
  calculateRecovery,
  canCloseDay,
  deriveRobotState,
  evaluateFormula,
  evaluateRules,
  generateMissionCandidates,
  analyzeOscillation
} from '../shared/engines.js'
import { getWorkspaceTemplate } from '../shared/workspace-templates.js'
import { EXECUTION_WEEK_ANCHOR_SETTING, addDateKeyDays, dateValueKey, executionWeekBounds, executionWeekState, localDateKey } from '../shared/dates.js'
import { buildFloorsToday } from '../shared/hud-game.js'
import { buildHudGoalProgress, calculateHudInputGoalCompletion, hudDateKey } from '../shared/hud.js'
import {
  HUD_PREFERENCES_STORAGE_KEY,
  hudAgendaWindow
} from '../shared/hud-day-window.js'
import {
  PRODUCTIVITY_IDENTITY_ID,
  PRODUCTIVITY_IDENTITY_STATEMENT,
  PRODUCTIVITY_IDENTITY_TITLE
} from '../shared/productivity-identity.js'

const FLOOR_DRAIN = 5
const FLOOR_REFILL = 2
const ENTITY_TABLES: Record<AppEntity, string> = {
  domains: 'domain_definitions',
  metrics: 'metric_definitions',
  floors: 'floor_definitions',
  levels: 'level_definitions',
  identityVotes: 'identity_vote_definitions',
  standards: 'standard_definitions',
  missionTemplates: 'mission_templates',
  dashboardWidgets: 'dashboard_widget_definitions',
  protocols: 'protocol_definitions',
  rules: 'configurable_rules',
  browserRules: 'browser_rules',
  wars: 'wars',
  strategies: 'strategy_versions',
  ideas: 'idea_quarantine',
  observations: 'metric_observations',
  floorSnapshots: 'floor_snapshots',
  missions: 'missions',
  calendarBlocks: 'calendar_blocks',
  identityVoteLogs: 'identity_vote_logs',
  resistanceLogs: 'resistance_logs',
  driftEvents: 'drift_events',
  recoveryLogs: 'recovery_debt',
  dailyReviews: 'daily_reviews',
  weeklyReviews: 'weekly_floor_reviews',
  rewards: 'rewards_ledger',
  profiles: 'self_profiles',
  becomingSelf: 'becoming_self',
  driveVacuums: 'drive_vacuums',
  sacrifices: 'sacrifices',
  beliefMaps: 'belief_maps',
  beliefEvidence: 'belief_evidence',
  dailySessions: 'daily_execution_sessions',
  browserTabs: 'browser_tabs',
  doctrineDocs: 'doctrine_docs',
  coachRuns: 'coach_runs',
  auditEvents: 'audit_events',
  workspaces: 'workspaces',
  workspaceDatabases: 'workspace_databases',
  workspaceRecords: 'workspace_records',
  savedViews: 'saved_views',
  dashboards: 'dashboards',
  formulas: 'formula_definitions',
  automations: 'automation_definitions',
  automationRuns: 'automation_runs',
  goals: 'goals',
  projects: 'projects',
  tasks: 'tasks',
  habits: 'habits',
  habitLogs: 'habit_logs',
  morningRoutineItems: 'morning_routine_items',
  morningRoutineLogs: 'morning_routine_logs',
  beliefExperiments: 'belief_experiments',
  environmentChanges: 'environment_changes',
  floorTrainingCycles: 'floor_training_cycles',
  syncMappings: 'sync_mappings',
  syncConflicts: 'sync_conflicts',
  workspacePages: 'workspace_pages',
  pageBlocks: 'page_blocks',
  semanticBindings: 'semantic_bindings',
  workflowTemplates: 'workflow_templates',
  workflowRuns: 'workflow_runs',
  calendarSources: 'calendar_sources',
  recurrenceRules: 'recurrence_rules',
  reminders: 'reminders',
  revisions: 'revisions',
  trashEntries: 'trash_entries'
  ,focusSessions: 'focus_sessions'
  ,focusSegments: 'focus_segments'
  ,activitySegments: 'activity_segments'
  ,activityRules: 'activity_rules'
  ,activityReviewItems: 'activity_review_items'
  ,energySnapshots: 'energy_snapshots'
  ,energyLedger: 'energy_ledger'
  ,batteryEfficiency: 'battery_efficiency'
  ,rewardEvents: 'reward_events'
  ,rewardCatalog: 'reward_catalog'
  ,characterStates: 'character_states'
  ,levelEpochs: 'level_epochs'
  ,weekGameResults: 'week_game_results'
  ,identityRepDebt: 'identity_rep_debt'
  ,priorityDayLogs: 'priority_day_logs'
}

const DEFINITION_ENTITIES: AppEntity[] = [
  'domains',
  'metrics',
  'floors',
  'levels',
  'identityVotes',
  'standards',
  'missionTemplates',
  'dashboardWidgets',
  'protocols',
  'rules',
  'browserRules'
]

const FITNESS_BODY_COMPOSITION_METRIC_IDS = ['body_fat_percent', 'shoulder_width_cm', 'waist_circumference_cm', 'shoulder_width_to_waist_ratio'] as const
const FITNESS_INPUT_METRICS = new Set(['body_weight_kg', 'body_fat_percent', 'shoulder_width_cm', 'waist_circumference_cm', 'fitness_steps', 'calories_intake', 'calories_burned', 'protein_grams'])

const DEFINITION_SCHEMAS = {
  domains: domainDefinitionSchema,
  metrics: metricDefinitionSchema,
  floors: floorDefinitionSchema,
  levels: levelDefinitionSchema,
  identityVotes: identityVoteDefinitionSchema,
  standards: standardDefinitionSchema,
  missionTemplates: missionTemplateSchema,
  dashboardWidgets: dashboardWidgetDefinitionSchema,
  protocols: protocolDefinitionSchema,
  rules: configurableRuleSchema,
  browserRules: browserRuleSchema
} as const

function ruleMetricIds(node: unknown): string[] {
  if (!node || typeof node !== 'object') return []
  const value = node as Record<string, unknown>
  if (value.kind === 'metric') return typeof value.metricId === 'string' ? [value.metricId] : []
  if (value.kind === 'not') return ruleMetricIds(value.child)
  if ((value.kind === 'all' || value.kind === 'any') && Array.isArray(value.children)) {
    return value.children.flatMap(ruleMetricIds)
  }
  return []
}

const migrations: Array<{ version: number; sql: string }> = [
  {
    version: 1,
    sql: `
      CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS preset_packs (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        data_json TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
    `
  },
  {
    version: 2,
    sql: Object.values(ENTITY_TABLES)
      .map(
        (table) => `
          CREATE TABLE IF NOT EXISTS ${table} (
            id TEXT PRIMARY KEY,
            data_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
        `
      )
      .join('\n')
  },
  {
    version: 3,
    sql: `
      CREATE TABLE IF NOT EXISTS integration_secrets (
        key TEXT PRIMARY KEY,
        encrypted_value BLOB NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS rule_evaluations (
        id TEXT PRIMARY KEY,
        rule_id TEXT NOT NULL,
        date TEXT NOT NULL,
        matched INTEGER NOT NULL,
        action_json TEXT NOT NULL,
        evaluated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_rule_evaluations_date ON rule_evaluations(date);
      CREATE VIRTUAL TABLE IF NOT EXISTS doctrine_fts USING fts5(
        doc_id UNINDEXED,
        title,
        content,
        tokenize='porter unicode61'
      );
    `
  },
  {
    version: 4,
    sql: [
      'workspaces',
      'workspace_databases',
      'workspace_records',
      'saved_views',
      'dashboards',
      'formula_definitions',
      'automation_definitions',
      'automation_runs',
      'goals',
      'projects',
      'tasks',
      'habits',
      'habit_logs',
      'belief_experiments',
      'environment_changes',
      'floor_training_cycles',
      'sync_mappings',
      'sync_conflicts'
    ]
      .map(
        (table) => `
          CREATE TABLE IF NOT EXISTS ${table} (
            id TEXT PRIMARY KEY,
            data_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
        `
      )
      .join('\n')
  },
  {
    version: 5,
    sql: [
      'workspace_pages',
      'page_blocks',
      'semantic_bindings',
      'workflow_templates',
      'workflow_runs',
      'calendar_sources',
      'revisions',
      'trash_entries'
    ].map((table) => `
      CREATE TABLE IF NOT EXISTS ${table} (
        id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
    `).join('\n')
  },
  {
    version: 6,
    sql: ['recurrence_rules', 'reminders'].map((table) => `
      CREATE TABLE IF NOT EXISTS ${table} (
        id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
    `).join('\n')
  },
  {
    version: 7,
    sql: ['focus_sessions', 'focus_segments', 'activity_segments', 'activity_rules', 'activity_review_items', 'energy_snapshots', 'energy_ledger', 'battery_efficiency'].map((table) => `
      CREATE TABLE IF NOT EXISTS ${table} (
        id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
    `).join('\n')
  },
  {
    version: 8,
    sql: ['reward_events', 'reward_catalog', 'character_states', 'level_epochs', 'week_game_results', 'identity_rep_debt'].map((table) => `
      CREATE TABLE IF NOT EXISTS ${table} (
        id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
    `).join('\n')
  },
  {
    version: 9,
    sql: `
      CREATE TABLE IF NOT EXISTS priority_day_logs (
        id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_priority_day_logs_updated_at ON priority_day_logs(updated_at);
    `
  },
  {
    version: 10,
    sql: ['morning_routine_items', 'morning_routine_logs'].map((table) => `
      CREATE TABLE IF NOT EXISTS ${table} (
        id TEXT PRIMARY KEY, data_json TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_${table}_updated_at ON ${table}(updated_at);
    `).join('\n')
  },
  {
    version: 11,
    sql: `
      CREATE INDEX IF NOT EXISTS idx_activity_segments_session_open
      ON activity_segments(
        json_extract(data_json, '$.sessionId'),
        json_extract(data_json, '$.endedAt')
      );
      CREATE INDEX IF NOT EXISTS idx_focus_sessions_status_updated
      ON focus_sessions(json_extract(data_json, '$.status'), updated_at DESC);
    `
  },
  {
    version: 12,
    sql: `
      CREATE TABLE IF NOT EXISTS accounting_books (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        base_currency TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 1,
        origin_device_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS accounting_accounts (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('bank','cash','crypto','platform')),
        currency TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 1,
        origin_device_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_accounting_accounts_book ON accounting_accounts(book_id, archived, name);
      CREATE TABLE IF NOT EXISTS accounting_categories (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('income','expense','equity','fx')),
        system_key TEXT,
        archived INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 1,
        origin_device_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(book_id, system_key)
      );
      CREATE INDEX IF NOT EXISTS idx_accounting_categories_book ON accounting_categories(book_id, archived, kind);
      CREATE TABLE IF NOT EXISTS accounting_entries (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        kind TEXT NOT NULL,
        occurred_at TEXT NOT NULL,
        description TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('draft','posted','reversed')),
        link_id TEXT,
        reversed_entry_id TEXT REFERENCES accounting_entries(id),
        rate_as_of TEXT,
        origin_device_id TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_accounting_entries_book_date ON accounting_entries(book_id, occurred_at DESC);
      CREATE TABLE IF NOT EXISTS accounting_lines (
        id TEXT PRIMARY KEY,
        entry_id TEXT NOT NULL REFERENCES accounting_entries(id) ON DELETE CASCADE,
        account_id TEXT REFERENCES accounting_accounts(id),
        category_id TEXT REFERENCES accounting_categories(id),
        currency TEXT NOT NULL,
        native_amount INTEGER NOT NULL,
        debit_base INTEGER NOT NULL DEFAULT 0,
        credit_base INTEGER NOT NULL DEFAULT 0,
        rate_to_base TEXT,
        CHECK((account_id IS NOT NULL) != (category_id IS NOT NULL)),
        CHECK(debit_base >= 0 AND credit_base >= 0),
        CHECK(NOT (debit_base > 0 AND credit_base > 0))
      );
      CREATE INDEX IF NOT EXISTS idx_accounting_lines_entry ON accounting_lines(entry_id);
      CREATE INDEX IF NOT EXISTS idx_accounting_lines_account ON accounting_lines(account_id);
      CREATE INDEX IF NOT EXISTS idx_accounting_lines_category ON accounting_lines(category_id);
      CREATE TABLE IF NOT EXISTS accounting_budgets (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        category_id TEXT NOT NULL REFERENCES accounting_categories(id),
        month TEXT NOT NULL,
        limit_base INTEGER NOT NULL CHECK(limit_base >= 0),
        revision INTEGER NOT NULL DEFAULT 1,
        origin_device_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(book_id, category_id, month)
      );
      CREATE TABLE IF NOT EXISTS accounting_exchange_rates (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        currency TEXT NOT NULL,
        rate_to_base TEXT NOT NULL,
        as_of TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE(book_id, currency, as_of)
      );
      CREATE TABLE IF NOT EXISTS accounting_metric_mappings (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        metric_id TEXT NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('gross_income','net_profit','cash_received')),
        enabled INTEGER NOT NULL DEFAULT 1,
        revision INTEGER NOT NULL DEFAULT 1,
        origin_device_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS accounting_weekly_closes (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL REFERENCES accounting_books(id),
        week_start TEXT NOT NULL,
        week_end TEXT NOT NULL,
        totals_json TEXT NOT NULL,
        closed_at TEXT NOT NULL,
        origin_device_id TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        UNIQUE(book_id, week_start)
      );
      CREATE TABLE IF NOT EXISTS accounting_sync_devices (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0,
        last_seen_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS accounting_sync_events (
        id TEXT PRIMARY KEY,
        origin_device_id TEXT NOT NULL,
        device_sequence INTEGER NOT NULL,
        lamport INTEGER NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        action TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE(origin_device_id, device_sequence)
      );
      CREATE INDEX IF NOT EXISTS idx_accounting_sync_events_origin ON accounting_sync_events(origin_device_id, device_sequence);
      CREATE TABLE IF NOT EXISTS accounting_sync_cursors (
        device_id TEXT PRIMARY KEY,
        last_sequence INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS accounting_conflicts (
        id TEXT PRIMARY KEY,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        local_json TEXT NOT NULL,
        incoming_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','resolved')),
        created_at TEXT NOT NULL,
        resolved_at TEXT
      );
      CREATE TABLE IF NOT EXISTS accounting_sync_state (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
    `
  },
    {
      version: 13,
      sql: `
      CREATE TABLE IF NOT EXISTS sleep_logs (
        id TEXT PRIMARY KEY,
        date TEXT NOT NULL UNIQUE,
        bedtime TEXT NOT NULL,
        wake_time TEXT NOT NULL,
        time_in_bed_minutes INTEGER NOT NULL CHECK(time_in_bed_minutes > 0),
        sleep_minutes INTEGER NOT NULL CHECK(sleep_minutes > 0),
        awake_minutes INTEGER NOT NULL DEFAULT 0 CHECK(awake_minutes >= 0),
        sleep_score INTEGER CHECK(sleep_score BETWEEN 0 AND 100),
        rem_minutes INTEGER CHECK(rem_minutes >= 0),
        deep_minutes INTEGER CHECK(deep_minutes >= 0),
        awakenings INTEGER CHECK(awakenings >= 0),
        notes TEXT NOT NULL DEFAULT '',
        observation_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
        CREATE INDEX IF NOT EXISTS idx_sleep_logs_date ON sleep_logs(date DESC);
      `
    },
    {
      version: 14,
      sql: `
        CREATE TABLE IF NOT EXISTS accounting_entry_tombstones (
          id TEXT PRIMARY KEY,
          revision INTEGER NOT NULL,
          deleted_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS accounting_fx_quotes (
          base_currency TEXT NOT NULL,
          quote_currency TEXT NOT NULL,
          rate TEXT NOT NULL,
          rate_date TEXT NOT NULL,
          fetched_at TEXT NOT NULL,
          PRIMARY KEY(base_currency, quote_currency)
        );
      `
    },
    {
      version: 15,
      sql: `
        CREATE TABLE IF NOT EXISTS accounting_budget_goals (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          mode TEXT NOT NULL CHECK(mode IN ('refill','accumulate')),
          allocation_type TEXT NOT NULL CHECK(allocation_type IN ('fixed','percent','remainder')),
          currency TEXT NOT NULL CHECK(currency IN ('USD','VND')),
          target_minor INTEGER NOT NULL DEFAULT 0 CHECK(target_minor >= 0),
          percent_basis_points INTEGER NOT NULL DEFAULT 0 CHECK(percent_basis_points BETWEEN 0 AND 10000),
          cap_minor INTEGER CHECK(cap_minor IS NULL OR cap_minor >= 0),
          balance_minor INTEGER NOT NULL DEFAULT 0 CHECK(balance_minor >= 0),
          priority INTEGER NOT NULL DEFAULT 100,
          prerequisite_goal_id TEXT REFERENCES accounting_budget_goals(id),
          enabled INTEGER NOT NULL DEFAULT 1,
          archived INTEGER NOT NULL DEFAULT 0,
          last_allocation_month TEXT,
          last_allocation_minor INTEGER NOT NULL DEFAULT 0,
          last_allocation_source_base_minor INTEGER NOT NULL DEFAULT 0,
          revision INTEGER NOT NULL DEFAULT 1,
          origin_device_id TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_accounting_budget_goals_priority
        ON accounting_budget_goals(archived, enabled, priority, name);
        CREATE TABLE IF NOT EXISTS accounting_budget_bucket_ledger (
          id TEXT PRIMARY KEY,
          month TEXT NOT NULL,
          kind TEXT NOT NULL CHECK(kind IN ('month_end_allocation','transfer')),
          source_goal_id TEXT REFERENCES accounting_budget_goals(id),
          destination_goal_id TEXT REFERENCES accounting_budget_goals(id),
          amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
          currency TEXT NOT NULL CHECK(currency IN ('USD','VND')),
          source_base_minor INTEGER NOT NULL CHECK(source_base_minor >= 0),
          note TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_accounting_budget_bucket_ledger_month
        ON accounting_budget_bucket_ledger(month, created_at DESC);
      `
    },
    {
      version: 16,
      sql: `
        ALTER TABLE accounting_budget_goals ADD COLUMN destination_account_id TEXT REFERENCES accounting_accounts(id);
        CREATE TABLE IF NOT EXISTS accounting_budget_funding_actions (
          id TEXT PRIMARY KEY,
          month TEXT NOT NULL,
          budget_goal_id TEXT NOT NULL REFERENCES accounting_budget_goals(id),
          destination_account_id TEXT REFERENCES accounting_accounts(id),
          amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
          currency TEXT NOT NULL CHECK(currency IN ('USD','VND')),
          source_base_minor INTEGER NOT NULL CHECK(source_base_minor >= 0),
          status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','funded')),
          journal_entry_id TEXT,
          funded_at TEXT,
          revision INTEGER NOT NULL DEFAULT 1,
          origin_device_id TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_accounting_budget_funding_status
        ON accounting_budget_funding_actions(status, month DESC, created_at DESC);
      `
    },
    {
      version: 17,
      sql: `
        CREATE TABLE IF NOT EXISTS company_sync_events (
          id TEXT PRIMARY KEY,
          origin_device_id TEXT NOT NULL,
          sequence INTEGER NOT NULL,
          kind TEXT NOT NULL,
          database_id TEXT NOT NULL,
          record_id TEXT NOT NULL,
          base_event_id TEXT,
          payload_json TEXT,
          created_at TEXT NOT NULL,
          UNIQUE(origin_device_id, sequence)
        );
        CREATE INDEX IF NOT EXISTS idx_company_events_origin ON company_sync_events(origin_device_id, sequence);
        CREATE TABLE IF NOT EXISTS company_sync_heads (
          database_id TEXT NOT NULL,
          record_id TEXT NOT NULL,
          event_id TEXT NOT NULL,
          PRIMARY KEY(database_id, record_id)
        );
        CREATE TABLE IF NOT EXISTS company_sync_conflicts (
          id TEXT PRIMARY KEY,
          database_id TEXT NOT NULL,
          record_id TEXT NOT NULL,
          local_json TEXT,
          incoming_json TEXT NOT NULL,
          created_at TEXT NOT NULL,
          resolved_at TEXT
        );
        CREATE TABLE IF NOT EXISTS company_sync_members (
          device_id TEXT PRIMARY KEY,
          device_name TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('owner','editor')),
          last_seen_at TEXT NOT NULL
        );
      `
    },
    {
      version: 18,
      sql: `
        CREATE TABLE IF NOT EXISTS company_work_blocks (
          id TEXT PRIMARY KEY,
          task_id TEXT NOT NULL,
          assignee_device_id TEXT NOT NULL,
          data_json TEXT NOT NULL,
          archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_company_work_blocks_task ON company_work_blocks(task_id, assignee_device_id, archived);
      `
    },
    {
      version: 19,
      sql: `
        CREATE TABLE IF NOT EXISTS company_sync_metric_aliases (
          canonical_id TEXT PRIMARY KEY,
          local_id TEXT NOT NULL UNIQUE,
          origin_device_id TEXT NOT NULL
        );
      `
    },
    {
      version: 20,
      sql: `ALTER TABLE company_sync_members ADD COLUMN display_name TEXT;`
    }
  ]

function now(): string {
  return new Date().toISOString()
}

const PROGRESSION_SETTINGS_KEY = 'progression_settings_v1'
const DEFAULT_AREA_ID = 'area_work'
const BUILT_IN_AREAS = [
  { id: DEFAULT_AREA_ID, title: 'Work', kind: 'work', color: '#8b7cf6', sortOrder: 0 },
  { id: 'area_fitness', title: 'Fitness', kind: 'fitness', color: '#5f9b7b', sortOrder: 1 },
  { id: 'area_hobby', title: 'Hobby', kind: 'hobby', color: '#b58a52', sortOrder: 2 }
] as const
const PROGRESSION_MIGRATION_KEY = 'progression_canonical_migration_v1'
const AUDIT_RETENTION_KEY = 'audit_retention_migration_v1'
const AUDIT_COMPACTION_PENDING_KEY = 'audit_compaction_pending_v1'
const AUDIT_RETENTION_LIMIT = 10_000
const AUDIT_RETENTION_DAYS = 90
const REVISION_RETENTION_PER_ENTITY = 20
const GEM_TO_COIN_RATE = 10
const WEEK_PASS_SCORE = 80
const FAILED_WEEK_COIN_PENALTY_PERCENT = 25
const CORRECTION_WINDOW_HOURS = 24
const CHARACTER_MAX_HEALTH = 100
const GOAL_STALL_DAMAGE = 15
const MAX_WEEKLY_HEALTH_DAMAGE = 45
const DEATH_XP_PENALTY_PERCENT = 10
const IDENTITY_WEEKLY_NEW_DEBT_CAP = 10
const IDENTITY_OUTSTANDING_DEBT_CAP = 20
const REVIVE_HEALTH = 50
const DEFAULT_SAFE_CONSEQUENCE = 'Complete one deliberate recovery action, then confirm it here.'

const DEFAULT_LEVELING_SETTINGS: LevelingSettings = {
  version: 1,
  enabled: true,
  difficulty: 'balanced',
  xpPerLevel: XP_DIFFICULTY_PRESETS.balanced,
  safeConsequence: '',
  monthlyRewardSpendCap: 1_000,
  sources: {
    morning_routine: { label: 'Morning routine item', enabled: true, xp: 5, coins: 1, limit: 0, limitWindow: 'day' },
    daily_kpi: { label: 'Daily KPI pool', enabled: true, xp: 60, coins: 6, limit: 1, limitWindow: 'day' },
    weekly_kpi: { label: 'Weekly KPI pool', enabled: true, xp: 140, coins: 14, limit: 1, limitWindow: 'week' },
    focus: { label: 'Verified focus block', enabled: true, xp: 10, coins: 1, limit: 6, limitWindow: 'day', unitMinutes: 50 },
    calendar_task: { label: 'Legacy priority task', enabled: false, xp: 10, coins: 1, limit: 5, limitWindow: 'day' },
    calendar_task_mit: { label: 'MIT completed', enabled: true, xp: 10, coins: 3, limit: 5, limitWindow: 'day' },
    calendar_task_secondary: { label: 'Secondary task completed', enabled: true, xp: 6, coins: 1, limit: 5, limitWindow: 'day' },
    calendar_task_delegate: { label: 'Delegate / Delay task completed', enabled: true, xp: 2, coins: 0, limit: 5, limitWindow: 'day' },
    resistance: { label: 'Resistance overcome', enabled: true, xp: 15, coins: 2, limit: 3, limitWindow: 'day', unitMinutes: 3 },
    god_mode: { label: 'GOD MODE clear', enabled: true, xp: 50, coins: 5, limit: 1, limitWindow: 'day' },
    week_pass: { label: 'Successful week', enabled: true, xp: 50, coins: 10, limit: 1, limitWindow: 'week' },
    input_goal_milestone: { label: 'Input Goal milestone', enabled: true, xp: 50, coins: 5, limit: 3, limitWindow: 'lifetime' },
    input_goal_completion: { label: 'Input Goal completion', enabled: true, xp: 200, coins: 20, limit: 1, limitWindow: 'lifetime' },
    outcome_goal_completion: { label: 'Outcome Goal completion', enabled: true, xp: 0, coins: 0, limit: 1, limitWindow: 'lifetime' },
    floor_promotion: { label: 'Floor promotion', enabled: true, xp: 150, coins: 15, limit: 0, limitWindow: 'lifetime' },
    level_up: { label: 'Level up', enabled: true, xp: 0, coins: 15, limit: 0, limitWindow: 'lifetime' },
    // Empire HUD (plan 2026-11-17): RP only, Coins 0 (RP never buys money perks). Each hole.fm / body event id pays once.
    holefm_mit: { label: 'MIT done with its outcome', enabled: true, xp: 50, coins: 0, limit: 0, limitWindow: 'lifetime' },
    holefm_test: { label: 'Test decided', enabled: true, xp: 200, coins: 0, limit: 0, limitWindow: 'lifetime' },
    holefm_cluster: { label: 'Cluster into Production', enabled: true, xp: 500, coins: 0, limit: 0, limitWindow: 'lifetime' },
    holefm_week: { label: 'Week target hit', enabled: true, xp: 300, coins: 0, limit: 0, limitWindow: 'lifetime' },
    holefm_model: { label: 'Model graduated', enabled: true, xp: 1000, coins: 0, limit: 0, limitWindow: 'lifetime' },
    holefm_heist: { label: 'Heist complete', enabled: true, xp: 500, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_deficit: { label: 'Deficit in band', enabled: true, xp: 30, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_protein: { label: 'Protein hit', enabled: true, xp: 30, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_pr: { label: 'Workout beats last session', enabled: true, xp: 80, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_mealprep: { label: 'Meal prep', enabled: true, xp: 40, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_week_pace: { label: 'Cut week on pace', enabled: true, xp: 200, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_finale: { label: 'Season finale', enabled: true, xp: 2000, coins: 0, limit: 0, limitWindow: 'lifetime' },
    body_all_dailies: { label: 'All three dailies', enabled: true, xp: 150, coins: 0, limit: 0, limitWindow: 'lifetime' },
    // Loop v2 (plan 2026-11-18): GTA daily-objective streak on Self's floors.
    floor_day_complete: { label: 'All floors held', enabled: true, xp: 50, coins: 0, limit: 0, limitWindow: 'lifetime' },
    floor_streak_7: { label: '7-day floor streak', enabled: true, xp: 300, coins: 0, limit: 0, limitWindow: 'lifetime' },
    floor_streak_28: { label: '28-day floor streak', enabled: true, xp: 1500, coins: 0, limit: 0, limitWindow: 'lifetime' }
  }
}

const NON_AUDITED_ENTITIES = new Set<AppEntity>([
  'auditEvents',
  'floorSnapshots',
  'syncMappings',
  'focusSegments',
  'activitySegments',
  'rewardEvents',
  'characterStates',
  'levelEpochs',
  'weekGameResults',
  'identityRepDebt',
  'priorityDayLogs'
])

const LEGACY_WORKSPACE_DATABASE_IDS = new Set([
  'db_habits', 'db_workflow', 'db_missions', 'db_drift',
  'db_reviews', 'db_daily_reviews', 'db_weekly_reviews', 'db_coach', 'db_coach_runs', 'db_belief_court',
  'db_trials', 'db_sacrifice_leaks', 'db_sop_library', 'db_business_metrics',
  'db_achievements', 'db_levels', 'db_rewards', 'db_game_rules', 'db_mission_templates', 'db_guide_events'
])
const RETIRED_RULE_ACTION_TYPES = new Set(['award_xp', 'award_coins', 'award_gems', 'log_drift', 'generate_mission'])
const RETIRED_DASHBOARD_WIDGET_TYPES = new Set([
  'level_card', 'next_action', 'robot_mode', 'mission', 'weekly_review', 'system_rules',
  'project_progress', 'task_list', 'habit_grid', 'belief_experiment'
])
const CANONICAL_PROGRESSION_SOURCES = new Set<ProgressionSource>(Object.keys(DEFAULT_LEVELING_SETTINGS.sources) as ProgressionSource[])

function boundedNumber(value: unknown, fallback: number, minimum: number, maximum: number): number {
  const numeric = Number(value)
  return Number.isFinite(numeric) ? Math.max(minimum, Math.min(maximum, numeric)) : fallback
}

function stableKey(value: string): string {
  return value.replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 180)
}

function rewardMoney(minor: number, currency: string): string {
  const scale = currency === 'VND' ? 0 : currency === 'USDT' ? 6 : 2
  const value = Math.max(0, minor) / 10 ** scale
  return `${value.toLocaleString('en-US', { maximumFractionDigits: scale })} ${currency}`
}

function recordsEqual(left: unknown, right: unknown): boolean {
  const stripVolatile = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(stripVolatile)
    if (!value || typeof value !== 'object') return value
    return Object.fromEntries(Object.entries(value as Record<string, unknown>)
      .filter(([key]) => key !== 'createdAt' && key !== 'updatedAt')
      .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey))
      .map(([key, item]) => [key, stripVolatile(item)]))
  }
  return JSON.stringify(stripVolatile(left)) === JSON.stringify(stripVolatile(right))
}

type DashboardOutputSummary = {
  todayOutput: CommandCenterSummary['todayOutput']
  weeklyOutput: CommandCenterSummary['weeklyOutput']
  todayOutputCompletion: number
  weeklyOutputCompletion: number
}

function calculateDashboardOutput(input: {
  preset: PresetPack
  liveMetrics: MetricDefinition[]
  workspaceMetricRecords: EntityRecord[]
  date: string
  floorLiveValue: (floor: FloorDefinition, date: string) => number
  liveMetricValue: (metricId: string, date: string) => number
}): DashboardOutputSummary {
  const { preset, liveMetrics, workspaceMetricRecords, date, floorLiveValue, liveMetricValue } = input
  const clamp = (value: number): number => Math.max(0, Math.min(100, Math.round(value)))
  const workspaceMetricSettings = new Map(workspaceMetricRecords.map((metric) => [metric.id, metric]))
  const metricDashboardFlag = (metric: MetricDefinition): boolean => {
    const workspaceValue = workspaceMetricSettings.get(metric.id)?.showInTodayOutput
    return typeof workspaceValue === 'boolean' ? workspaceValue : metric.showInTodayOutput === true
  }
  const outputMetrics = liveMetrics.filter((metric) => metric.active && metricDashboardFlag(metric))
  type OutputItem = CommandCenterSummary['todayOutput'][number]
  const floorCompletionRatio = (current: number, target: number, floor?: FloorDefinition, metric?: MetricDefinition): number => {
    const lowerBetter = floor?.complianceOperator === '<=' || metric?.direction === 'lower_better'
    if (lowerBetter) return target <= 0 ? (current <= target ? 100 : 0) : target / Math.max(1, current) * 100
    return target <= 0 ? (current > 0 ? 100 : 0) : current / target * 100
  }
  const outputFloors = outputMetrics.flatMap((metric) => preset.floors
    .filter((floor) => floor.active && floor.metricId === metric.id)
    .map((floor) => {
      const target = Number(floor.stages?.[floor.activeStage ?? 0]?.roof ?? floor.desiredFloor ?? metric.targetMax ?? metric.targetMin ?? 1)
      const current = floorLiveValue(floor, date)
      const item: OutputItem = {
        id: floor.id,
        floorId: floor.id,
        metricId: metric.id,
        name: floor.name || metric.name,
        unit: metric.unit,
        current,
        target,
        completion: clamp(floorCompletionRatio(current, target, floor, metric))
      }
      return { cadence: floor.cadence ?? 'daily', item }
    }))
  const metricIdsWithFloors = new Set(preset.floors.filter((floor) => floor.active).flatMap((floor) => floor.metricIds?.length ? floor.metricIds : [floor.metricId]))
  const metricOnlyOutput = outputMetrics
    .filter((metric) => !metricIdsWithFloors.has(metric.id))
    .map((metric) => {
      const target = Number(metric.targetMax ?? metric.targetMin ?? 1)
      const current = liveMetricValue(metric.id, date)
      const item: OutputItem = {
        id: metric.id,
        metricId: metric.id,
        name: metric.name,
        unit: metric.unit,
        current,
        target,
        completion: clamp(floorCompletionRatio(current, target, undefined, metric))
      }
      return { cadence: metric.inputFrequency === 'weekly' ? 'weekly' : 'daily', item }
    })
  const todayOutput = [
    ...outputFloors.filter((entry) => entry.cadence === 'daily').map((entry) => entry.item),
    ...metricOnlyOutput.filter((entry) => entry.cadence === 'daily').map((entry) => entry.item)
  ]
  const weeklyOutput = [
    ...outputFloors.filter((entry) => entry.cadence === 'weekly').map((entry) => entry.item),
    ...metricOnlyOutput.filter((entry) => entry.cadence === 'weekly').map((entry) => entry.item)
  ]
  return {
    todayOutput,
    weeklyOutput,
    todayOutputCompletion: todayOutput.length ? clamp(todayOutput.reduce((sum, item) => sum + item.completion, 0) / todayOutput.length) : 0,
    weeklyOutputCompletion: weeklyOutput.length ? clamp(weeklyOutput.reduce((sum, item) => sum + item.completion, 0) / weeklyOutput.length) : 0
  }
}

// The Windows watcher normally reports every two seconds. Treat a much larger
// gap as missing evidence instead of assuming the foreground state continued
// through a watcher crash, restart, suspend, or blocked helper process.
const ACTIVITY_SAMPLE_FRESHNESS_MS = 15_000
// Detection and God Mode enforcement still inspect every one-second sample,
// but persisting an unchanged foreground state every second starves Electron's
// renderer and makes both the dashboard and HUD stutter. Five-second
// checkpoints preserve accurate timestamp-based totals with bounded crash loss.
// The live detector remains timestamp-based; disk persistence is only crash
// protection. Batching unchanged activity keeps the background process cool.
const ACTIVITY_PERSIST_INTERVAL_MS = 10_000
// Browser address bars can briefly become unreadable while a tab or window is
// changing. Preserve a genuine work candidate through that short transition,
// while an explicitly classified non-focus/neutral sample still resets it.
const AUTOMATIC_CANDIDATE_TRANSITION_GRACE_MS = 5_000
const UNIVERSAL_GOD_MODE_KEY = 'universal_god_mode_v1'
const DEFAULT_WORK_REP_MINUTES = 50
const DEFAULT_WORK_REP_DAILY_CAP = 6
type StoredUniversalGodModeState = UniversalGodModeState & {
  exitPasswordHash?: string
  exitPasswordSalt?: string
}

function godModePasswordHash(password: string, salt: string): string {
  return createHash('sha256').update(`${salt}\u0000${password}`, 'utf8').digest('hex')
}

function godModeReflectionSentenceCount(value: string): number {
  return value
    .trim()
    .split(/(?<=[.!?])(?:\s+|$)/)
    .filter((sentence) => sentence.replace(/\s+/g, ' ').trim().length >= 12)
    .length
}
const UNIVERSAL_GOD_MODE_SESSION_ID = '__universal_god_mode__'

function parseRow(row: unknown): EntityRecord {
  const value = row as { data_json: string }
  return JSON.parse(value.data_json) as EntityRecord
}

function safeName(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')
}

function hasPendingSqlMigrations(path: string): boolean {
  let inspection: DatabaseSync | undefined
  try {
    inspection = new DatabaseSync(path, { readOnly: true })
    const appliedRows = inspection.prepare('SELECT version FROM schema_migrations').all() as Array<{ version: number }>
    const applied = new Set(appliedRows.map((row) => Number(row.version)))
    return migrations.some((migration) => !applied.has(migration.version))
  } catch {
    // Unknown/legacy schemas still receive the safety backup before migration.
    return true
  } finally {
    inspection?.close()
  }
}

const DEVICE_FIELDS = ['calendarBase', 'calendarEtag', 'calendarEventId', 'calendarEventKey', 'calendarId', 'calendarSyncStatus', 'calendarSyncError'] as const
function deviceFields(record: EntityRecord): EntityRecord {
  const out: EntityRecord = {} as EntityRecord
  for (const key of DEVICE_FIELDS) if (record[key] !== undefined) (out as Record<string, unknown>)[key] = record[key]
  return out
}
function withoutDeviceFields(record: EntityRecord): EntityRecord {
  const out = { ...record } as Record<string, unknown>
  for (const key of [...DEVICE_FIELDS, 'updatedAt', 'updated_at']) delete out[key]
  return out as EntityRecord
}

export class AppDatabase {
  readonly path: string
  private readonly db: DatabaseSync
  private automaticCandidate?: { labelId: string; startedAt: number; lastSeenAt: number; sample: ActivitySample }
  private automaticNonFocusSince?: number
  private lastActivitySampleAt?: number
  private distractionCandidate?: { labelId: string; startedAt: number; alerted: boolean }
  private pendingDistractionAlert?: DistractionAlert
  private godModeBlockedLabelId?: string
  private pendingGodModeBlock?: GodModeBlockSignal
  private activityRulesCache?: ActivityRule[]
  private performanceArchiveInProgress = false
  private progressionMigrationInProgress = false
  private closed = false
  private auditCleanupTimer?: NodeJS.Timeout
  private auditRetentionBoundary?: number
  private auditWritesSinceRetention = 0
  private companyApplying = false
  private companyRewardsReconciling = false

  constructor(path: string) {
    this.path = path
    mkdirSync(dirname(path), { recursive: true })
    const existed = existsSync(path)
    const needsMigrationBackup = existed && hasPendingSqlMigrations(path)
    this.db = new DatabaseSync(path)
    this.db.exec('PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;')
    if (needsMigrationBackup) {
      // Fold any committed WAL pages into the main file before taking the
      // pre-migration copy. Startup owns the only connection at this point.
      this.db.exec('PRAGMA wal_checkpoint(FULL);')
      copyFileSync(path, `${path}.pre-migration.bak`)
    }
    this.db.exec('PRAGMA journal_mode = WAL;')
    this.migrate()
    this.scheduleAuditRetention()
  }

  close(): void {
    this.closed = true
    if (this.auditCleanupTimer) clearTimeout(this.auditCleanupTimer)
    this.db.close()
  }

  runWorkspaceTransaction<T>(operation: () => T): T {
    this.db.exec('SAVEPOINT workspace_batch')
    try {
      const result = operation()
      this.db.exec('RELEASE SAVEPOINT workspace_batch')
      return result
    } catch (error) {
      this.db.exec('ROLLBACK TO SAVEPOINT workspace_batch')
      this.db.exec('RELEASE SAVEPOINT workspace_batch')
      throw error
    }
  }

  companyDeviceId(): string {
    const existing = this.getSetting('company_device_id_v1')
    if (existing) return existing
    const id = randomUUID()
    this.setSetting('company_device_id_v1', id)
    return id
  }

  companyDeviceName(): string {
    const row = this.db.prepare('SELECT display_name FROM company_sync_members WHERE device_id=?')
      .get(this.companyDeviceId()) as { display_name: string | null } | undefined
    return row?.display_name || hostname()
  }

  companySpaceId(): string | undefined { return this.getSetting('company_space_id_v1') }

  companyOwnerId(): string | undefined { return this.getSetting('company_owner_id_v1') }

  setCompanySpace(spaceId: string, ownerId: string): void {
    this.setSetting('company_space_id_v1', spaceId)
    this.setSetting('company_owner_id_v1', ownerId)
    this.recordCompanyMember(this.companyDeviceId(), this.companyDeviceName(), ownerId === this.companyDeviceId() ? 'owner' : 'editor')
  }

  recordCompanyMember(deviceId: string, deviceName: string, role: 'owner' | 'editor' = 'editor'): void {
    this.db.prepare(`INSERT INTO company_sync_members(device_id,device_name,role,last_seen_at) VALUES (?,?,?,?)
      ON CONFLICT(device_id) DO UPDATE SET device_name=excluded.device_name,last_seen_at=excluded.last_seen_at`)
      .run(deviceId, deviceName, role, now())
  }

  companyMembers(): Array<{ deviceId: string; deviceName: string; role: string; lastSeenAt: string }> {
    return (this.db.prepare('SELECT device_id,COALESCE(NULLIF(display_name,\'\'),device_name) AS display_name,role,last_seen_at FROM company_sync_members').all() as Array<Record<string, string>>)
      .map((row) => ({ deviceId: String(row.device_id), deviceName: String(row.display_name), role: String(row.role), lastSeenAt: String(row.last_seen_at) }))
  }

  renameCompanyMember(deviceId: string, name: string): void {
    const clean = name.trim().replace(/\s+/g, ' ')
    if (!clean || clean.length > 40 || /[\x00-\x1f\x7f]/.test(clean)) throw new Error('Choose a name from 1 to 40 characters.')
    if (!this.db.prepare('SELECT 1 FROM company_sync_members WHERE device_id=?').get(deviceId)) throw new Error('This team member is not paired.')
    this.runWorkspaceTransaction(() => {
      const headId = this.companyHead('members', deviceId)
      const headRow = headId ? this.db.prepare('SELECT payload_json FROM company_sync_events WHERE id=?').get(headId) as { payload_json: string } | undefined : undefined
      const revision = headRow ? Number((JSON.parse(headRow.payload_json) as CompanyEvent).record?.revision ?? 0) + 1 : 1
      this.db.prepare('UPDATE company_sync_members SET display_name=? WHERE device_id=?').run(clean, deviceId)
      this.recordCompanyEvent('record', 'members', deviceId, { id: deviceId, displayName: clean, revision, companyScope: 'company' })
    })
  }

  listCompanyWorkBlocks(): EntityRecord[] {
    return (this.db.prepare('SELECT data_json FROM company_work_blocks WHERE archived=0').all() as Array<{ data_json: string }>)
      .map((row) => JSON.parse(row.data_json) as EntityRecord)
  }

  getCompanyWorkBlock(id: string): EntityRecord | undefined {
    const row = this.db.prepare('SELECT data_json FROM company_work_blocks WHERE id=? AND archived=0').get(id) as { data_json: string } | undefined
    return row ? JSON.parse(row.data_json) as EntityRecord : undefined
  }

  saveCompanyWorkBlock(record: EntityRecord): EntityRecord {
    if (!record.id || !record.taskId || !record.assigneeDeviceId) throw new Error('A work block needs a task and assignee.')
    const candidate: EntityRecord = { ...record, companyScope: 'company' }
    this.db.prepare(`INSERT INTO company_work_blocks(id,task_id,assignee_device_id,data_json,archived) VALUES (?,?,?,?,0)
      ON CONFLICT(id) DO UPDATE SET task_id=excluded.task_id,assignee_device_id=excluded.assignee_device_id,data_json=excluded.data_json,archived=0`)
      .run(candidate.id, String(candidate.taskId), String(candidate.assigneeDeviceId), JSON.stringify(candidate))
    if (!this.companyApplying) this.recordCompanyEvent('record', 'work_blocks', candidate.id, candidate)
    return candidate
  }

  archiveCompanyWorkBlock(id: string): void {
    if (!this.getCompanyWorkBlock(id)) return
    this.db.prepare('UPDATE company_work_blocks SET archived=1 WHERE id=?').run(id)
    if (!this.companyApplying) this.recordCompanyEvent('archive', 'work_blocks', id, null)
  }

  clearCompanyMembers(): void { this.db.prepare('DELETE FROM company_sync_members').run() }

  resetCompanySharing(): void {
    this.runWorkspaceTransaction(() => {
      this.companyApplying = true
      try {
        for (const databaseId of COMPANY_DATABASE_IDS) {
          for (const record of this.listWorkspaceRecords(databaseId).filter(isCompanyRecord)) {
            this.saveWorkspaceRecord(databaseId, { ...record, companyScope: 'personal', companyOwnerDeviceId: undefined, companyCalendarOwnerDeviceId: undefined })
          }
        }
        this.db.prepare('DELETE FROM company_sync_events').run()
        this.db.prepare('DELETE FROM company_sync_heads').run()
        this.db.prepare('DELETE FROM company_sync_conflicts').run()
        this.db.prepare('DELETE FROM company_sync_metric_aliases').run()
        this.db.prepare('DELETE FROM company_sync_members').run()
      } finally { this.companyApplying = false }
    })
  }

  companyEventCursors(): Record<string, number> {
    const rows = this.db.prepare('SELECT origin_device_id,MAX(sequence) AS sequence FROM company_sync_events GROUP BY origin_device_id').all() as Array<{ origin_device_id: string; sequence: number }>
    return Object.fromEntries(rows.map((row) => [row.origin_device_id, row.sequence]))
  }

  companyEventsAfter(cursors: Record<string, number>): CompanyEvent[] {
    const rows = this.db.prepare('SELECT payload_json FROM company_sync_events ORDER BY created_at, origin_device_id, sequence').all() as Array<{ payload_json: string }>
    return rows.map((row) => JSON.parse(row.payload_json) as CompanyEvent)
      .filter((event) => event.sequence > (cursors[event.originDeviceId] ?? 0))
  }

  private companyHead(databaseId: string, recordId: string): string | null {
    const row = this.db.prepare('SELECT event_id FROM company_sync_heads WHERE database_id=? AND record_id=?').get(databaseId, recordId) as { event_id: string } | undefined
    return row?.event_id ?? null
  }

  private setCompanyHead(event: CompanyEvent): void {
    this.db.prepare(`INSERT INTO company_sync_heads(database_id,record_id,event_id) VALUES (?,?,?)
      ON CONFLICT(database_id,record_id) DO UPDATE SET event_id=excluded.event_id`).run(event.databaseId, event.recordId, event.id)
  }

  private insertCompanyEvent(event: CompanyEvent): void {
    this.db.prepare('INSERT OR IGNORE INTO company_sync_events(id,origin_device_id,sequence,kind,database_id,record_id,base_event_id,payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)')
      .run(event.id, event.originDeviceId, event.sequence, event.kind, event.databaseId, event.recordId, event.baseEventId, JSON.stringify(event), event.createdAt)
  }

  private localCompanyMetricId(canonicalId: string): string {
    const row = this.db.prepare('SELECT local_id FROM company_sync_metric_aliases WHERE canonical_id=?')
      .get(canonicalId) as { local_id: string } | undefined
    return row?.local_id ?? canonicalId
  }

  private canonicalCompanyMetricId(localId: string): string {
    const row = this.db.prepare('SELECT canonical_id FROM company_sync_metric_aliases WHERE local_id=?')
      .get(localId) as { canonical_id: string } | undefined
    return row?.canonical_id ?? localId
  }

  private translateCompanyMetricLinks(record: EntityRecord, direction: 'local' | 'canonical'): EntityRecord {
    const rows = this.db.prepare('SELECT canonical_id,local_id FROM company_sync_metric_aliases').all() as Array<{ canonical_id: string; local_id: string }>
    if (!rows.length) return record
    const aliases = new Map(rows.map((row) => direction === 'local'
      ? [row.canonical_id, row.local_id] : [row.local_id, row.canonical_id]))
    const translate = (value: unknown): unknown => {
      if (typeof value === 'string') {
        if (aliases.has(value)) return aliases.get(value)
        if (value.startsWith('metric:') && aliases.has(value.slice(7))) return `metric:${aliases.get(value.slice(7))}`
        return value
      }
      if (Array.isArray(value)) return value.map(translate)
      if (!value || typeof value !== 'object') return value
      return Object.fromEntries(Object.entries(value as Record<string, unknown>)
        .map(([key, item]) => [translate(key), translate(item)] as [string, unknown]))
    }
    return translate(record) as EntityRecord
  }

  private ensureCompanyMetricAlias(event: CompanyEvent): void {
    if (event.databaseId !== 'db_metrics' || event.kind !== 'record' || !event.record
      || this.localCompanyMetricId(event.recordId) !== event.recordId || this.companyHead('db_metrics', event.recordId)) return
    const personal = this.getWorkspaceRecord('db_metrics', event.recordId)
    if (!personal || isCompanyRecord(personal) || this.matchingPersonalMetric(personal, event)) return
    const localId = `company_${event.originDeviceId}_${event.recordId}`
    const occupied = this.get('workspaceRecords', `db_metrics:${localId}`)
    if (occupied && !isCompanyRecord(occupied.values as EntityRecord)) return
    this.db.prepare('INSERT OR IGNORE INTO company_sync_metric_aliases(canonical_id,local_id,origin_device_id) VALUES (?,?,?)')
      .run(event.recordId, localId, event.originDeviceId)
    // Older clients may already have attached incoming logs and Company goals
    // to the personal metric. Move only the remote member's logs; keep personal
    // definitions, floors, and history under their original ID.
    for (const observation of this.list('observations').filter((item) => item.metricId === event.recordId
      && item.contributorDeviceId === event.originDeviceId)) {
      this.upsert('observations', { ...observation, metricId: localId })
    }
    for (const databaseId of COMPANY_DATABASE_IDS.filter((id) => id !== 'db_metrics')) {
      for (const wrapper of this.listWorkspaceRecordWrappers(databaseId)) {
        const record = wrapper.values as EntityRecord
        if (!isCompanyRecord(record)) continue
        const translated = this.translateCompanyMetricLinks(record, 'local')
        if (recordsEqual(record, translated)) continue
        if (wrapper.archived === true) this.upsert('workspaceRecords', { ...wrapper, values: translated })
        else this.saveWorkspaceRecord(databaseId, translated)
      }
    }
  }

  private matchingPersonalMetric(local: EntityRecord | undefined, event: CompanyEvent): boolean {
    if (event.databaseId !== 'db_metrics' || event.kind !== 'record' || !event.record || !local || isCompanyRecord(local)) return false
    const title = (record: EntityRecord): string => String(record.title ?? record.name ?? '').trim().toLocaleLowerCase()
    return Boolean(title(local)) && title(local) === title(event.record)
      && String(local.valueType ?? 'number') === String(event.record.valueType ?? 'number')
  }

  private incomingObservationId(event: CompanyEvent): string {
    const id = event.recordId
    if (id.startsWith(`company_${event.originDeviceId}_`)) return id
    const existing = this.get('observations', id)
    if (existing?.contributorDeviceId === event.originDeviceId) return id
    return `company_${event.originDeviceId}_${id}`
  }

  private publishLocalMetricObservations(metricId: string): void {
    for (const observation of this.list('observations').filter((item) => item.metricId === metricId
      && (!item.contributorDeviceId || item.contributorDeviceId === this.companyDeviceId()))) {
      const attributed = this.upsert('observations', {
        ...observation, contributorDeviceId: this.companyDeviceId()
      })
      if (recordsEqual(attributed, observation)) this.recordCompanyEvent('observation', 'observations', attributed.id, attributed)
    }
  }

  private reconcileInitialCompanyConflicts(): void {
    const rows = this.db.prepare('SELECT * FROM company_sync_conflicts WHERE resolved_at IS NULL ORDER BY created_at, id').all() as Array<Record<string, string | null>>
    const promoted = new Set<string>()
    for (const row of rows) {
      const event = JSON.parse(String(row.incoming_json)) as CompanyEvent
      if (event.databaseId === 'db_metrics' && event.kind === 'record' && event.record?.companyScope === 'company') {
        let appliedAlias = false
        try {
          this.runWorkspaceTransaction(() => {
            this.companyApplying = true
            try {
              this.ensureCompanyMetricAlias(event)
              const localId = this.localCompanyMetricId(event.recordId)
              if (localId === event.recordId || this.companyHead('db_metrics', event.recordId) !== event.baseEventId) return
              this.saveWorkspaceRecord('db_metrics', this.translateCompanyMetricLinks(event.record!, 'local'))
              this.setCompanyHead(event)
              this.db.prepare('UPDATE company_sync_conflicts SET resolved_at=? WHERE id=?').run(now(), String(row.id))
              appliedAlias = true
            } finally { this.companyApplying = false }
          })
        } catch { /* Keep an unresolvable collision visible instead of losing either metric. */ }
        if (appliedAlias) continue
      }
      const local = event.databaseId === 'db_metrics' ? this.getWorkspaceRecord('db_metrics', event.recordId) : undefined
      const observation = event.databaseId === 'observations'
      if (!observation && (!this.matchingPersonalMetric(local, event) || this.companyHead(event.databaseId, event.recordId))) continue
      this.runWorkspaceTransaction(() => {
        this.companyApplying = true
        try {
          if (observation && event.kind === 'observation' && event.record) {
            this.upsert('observations', { ...event.record, id: this.incomingObservationId(event), contributorDeviceId: event.originDeviceId })
          } else if (observation && event.kind === 'observation_delete') {
            this.remove('observations', this.incomingObservationId(event))
          } else if (this.matchingPersonalMetric(local, event) && event.record) {
            this.saveWorkspaceRecord('db_metrics', event.record)
            promoted.add(event.recordId)
          } else return
          this.setCompanyHead(event)
          this.db.prepare('UPDATE company_sync_conflicts SET resolved_at=? WHERE id=?').run(now(), String(row.id))
        } finally { this.companyApplying = false }
      })
    }
    for (const id of promoted) this.publishLocalMetricObservations(id)
  }

  private recordCompanyEvent(kind: CompanyEventKind, databaseId: string, recordId: string, record: EntityRecord | null, resolvedHeadIds?: string[]): void {
    if (this.companyApplying) return
    const originDeviceId = this.companyDeviceId()
    const nextSequence = (this.companyEventCursors()[originDeviceId] ?? 0) + 1
    const canonicalId = databaseId === 'db_metrics' ? this.canonicalCompanyMetricId(recordId) : recordId
    const canonicalRecord = record ? databaseId === 'members' ? record : this.translateCompanyMetricLinks(record, 'canonical') : null
    const event: CompanyEvent = { id: randomUUID(), originDeviceId, sequence: nextSequence, kind, databaseId, recordId: canonicalId,
      baseEventId: this.companyHead(databaseId, canonicalId), record: canonicalRecord, resolvedHeadIds, createdAt: now() }
    this.insertCompanyEvent(event)
    this.setCompanyHead(event)
  }

  companyConflicts(): CompanyConflict[] {
    this.reconcileInitialCompanyConflicts()
    // owner 2026-10-21: no edit conflicts. Anything still open is closed as it is (no record changes) and the list stays empty.
    this.db.prepare('UPDATE company_sync_conflicts SET resolved_at=? WHERE resolved_at IS NULL').run(now())
    if (Date.now() >= 0) return []
    const rows = this.db.prepare('SELECT * FROM company_sync_conflicts WHERE resolved_at IS NULL ORDER BY created_at DESC').all() as Array<Record<string, string | null>>
    return rows.map((row) => ({ id: String(row.id), databaseId: String(row.database_id), recordId: String(row.record_id),
      local: row.local_json ? JSON.parse(row.local_json) as EntityRecord : null,
      incoming: JSON.parse(String(row.incoming_json)) as CompanyEvent, createdAt: String(row.created_at) }))
  }

  resolveCompanyConflict(id: string, choice: 'local' | 'incoming'): void {
    const row = this.db.prepare('SELECT * FROM company_sync_conflicts WHERE id=? AND resolved_at IS NULL').get(id) as Record<string, string | null> | undefined
    if (!row) throw new Error('Company conflict not found.')
    const incoming = JSON.parse(String(row.incoming_json)) as CompanyEvent
    const databaseId = String(row.database_id)
    const recordId = String(row.record_id)
    const localRecordId = databaseId === 'db_metrics' ? this.localCompanyMetricId(recordId) : recordId
    const previousHead = this.companyHead(databaseId, recordId)
    this.runWorkspaceTransaction(() => {
      if (choice === 'incoming') {
        this.companyApplying = true
        try {
          if (incoming.kind === 'record' && incoming.record && databaseId === 'work_blocks') this.saveCompanyWorkBlock(incoming.record)
          else if (incoming.kind === 'record' && incoming.record) this.saveWorkspaceRecord(databaseId, this.translateCompanyMetricLinks(incoming.record, 'local'))
          else if (incoming.kind === 'observation' && incoming.record) this.upsert('observations', this.translateCompanyMetricLinks(incoming.record, 'local'))
          else if (incoming.kind === 'observation_delete') this.remove('observations', recordId)
          else if ((incoming.kind === 'archive' || incoming.kind === 'unshare') && databaseId === 'work_blocks') this.archiveCompanyWorkBlock(recordId)
          else if (incoming.kind === 'archive' || incoming.kind === 'unshare') this.archiveWorkspaceRecord(databaseId, localRecordId)
          this.setCompanyHead(incoming)
        } finally { this.companyApplying = false }
      }
      const selected = databaseId === 'work_blocks' ? this.getCompanyWorkBlock(recordId)
        : databaseId === 'observations' ? this.get('observations', recordId)
        : this.listWorkspaceRecords(databaseId).find((record) => record.id === localRecordId)
      const kind: CompanyEventKind = selected
        ? databaseId === 'observations' ? 'observation' : 'record'
        : databaseId === 'observations' ? 'observation_delete' : 'archive'
      this.recordCompanyEvent(kind, databaseId, localRecordId, selected ?? null, [incoming.id, ...(previousHead ? [previousHead] : [])])
      this.db.prepare('UPDATE company_sync_conflicts SET resolved_at=? WHERE id=?').run(now(), id)
    })
    this.reconcileCompanyGoalRewards()
  }

  applyCompanyEvents(events: CompanyEvent[]): number {
    if (events.length > 5000) throw new Error('Company sync batch is too large.')
    this.reconcileInitialCompanyConflicts()
    this.db.prepare('UPDATE company_sync_conflicts SET resolved_at=? WHERE resolved_at IS NULL').run(now()) // owner 2026-10-21: no edit conflicts
    const priority: Record<string, number> = { members: -1, db_metrics: 0, db_goals: 1, db_input_goals: 2, db_projects: 3, db_tasks: 4, db_war_notes: 5, observations: 6 }
    let applied = 0
    const appliedRecords: Array<{ databaseId: string; recordId: string }> = []
    const promotedMetrics = new Set<string>()
    const result = this.runWorkspaceTransaction(() => {
      this.companyApplying = true
      try {
        for (const event of [...events].sort((a, b) => (priority[a.databaseId] ?? 9) - (priority[b.databaseId] ?? 9) || a.originDeviceId.localeCompare(b.originDeviceId) || a.sequence - b.sequence)) {
          if (!event || !event.id || !event.originDeviceId || !Number.isInteger(event.sequence)
            || ![...COMPANY_DATABASE_IDS, 'observations', 'work_blocks', 'members'].includes(event.databaseId as typeof COMPANY_DATABASE_IDS[number])
            || !['record', 'unshare', 'archive', 'observation', 'observation_delete'].includes(event.kind)) continue
          const exists = this.db.prepare('SELECT 1 FROM company_sync_events WHERE id=?').get(event.id)
          if (exists) continue
          if (event.databaseId === 'members') {
            const name = typeof event.record?.displayName === 'string' ? event.record.displayName.trim().replace(/\s+/g, ' ') : ''
            const revision = Number(event.record?.revision)
            if (event.kind !== 'record' || event.recordId !== event.record?.id || !name || name.length > 40 || /[\x00-\x1f\x7f]/.test(name) || !Number.isInteger(revision) || revision < 1) continue
            const headId = this.companyHead('members', event.recordId)
            const headRow = headId ? this.db.prepare('SELECT payload_json FROM company_sync_events WHERE id=?').get(headId) as { payload_json: string } | undefined : undefined
            const head = headRow ? JSON.parse(headRow.payload_json) as CompanyEvent : undefined
            this.insertCompanyEvent(event)
            const headRevision = Number(head?.record?.revision ?? 0)
            if (!head || revision > headRevision || revision === headRevision && event.id > head.id) {
              this.db.prepare(`INSERT INTO company_sync_members(device_id,device_name,display_name,role,last_seen_at) VALUES (?,?,?,?,?)
                ON CONFLICT(device_id) DO UPDATE SET display_name=excluded.display_name`)
                .run(event.recordId, name, name, 'editor', now())
              this.setCompanyHead(event)
              applied += 1
            }
            continue
          }
          this.ensureCompanyMetricAlias(event)
          const observationEvent = event.databaseId === 'observations'
          const currentHead = observationEvent ? null : this.companyHead(event.databaseId, event.recordId)
          const localRecordId = event.databaseId === 'db_metrics' ? this.localCompanyMetricId(event.recordId) : event.recordId
          const localRecord = event.record ? this.translateCompanyMetricLinks(event.record, 'local') : null
          const local = event.databaseId === 'work_blocks' ? this.getCompanyWorkBlock(event.recordId)
            : observationEvent ? this.get('observations', this.incomingObservationId(event)) : this.getWorkspaceRecord(event.databaseId, localRecordId)
          const promoteMetric = !currentHead && localRecordId === event.recordId && this.matchingPersonalMetric(local, event)
          const collidesWithLocal = !observationEvent && !promoteMetric && !currentHead && local && event.kind === 'record' && !recordsEqual(local, localRecord)
          if (collidesWithLocal || !observationEvent && currentHead !== event.baseEventId && (currentHead || event.baseEventId) && !(currentHead && event.resolvedHeadIds?.includes(currentHead))) {
            // owner 2026-10-21: no edit conflicts. Same content: just take it. Otherwise the newer edit wins; every Self
            // compares the same two events, so they all keep the same version. Nobody is asked to pick one.
            const headRow = currentHead ? this.db.prepare('SELECT payload_json FROM company_sync_events WHERE id=?').get(currentHead) as { payload_json: string } | undefined : undefined
            const head = headRow ? JSON.parse(headRow.payload_json) as CompanyEvent : undefined
            const same = Boolean(local && localRecord && recordsEqual(withoutDeviceFields(local), withoutDeviceFields(localRecord)))
            const incomingWins = same || !head || event.createdAt > head.createdAt || (event.createdAt === head.createdAt && event.id > head.id)
            this.insertCompanyEvent(event)
            if (!incomingWins || !(event.kind === 'record' && localRecord?.companyScope === 'company') && !['archive', 'unshare'].includes(event.kind)) continue
            const merged = event.kind === 'record' && localRecord && local ? { ...localRecord, ...deviceFields(local) } : localRecord
            try {
              if (event.kind === 'record' && merged && event.databaseId === 'work_blocks') this.saveCompanyWorkBlock(merged)
              else if (event.kind === 'record' && merged) this.saveWorkspaceRecord(event.databaseId, merged)
              else if (event.databaseId === 'work_blocks') this.archiveCompanyWorkBlock(event.recordId)
              else this.archiveWorkspaceRecord(event.databaseId, localRecordId)
              this.setCompanyHead(event)
              if (event.kind === 'record' && event.databaseId !== 'work_blocks') appliedRecords.push({ databaseId: event.databaseId, recordId: localRecordId })
              applied += 1
            } catch { /* keep this Self's version; the next edit on either side syncs again */ }
            continue
          }
          try {
            if (event.kind === 'record' && localRecord?.companyScope === 'company' && event.databaseId === 'work_blocks') this.saveCompanyWorkBlock(localRecord)
            else if (event.kind === 'record' && localRecord?.companyScope === 'company') this.saveWorkspaceRecord(event.databaseId, localRecord)
            else if (event.kind === 'observation' && localRecord) this.upsert('observations', { ...localRecord, id: this.incomingObservationId(event), contributorDeviceId: event.originDeviceId })
            else if (event.kind === 'observation_delete') this.remove('observations', this.incomingObservationId(event))
            else if ((event.kind === 'archive' || event.kind === 'unshare') && event.databaseId === 'work_blocks') this.archiveCompanyWorkBlock(event.recordId)
            else if (event.kind === 'archive' || event.kind === 'unshare') this.archiveWorkspaceRecord(event.databaseId, localRecordId)
            else continue
            this.insertCompanyEvent(event)
            this.setCompanyHead(event)
            if (promoteMetric) promotedMetrics.add(event.recordId)
            if (event.kind === 'record' && event.databaseId !== 'work_blocks') appliedRecords.push({ databaseId: event.databaseId, recordId: localRecordId })
            applied += 1
          } catch {
            this.insertCompanyEvent(event) // owner 2026-10-21: no conflict list; this Self keeps its version
          }
        }
        for (const { databaseId, recordId } of appliedRecords) {
          const record = this.getWorkspaceRecord(databaseId, recordId)
          const definition = this.get('workspaceDatabases', databaseId) as WorkspaceDatabase | undefined
          if (!record || !definition) continue
          const cleaned = { ...record }
          let disconnected = false
          for (const property of definition.properties) {
            if (property.type !== 'relation' || !COMPANY_DATABASE_IDS.includes(property.relationDatabaseId as typeof COMPANY_DATABASE_IDS[number])) continue
            const value = record[property.id]
            const available = this.relationIds(value).filter((relatedId) => Boolean(this.getWorkspaceRecord(String(property.relationDatabaseId), relatedId)))
            if (available.length === this.relationIds(value).length) continue
            cleaned[property.id] = Array.isArray(value) ? available : available[0]
            disconnected = true
          }
          // An older client may have sent links to personal-only records. Keep
          // the shared item, but never fail the whole sync or expose those links.
          if (disconnected) this.saveWorkspaceRecord(databaseId, cleaned)
        }
      } finally { this.companyApplying = false }
      return applied
    })
    for (const id of promotedMetrics) this.publishLocalMetricObservations(id)
    if (result) this.reconcileCompanyGoalRewards()
    return result
  }

  getUniversalGodMode(): UniversalGodModeState {
    const inactive: UniversalGodModeState = { active: false, nonFocusLabelIds: [] }
    try {
      const stored = JSON.parse(this.getSetting(UNIVERSAL_GOD_MODE_KEY) ?? 'null') as Partial<StoredUniversalGodModeState> | null
      const startedAt = stored?.startedAt ? new Date(stored.startedAt) : undefined
      const targetKind = stored?.targetKind
      const targetId = stored?.targetId?.trim()
      if (!startedAt || !Number.isFinite(startedAt.getTime()) || !['input_goal', 'daily_kpi'].includes(String(targetKind)) || !targetId) {
        if (stored) {
          this.deleteSetting(UNIVERSAL_GOD_MODE_KEY)
          this.godModeBlockedLabelId = undefined
          this.pendingGodModeBlock = undefined
        }
        return inactive
      }
      const nonFocusLabelIds = Array.isArray(stored?.nonFocusLabelIds)
        ? stored.nonFocusLabelIds.filter((id): id is string => typeof id === 'string')
        : []
      return {
        active: true,
        startedAt: startedAt.toISOString(),
        targetKind: targetKind as UniversalGodModeState['targetKind'],
        targetId,
        targetTitle: stored?.targetTitle?.trim() || 'Assigned target',
        nonFocusLabelIds,
        exitDifficulty: [1, 2, 3].includes(Number(stored?.exitDifficulty)) ? Number(stored?.exitDifficulty) as 1 | 2 | 3 : 1
      }
    } catch {
      this.deleteSetting(UNIVERSAL_GOD_MODE_KEY)
      return inactive
    }
  }

  startUniversalGodMode(target: UniversalGodModeTarget, at = new Date(), exitPassword?: string): UniversalGodModeState {
    if (!target || !['input_goal', 'daily_kpi'].includes(target.kind) || !target.id?.trim() || !target.title?.trim()) throw new Error('Universal GOD MODE needs an Input Goal or daily KPI.')
    const targetExists = target.kind === 'input_goal'
      ? Boolean(this.getWorkspaceRecord('db_input_goals', target.id))
      : Boolean(this.getWorkspaceRecord('db_metrics', target.id))
    if (!targetExists) throw new Error('The assigned GOD MODE target no longer exists.')
    const settings = this.getTimeTrackingSettings()
    if (!settings.watcherEnabled) throw new Error('Universal GOD MODE requires Activity Tracking to be enabled.')
    if (!settings.nonFocusLabelIds.length) throw new Error('Universal GOD MODE requires at least one Non-Focus Category.')
    if (this.getUniversalGodMode().active) throw new Error('Universal GOD MODE is already active.')
    const exitDifficulty = settings.godModeExitDifficulty
    if (exitDifficulty === 3 && (typeof exitPassword !== 'string' || exitPassword.length !== 20)) {
      throw new Error('Level 3 GOD MODE requires the generated 20-character exit password.')
    }
    const exitPasswordSalt = exitDifficulty === 3 ? randomUUID() : undefined
    const storedState: StoredUniversalGodModeState = {
      active: true,
      startedAt: at.toISOString(),
      targetKind: target.kind,
      targetId: target.id.trim(),
      targetTitle: target.title.trim(),
      nonFocusLabelIds: [...settings.nonFocusLabelIds],
      exitDifficulty,
      exitPasswordSalt,
      exitPasswordHash: exitDifficulty === 3 && exitPasswordSalt ? godModePasswordHash(exitPassword!, exitPasswordSalt) : undefined
    }
    this.setSetting(UNIVERSAL_GOD_MODE_KEY, JSON.stringify(storedState))
    this.godModeBlockedLabelId = undefined
    this.pendingGodModeBlock = undefined
    return this.getUniversalGodMode()
  }

  endUniversalGodMode(challenge: UniversalGodModeExitChallenge = {}): UniversalGodModeState {
    const state = this.getUniversalGodMode()
    if (!state.active) return state
    const difficulty = state.exitDifficulty ?? 1
    if (difficulty === 1 && challenge.confirmation?.trim().toUpperCase() !== 'GIVE UP') {
      throw new Error('Type GIVE UP exactly to abandon GOD MODE.')
    }
    if (difficulty >= 2 && godModeReflectionSentenceCount(challenge.reflection ?? '') < 10) {
      throw new Error('GOD MODE requires ten complete manually typed sentences before you can give up.')
    }
    if (difficulty === 3) {
      const stored = JSON.parse(this.getSetting(UNIVERSAL_GOD_MODE_KEY) ?? '{}') as Partial<StoredUniversalGodModeState>
      if (!stored.exitPasswordHash || !stored.exitPasswordSalt || typeof challenge.password !== 'string') {
        throw new Error('The Level 3 exit password is required.')
      }
      const expected = Buffer.from(stored.exitPasswordHash, 'hex')
      const received = Buffer.from(godModePasswordHash(challenge.password, stored.exitPasswordSalt), 'hex')
      if (expected.length !== received.length || !timingSafeEqual(expected, received)) {
        throw new Error('The Level 3 exit password is incorrect.')
      }
    }
    return this.clearUniversalGodMode()
  }

  completeUniversalGodMode(): UniversalGodModeState {
    const completed = this.getUniversalGodMode()
    const result = this.clearUniversalGodMode()
    if (completed.active) {
      const date = localDateKey()
      this.ensureProgressionMigration()
      const areaId = completed.targetKind === 'input_goal'
        ? this.resolveAreaId('db_input_goals', String(completed.targetId ?? ''))
        : completed.targetKind === 'daily_kpi'
          ? this.resolveAreaId('db_metrics', String(completed.targetId ?? ''))
          : DEFAULT_AREA_ID
      this.awardProgressionSource('god_mode', `god_mode:${date}`, date, `GOD MODE clear: ${completed.targetTitle ?? 'assigned target'}`, undefined, { areaWeights: { [areaId]: 1 } })
    }
    return result
  }

  private clearUniversalGodMode(): UniversalGodModeState {
    this.deleteSetting(UNIVERSAL_GOD_MODE_KEY)
    this.godModeBlockedLabelId = undefined
    this.pendingGodModeBlock = undefined
    return { active: false, nonFocusLabelIds: [] }
  }

  isGodModeEnforced(): boolean {
    const active = this.activeFocusSession()
    return (active?.status === 'running' && active.godMode === true) || this.getUniversalGodMode().active
  }

  private migrate(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
      );
    `)
    const appliedRows = this.db.prepare('SELECT version FROM schema_migrations').all() as Array<{ version: number }>
    const applied = new Set(appliedRows.map((row) => row.version))
    for (const migration of migrations) {
      if (applied.has(migration.version)) continue
      this.db.exec('BEGIN IMMEDIATE')
      try {
        this.db.exec(migration.sql)
        this.db.prepare('INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)').run(migration.version, now())
        this.db.exec('COMMIT')
      } catch (error) {
        this.db.exec('ROLLBACK')
        throw error
      }
    }
  }

  migrationCount(): number {
    const row = this.db.prepare('SELECT COUNT(*) AS count FROM schema_migrations').get() as { count: number }
    return row.count
  }

  private scheduleAuditRetention(delayMs = 250): void {
    if (this.closed || this.getSetting(AUDIT_RETENTION_KEY) === 'complete') return
    if (this.auditRetentionBoundary === undefined) {
      const row = this.db.prepare(
        `SELECT MIN(rowid) AS boundary FROM (
           SELECT rowid FROM ${ENTITY_TABLES.auditEvents}
           ORDER BY rowid DESC LIMIT ${AUDIT_RETENTION_LIMIT}
         )`
      ).get() as { boundary?: number | null }
      this.auditRetentionBoundary = Number(row?.boundary ?? 0)
    }
    this.auditCleanupTimer = setTimeout(() => this.runAuditRetentionBatch(), delayMs)
    this.auditCleanupTimer.unref()
  }

  private runAuditRetentionBatch(): void {
    if (this.closed) return
    const boundary = this.auditRetentionBoundary ?? 0
    const cutoff = new Date(Date.now() - AUDIT_RETENTION_DAYS * 86_400_000).toISOString()
    const result = this.db.prepare(
      `DELETE FROM ${ENTITY_TABLES.auditEvents}
       WHERE rowid IN (
         SELECT rowid FROM ${ENTITY_TABLES.auditEvents}
         WHERE rowid < ?
           AND (
             created_at < ?
             OR COALESCE(json_extract(data_json, '$.type'), '') LIKE 'entity_%'
           )
         ORDER BY rowid ASC
         LIMIT 10000
       )`
    ).run(boundary, cutoff)
    if (Number(result.changes) > 0) {
      this.scheduleAuditRetention(25)
      return
    }
    this.setSetting(AUDIT_RETENTION_KEY, 'complete')
    this.setSetting(AUDIT_COMPACTION_PENDING_KEY, '1')
    this.db.exec('PRAGMA wal_checkpoint(PASSIVE); PRAGMA optimize;')
  }

  /**
   * Explicit maintenance hook. Retention runs incrementally after startup;
   * VACUUM is intentionally opt-in because it can take time on a large file.
   */
  compactDatabase(): void {
    this.db.exec('PRAGMA wal_checkpoint(TRUNCATE); VACUUM; PRAGMA optimize;')
    this.setSetting(AUDIT_COMPACTION_PENDING_KEY, '0')
  }

  seed(doctrineDirectory: string): void {
    const seeded = this.getSetting('seeded')
    if (!seeded) {
      this.importPreset({
        ...defaultPreset,
        levels: [],
        missions: [],
        identityVotes: defaultPreset.identityVotes
          .filter((identity) => Array.isArray(identity.metricIds) && identity.metricIds.length > 0)
          .map((identity) => ({ ...identity, projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: [] })),
        rules: defaultPreset.rules.filter((rule) => !RETIRED_RULE_ACTION_TYPES.has(rule.actionType)),
        dashboardWidgets: defaultPreset.dashboardWidgets.filter((widget) =>
          !RETIRED_DASHBOARD_WIDGET_TYPES.has(widget.type)
        )
      })
      this.setSetting('timezone', Intl.DateTimeFormat().resolvedOptions().timeZone)
      this.setSetting('openai_model', 'gpt-5.5')
      this.setSetting('seeded', '1')
      this.seedInitialRecords()
    }
    if (this.getSetting('command_widgets_version') !== '2') {
      for (const widget of defaultPreset.dashboardWidgets.filter((candidate) =>
        !RETIRED_DASHBOARD_WIDGET_TYPES.has(candidate.type)
      )) {
        if (!this.get('dashboardWidgets', widget.id)) this.upsert('dashboardWidgets', widget as EntityRecord)
      }
      this.setSetting('command_widgets_version', '2')
    }
    if (!this.list('workspaces').length) this.installWorkspaceTemplate('template_general')
    this.ensureReferencedDomains()
    this.ensureFitnessTrackingMetrics()
    this.ensureWorkspaceClone()
    this.retireIncorrectBodyCompositionMetrics()
    this.ensureAreasWorkspace()
    this.repairDeletedMetricLinks()
    this.ensureTimeTrackingWorkspace()
    this.archiveLegacyWorkspaceSurfaces()
    this.ensureHudProgressionPreference()
    this.seedDoctrine(doctrineDirectory)
    this.repairLegacyKpiAreaXp()
  }

  /** Add new built-in Fitness measurements without replacing user-edited metrics. */
  private ensureFitnessTrackingMetrics(): void {
    for (const metricId of FITNESS_BODY_COMPOSITION_METRIC_IDS) {
      if (this.get('metrics', metricId)) continue
      const definition = defaultPreset.metrics.find((metric) => metric.id === metricId)
      if (definition) this.upsert('metrics', definition as EntityRecord)
    }
  }

  /** Retire short-lived incorrect body measurements without deleting their historical data. */
  private retireIncorrectBodyCompositionMetrics(): void {
    const retiredMetrics = [
      ['waist_to_height_ratio', 'Waist-to-height ratio'],
      ['shoulder_circumference_cm', 'Shoulders'],
      ['shoulder_to_waist_ratio', 'V-taper ratio']
    ] as const
    for (const [metricId, expectedName] of retiredMetrics) {
      const metric = this.get('metrics', metricId)
      if (metric && String(metric.name ?? '') === expectedName && metric.active !== false) {
        this.quietUpdate('metrics', metricId, { active: false, archived: true })
      }
      const wrapperId = `db_metrics:${metricId}`
      const wrapper = this.get('workspaceRecords', wrapperId)
      const values = wrapper?.values && typeof wrapper.values === 'object' ? wrapper.values as Record<string, unknown> : undefined
      if (wrapper && String(values?.title ?? '') === expectedName && wrapper.archived !== true) {
        this.quietUpdate('workspaceRecords', wrapperId, { archived: true })
      }
    }
  }

  private ensureHudProgressionPreference(): void {
    try {
      const preferences = JSON.parse(this.getSetting(HUD_PREFERENCES_STORAGE_KEY) ?? '{}') as Record<string, unknown>
      let changed = false
      if (typeof preferences.showProgressionRail !== 'boolean') {
        preferences.showProgressionRail = true
        changed = true
      }
      if (typeof preferences.showHealthRail !== 'boolean') {
        preferences.showHealthRail = true
        changed = true
      }
      if (typeof preferences.rewardSoundsEnabled !== 'boolean') {
        preferences.rewardSoundsEnabled = true
        changed = true
      }
      if (changed) this.setSetting(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify(preferences))
    } catch {
      this.setSetting(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ showProgressionRail: true, showHealthRail: true, rewardSoundsEnabled: true }))
    }
  }

  /** Hide retired surfaces without deleting their schemas, records, or history. */
  private archiveLegacyWorkspaceSurfaces(): void {
    for (const database of this.list('workspaceDatabases')) {
      if (!LEGACY_WORKSPACE_DATABASE_IDS.has(database.id) || database.archived === true) continue
      this.quietUpdate('workspaceDatabases', database.id, { archived: true })
    }
    const retiredPageTitles = /^(Habits|Daily Workflow|Missions|Drift|Reviews|Coach|Belief Court|Trials|Sacrifice Leaks|SOP Library|Business Metrics)$/i
    for (const page of this.list('workspacePages')) {
      const databaseId = typeof page.databaseId === 'string' ? page.databaseId : ''
      if (!LEGACY_WORKSPACE_DATABASE_IDS.has(databaseId) && !retiredPageTitles.test(String(page.title ?? ''))) continue
      if (page.archived !== true || page.favorite === true) this.quietUpdate('workspacePages', page.id, { archived: true, favorite: false })
    }
    for (const block of this.list('pageBlocks')) {
      const content = block.content && typeof block.content === 'object' ? block.content as Record<string, unknown> : {}
      if (LEGACY_WORKSPACE_DATABASE_IDS.has(String(content.databaseId ?? '')) && block.archived !== true) {
        this.quietUpdate('pageBlocks', block.id, { archived: true })
      }
    }
    for (const view of this.list('savedViews')) {
      if (LEGACY_WORKSPACE_DATABASE_IDS.has(String(view.databaseId ?? '')) && view.archived !== true) {
        this.quietUpdate('savedViews', view.id, { archived: true })
      }
    }
    for (const template of this.list('workflowTemplates')) {
      if (template.active !== false) this.quietUpdate('workflowTemplates', template.id, { active: false, archived: true })
    }
    for (const widget of this.list('dashboardWidgets')) {
      if (RETIRED_DASHBOARD_WIDGET_TYPES.has(String(widget.type)) && widget.active !== false) this.quietUpdate('dashboardWidgets', widget.id, { active: false })
    }
    for (const level of this.list('levels')) {
      if (level.active !== false) this.quietUpdate('levels', level.id, { active: false, archived: true })
    }
    for (const mission of this.list('missionTemplates')) {
      if (mission.active !== false) this.quietUpdate('missionTemplates', mission.id, { active: false, archived: true })
    }
    for (const rule of this.list('rules')) {
      if (RETIRED_RULE_ACTION_TYPES.has(String(rule.actionType)) && rule.active !== false) {
        this.quietUpdate('rules', rule.id, { active: false, archived: true })
      }
    }
    const taskCalendar = this.get('calendarSources', 'calendar_source_tasks')
    if (taskCalendar && taskCalendar.active !== false) this.quietUpdate('calendarSources', taskCalendar.id, { active: false, archived: true })
  }

  /**
   * Older/custom metric records can outlive the domain they were assigned to.
   * Workspace mirroring validates those references, so repair the missing domain
   * before any startup synchronization tries to mirror the record again.
   */
  private ensureReferencedDomains(): void {
    const existingDomainIds = new Set(this.list('domains').map((domain) => String(domain.id)))
    const referencedDomainIds = new Set<string>()
    for (const entity of ['metrics', 'identityVotes', 'standards', 'missionTemplates'] as const) {
      for (const record of this.list(entity)) {
        const domainId = typeof record.domainId === 'string' ? record.domainId.trim() : ''
        if (domainId) referencedDomainIds.add(domainId)
      }
    }
    for (const databaseId of ['db_metrics', 'db_identity_votes', 'db_standards', 'db_mission_templates']) {
      if (!this.get('workspaceDatabases', databaseId)) continue
      for (const record of this.listWorkspaceRecords(databaseId)) {
        const domainId = typeof record.domainId === 'string' ? record.domainId.trim() : ''
        if (domainId) referencedDomainIds.add(domainId)
      }
    }

    let sortOrder = this.list('domains').reduce((maximum, domain) => Math.max(maximum, Number(domain.sortOrder ?? 0)), 0)
    for (const domainId of referencedDomainIds) {
      if (existingDomainIds.has(domainId)) continue
      sortOrder += 1
      const name = domainId
        .replace(/[_-]+/g, ' ')
        .replace(/\b\w/g, (character) => character.toUpperCase())
      this.upsert('domains', {
        id: domainId,
        name: name || 'Custom',
        description: 'Automatically restored for existing records.',
        color: '#8b7cf6',
        icon: 'circle',
        sortOrder,
        active: true
      })
      existingDomainIds.add(domainId)
    }
  }

  private ensureTimeTrackingWorkspace(): void {
    const workspaceId = String(this.getSetting('active_workspace_id') ?? 'workspace_primary')
    const definitions: WorkspaceDatabase[] = [
      {
        id: 'db_time_labels',
        workspaceId,
        name: 'Time labels',
        icon: 'tag',
        color: '#8b7cf6',
        systemType: 'time_labels',
        archived: false,
        sortOrder: 30,
        properties: [
          { id: 'title', name: 'Label', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'description', name: 'Description', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'color', name: 'Color', type: 'text', required: true, protected: false, options: [], config: {} },
          { id: 'focusClass', name: 'Focus class', type: 'select', required: true, protected: false, options: ['focus', 'neutral', 'distracting'], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Archived'], config: {} }
        ]
      },
      {
        id: 'db_time_sessions',
        workspaceId,
        name: 'Planned sessions',
        icon: 'clock',
        color: '#8b7cf6',
        systemType: 'time_sessions',
        archived: false,
        sortOrder: 31,
        properties: [
          { id: 'title', name: 'Session', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'description', name: 'Description', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'labelId', name: 'Label', type: 'relation', relationDatabaseId: 'db_time_labels', required: false, protected: false, options: [], config: {} },
          { id: 'scheduledStart', name: 'Start', type: 'date_range', required: true, protected: false, options: [], config: { semanticRole: 'scheduled_start' } },
          { id: 'scheduledEnd', name: 'End', type: 'date_range', required: true, protected: false, options: [], config: { semanticRole: 'scheduled_end' } },
          { id: 'targetMinutes', name: 'Target minutes', type: 'duration', required: true, protected: false, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Planned', 'Completed', 'Cancelled'], config: { semanticOptions: { Completed: 'completed' } } }
        ]
      }
    ]
    for (const definition of definitions) {
      const existing = this.get('workspaceDatabases', definition.id) as unknown as WorkspaceDatabase | undefined
      if (!existing) {
        this.saveWorkspaceDatabase(definition)
        continue
      }
      const retained = definition.id === 'db_time_sessions'
        ? existing.properties.filter((property) => property.id !== 'taskId')
        : existing.properties
      const missing = definition.properties.filter((property) => !retained.some((candidate) => candidate.id === property.id))
      if (missing.length || retained.length !== existing.properties.length || existing.archived) {
        this.saveWorkspaceDatabase({ ...existing, archived: false, properties: [...retained, ...missing] })
      }
    }
    const labels: TimeLabel[] = [
      { id: 'time_label_deep_work', title: 'Deep Work', description: 'Focused creation and problem-solving.', color: '#8b7cf6', focusClass: 'focus', active: true },
      { id: 'time_label_code', title: 'Code', description: 'Programming, debugging, and technical implementation.', color: '#7186b8', focusClass: 'focus', active: true },
      { id: 'time_label_writing', title: 'Writing', description: 'Documents, scripts, proposals, and long-form content.', color: '#7b80aa', focusClass: 'focus', active: true },
      { id: 'time_label_research', title: 'Research', description: 'Investigation, reading, and synthesis.', color: '#708e9e', focusClass: 'focus', active: true },
      { id: 'time_label_design', title: 'Design', description: 'Visual, product, and systems design.', color: '#8576a3', focusClass: 'focus', active: true },
      { id: 'time_label_product', title: 'Product', description: 'Product planning and execution.', color: '#6f839e', focusClass: 'focus', active: true },
      { id: 'time_label_marketing', title: 'Marketing', description: 'Campaigns, content, and distribution.', color: '#8b7893', focusClass: 'focus', active: true },
      { id: 'time_label_meetings', title: 'Meetings', description: 'Calls, syncs, and live collaboration.', color: '#7894c8', focusClass: 'neutral', active: true },
      { id: 'time_label_admin', title: 'Admin', description: 'Organization and operational maintenance.', color: '#72788a', focusClass: 'focus', active: true },
      { id: 'time_label_email', title: 'Email', description: 'Reading and writing email.', color: '#737d91', focusClass: 'focus', active: true },
      { id: 'time_label_messaging', title: 'Messaging', description: 'Work chat and asynchronous communication.', color: '#707f8d', focusClass: 'focus', active: true },
      { id: 'time_label_video_conferencing', title: 'Video Conferencing', description: 'Video calls and virtual meetings.', color: '#74869a', focusClass: 'neutral', active: true },
      { id: 'time_label_learning', title: 'Learning', description: 'Courses, tutorials, and deliberate skill development.', color: '#738c8a', focusClass: 'focus', active: true },
      { id: 'time_label_task_management', title: 'Task Management', description: 'Planning, prioritizing, and reviewing work.', color: '#777f91', focusClass: 'focus', active: true },
      { id: 'time_label_finance', title: 'Finance', description: 'Accounting, budgets, and financial operations.', color: '#74887c', focusClass: 'focus', active: true },
      { id: 'time_label_customer_support', title: 'Customer Support', description: 'Helping customers and resolving issues.', color: '#6f8587', focusClass: 'focus', active: true },
      { id: 'time_label_sales', title: 'Sales', description: 'Prospecting, demos, and commercial follow-up.', color: '#867c78', focusClass: 'focus', active: true },
      { id: 'time_label_personal', title: 'Personal', description: 'Intentional personal activity.', color: '#777785', focusClass: 'focus', active: true },
      { id: 'time_label_entertainment', title: 'Entertainment', description: 'Passive entertainment and leisure media.', color: '#756d7e', focusClass: 'focus', active: true },
      { id: 'time_label_gaming', title: 'Gaming', description: 'Video games and game launchers.', color: '#716b7d', focusClass: 'focus', active: true },
      { id: 'time_label_shopping', title: 'Shopping', description: 'Shopping and product browsing.', color: '#7d7076', focusClass: 'focus', active: true },
      { id: 'time_label_social_media', title: 'Social Media', description: 'Social feeds and social networking.', color: '#776d78', focusClass: 'focus', active: true },
      { id: 'time_label_browsing', title: 'Browsing', description: 'General categorized web browsing.', color: '#6f7784', focusClass: 'focus', active: true },
      { id: 'time_label_utility', title: 'Utility', description: 'System tools and short utility work.', color: '#6e7480', focusClass: 'focus', active: true },
      { id: 'time_label_break', title: 'Break', description: 'Intentional rest and recovery.', color: '#5e6675', focusClass: 'neutral', active: true },
      { id: 'time_label_do_not_track', title: 'Do Not Track', description: 'Activity intentionally excluded from focus scoring.', color: '#5f646d', focusClass: 'neutral', active: true },
      { id: 'time_label_uncategorized', title: 'Uncategorized', description: 'A category for explicitly mapped activity awaiting review.', color: '#686d78', focusClass: 'focus', active: true }
    ]
    for (const label of labels) {
      if (!this.getWorkspaceRecord('db_time_labels', label.id)) {
        this.saveWorkspaceRecord('db_time_labels', {
          ...label,
          status: 'Active'
        })
      }
    }
    if (!this.getSetting('time_tracking_settings_v1')) {
      this.setSetting('time_tracking_settings_v1', JSON.stringify({
        watcherEnabled: true,
        trackingPaused: false,
        automaticTrackingEnabled: true,
        autoStartThresholdSeconds: 180,
        automaticCountdownEnabled: false,
        automaticCountdownMinutes: 60,
        autoStopGraceSeconds: 300,
        nonFocusLabelIds: ['time_label_entertainment', 'time_label_gaming', 'time_label_shopping', 'time_label_social_media'],
        distractionBlockerMode: 'off',
        distractionLabelIds: [],
        distractionThresholdSeconds: 30,
        idleThresholdSeconds: 300,
        persistWindowTitles: true,
        persistFullUrls: true,
        godModeExitDifficulty: 1
      } satisfies TimeTrackingSettings))
    }
    this.setSetting('time_tracking_workspace_version', '1')
  }

  /**
   * Areas are intentionally a thin ownership layer over the existing system.
   * A missing Area always means Work, so this migration cannot reclassify or
   * hide any legacy evidence.
   */
  private ensureAreasWorkspace(): void {
    const workspaceId = String(this.getSetting('active_workspace_id') ?? 'workspace_primary')
    const definition: WorkspaceDatabase = {
      id: 'db_areas', workspaceId, name: 'Areas', icon: 'layers', color: '#8b7cf6',
      systemType: 'areas', archived: false, sortOrder: 13,
      properties: [
        { id: 'title', name: 'Area', type: 'title', required: true, protected: true, options: [], config: {} },
        { id: 'kind', name: 'Type', type: 'select', required: true, protected: false, options: ['work', 'fitness', 'hobby', 'custom'], config: {} },
        { id: 'color', name: 'Color', type: 'text', required: true, protected: false, options: [], config: {} },
        { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Archived'], config: {} },
        { id: 'sortOrder', name: 'Order', type: 'number', required: false, protected: false, options: [], config: {} }
      ]
    }
    const existing = this.get('workspaceDatabases', definition.id) as unknown as WorkspaceDatabase | undefined
    if (!existing) this.saveWorkspaceDatabase(definition)
    else {
      const properties = [...existing.properties]
      for (const property of definition.properties) if (!properties.some((candidate) => candidate.id === property.id)) properties.push(property)
      this.saveWorkspaceDatabase({ ...existing, archived: false, properties })
    }
    for (const area of BUILT_IN_AREAS) {
      if (this.getWorkspaceRecord('db_areas', area.id)) continue
      this.saveWorkspaceRecord('db_areas', { ...area, status: 'Active', active: true })
    }
    const relation = { id: 'areaId', name: 'Area', type: 'relation' as const, relationDatabaseId: 'db_areas', required: false, protected: false, options: [], config: { multiple: false } }
    // Areas are chosen only on meaningful containers. Metrics inherit the Area
    // from the Input Goal/Goal that owns them, so users never tag the same thing
    // twice. Floors and Identities remain independently assignable.
    for (const databaseId of ['db_goals', 'db_input_goals', 'db_floors', 'db_identity_votes']) {
      const database = this.get('workspaceDatabases', databaseId) as unknown as WorkspaceDatabase | undefined
      if (!database || database.properties.some((property) => property.id === 'areaId')) continue
      const statusIndex = database.properties.findIndex((property) => property.id === 'status')
      const properties = [...database.properties]
      properties.splice(statusIndex >= 0 ? statusIndex + 1 : Math.min(2, properties.length), 0, relation)
      this.saveWorkspaceDatabase({ ...database, properties })
    }
    const metricsDatabase = this.get('workspaceDatabases', 'db_metrics') as unknown as WorkspaceDatabase | undefined
    if (metricsDatabase?.properties.some((property) => property.id === 'areaId')) {
      this.saveWorkspaceDatabase({
        ...metricsDatabase,
        properties: metricsDatabase.properties.filter((property) => property.id !== 'areaId')
      })
    }
  }

  private areaRecord(areaId: unknown): EntityRecord {
    const id = typeof areaId === 'string' && areaId.trim() ? areaId.trim() : DEFAULT_AREA_ID
    return this.getWorkspaceRecord('db_areas', id)
      ?? this.getWorkspaceRecord('db_areas', DEFAULT_AREA_ID)
      ?? { id: DEFAULT_AREA_ID, title: 'Work', kind: 'work', color: '#8b7cf6', status: 'Active' }
  }

  isAreaAvailable(areaId: string): boolean {
    const wrapper = this.get('workspaceRecords', `db_areas:${areaId}`)
    const values = wrapper?.values as EntityRecord | undefined
    return Boolean(wrapper && !wrapper.archived && values && values.active !== false && values.status !== 'Archived')
  }

  private assertAreaRemovable(areaId: string): void {
    if (areaId === DEFAULT_AREA_ID) throw new Error('Work is the default Area and cannot be deleted. You can rename it.')
    const linked = ['db_goals', 'db_input_goals', 'db_floors', 'db_identity_votes']
      .flatMap((databaseId) => this.listWorkspaceRecords(databaseId))
      .filter((record) => this.relationIds(record.areaId).includes(areaId))
    const rewards = this.list('rewardCatalog').filter((reward) => reward.requiredAreaId === areaId)
    const names = [...linked, ...rewards].map((record) => String(record.title ?? record.name ?? record.id))
    if (names.length) throw new Error(`Reassign or clear this Area on ${names.slice(0, 3).join(', ')}${names.length > 3 ? ` and ${names.length - 3} more` : ''} before deleting it. Goals and reward locks are kept safe.`)
    if (this.list('focusSessions').some((session) => session.areaId === areaId
      && (['running', 'paused'].includes(String(session.status)) || session.completionReviewPending === true))) {
      throw new Error('Finish this Area’s timer and its completion check-in before deleting it.')
    }
  }

  getMorningRoutine(date = localDateKey()): MorningRoutineOverview {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date + 'T12:00:00'))) throw new Error('Invalid routine date.')
    const items = (this.list('morningRoutineItems') as unknown as MorningRoutineItem[])
      .filter((item) => !(item as unknown as EntityRecord).archived)
      .sort((a, b) => a.sortOrder - b.sortOrder || a.title.localeCompare(b.title))
    const checks = (this.list('morningRoutineLogs') as unknown as MorningRoutineCheck[]).filter((log) => log.date === date)
    if (date === localDateKey()) {
      const weekday = new Date(date + 'T12:00:00').getDay()
      for (const item of items.filter((candidate) => candidate.active && candidate.weekdays.includes(weekday))) {
        if (checks.some((check) => check.itemId === item.id)) continue
        const log = { id: 'morning:' + date + ':' + item.id, itemId: item.id, title: item.title, date, completed: false }
        this.upsert('morningRoutineLogs', log)
        checks.push(log)
      }
    }
    const drives = this.listWorkspaceRecords('db_drive_vacuum')
    const drive = drives.find((item) => item.status === 'Active') ?? drives.find((item) => item.status === 'Recharged') ?? drives[0]
    const rawWhy = drive?.whyChain
    const whyLines = (Array.isArray(rawWhy) ? rawWhy.map(String) : String(rawWhy ?? '').split(/\r?\n/)).map((line) => line.trim()).filter(Boolean)
    const settings = this.getProgressionSettings()
    const rule = settings.sources.morning_routine
    return { date, today: localDateKey(), items, checks, whyLines,
      reward: { xp: rule.xp, coins: rule.coins, enabled: settings.enabled && rule.enabled, limit: rule.limit ?? 0 } }
  }

  saveMorningRoutineItem(item: MorningRoutineItem): MorningRoutineItem {
    if (!item || typeof item.id !== 'string' || !item.id.trim() || typeof item.title !== 'string' || !item.title.trim()) throw new Error('Give the routine item a name.')
    if (item.title.trim().length > 240) throw new Error('Keep the name under 240 characters.')
    if (!Array.isArray(item.weekdays) || !item.weekdays.length || item.weekdays.some((day) => !Number.isInteger(day) || day < 0 || day > 6)) throw new Error('Choose at least one recurring day.')
    const saved: MorningRoutineItem = {
      id: item.id, title: item.title.trim(), weekdays: [...new Set(item.weekdays)].sort(),
      active: item.active !== false, sortOrder: Number.isFinite(item.sortOrder) ? item.sortOrder : 0
    }
    return this.upsert('morningRoutineItems', { ...saved, archived: false }) as unknown as MorningRoutineItem
  }

  removeMorningRoutineItem(id: string): void {
    const item = this.get('morningRoutineItems', id)
    if (item) this.upsert('morningRoutineItems', { ...item, active: false, archived: true })
    // Daily evidence and earned rewards survive removal of the recurring definition.
  }

  private morningRoutineCheck(itemId: string, date: string): { item: MorningRoutineItem; log: MorningRoutineCheck } {
    if (date !== localDateKey()) throw new Error('The day changed. Refresh the routine before checking an item.')
    const item = this.get('morningRoutineItems', itemId) as unknown as MorningRoutineItem | undefined
    if (!item || !item.active || (item as unknown as EntityRecord).archived || !item.weekdays.includes(new Date(date + 'T12:00:00').getDay())) throw new Error('This routine item is not scheduled for today.')
    const id = 'morning:' + date + ':' + itemId
    const log = this.get('morningRoutineLogs', id) as unknown as MorningRoutineCheck | undefined
    return { item, log: log ?? { id, itemId, title: item.title, date, completed: false } }
  }

  setMorningRoutineCheck(input: { itemId: string; date: string; completed: boolean }): MorningRoutineOverview {
    if (typeof input.completed !== 'boolean') throw new Error('A routine check must be true or false.')
    this.ensureProgressionMigration()
    const { item, log } = this.morningRoutineCheck(input.itemId, input.date)
    if (log.completed === input.completed) return this.getMorningRoutine(input.date)
    this.db.exec('BEGIN IMMEDIATE')
    try {
      const settings = this.getProgressionSettings()
      const rule = settings.sources.morning_routine
      const prior = this.list('morningRoutineLogs').filter((record) => record.date === input.date && Number(record.rewardXp) + Number(record.rewardCoins) > 0)
      const eligible = settings.enabled && rule.enabled && (!(rule.limit && rule.limit > 0) || prior.length < rule.limit)
      const multiplier = this.getCharacterState().earningMultiplier
      // Freeze the first completion's actual payout. Rechecking cannot farm
      // currency or reprice old evidence after an Earn setting changes.
      const rewardXp = log.rewardXp ?? (eligible ? Math.round(rule.xp * multiplier) : 0)
      const rewardCoins = log.rewardCoins ?? (eligible ? Math.round(rule.coins * multiplier) : 0)
      this.reconcileProgressionSource(log.id, 'morning_routine',
        input.completed ? rewardXp : 0, input.completed ? rewardCoins : 0, input.date,
        'Morning routine: ' + log.title + (input.completed ? '' : ' (unchecked)'), undefined,
        undefined, { itemId: item.id, completed: input.completed })
      if (log.resistanceId) {
        const resistance = this.getWorkspaceRecord('db_resistance', log.resistanceId)
        if (resistance) this.saveWorkspaceRecord('db_resistance', {
          ...resistance, status: input.completed ? 'Resolved' : 'Active',
          defeated: input.completed, resolved: input.completed,
          defeatedAt: input.completed ? now() : null, resolvedAt: input.completed ? now() : null,
          proof: input.completed ? 'Completed morning routine item: ' + log.title : ''
        })
      }
      this.upsert('morningRoutineLogs', { ...log, completed: input.completed, rewardXp, rewardCoins })
      this.db.exec('COMMIT')
    } catch (error) { this.db.exec('ROLLBACK'); throw error }
    return this.getMorningRoutine(input.date)
  }

  feelMorningRoutineResistance(input: { itemId: string; date: string; thought: string }): MorningRoutineOverview {
    const thought = String(input.thought ?? '').trim()
    if (!thought || thought.length > 2000) throw new Error('Describe the resistance in 1–2,000 characters.')
    const { item, log } = this.morningRoutineCheck(input.itemId, input.date)
    if (log.completed) throw new Error('Choose an unfinished routine item.')
    const resistanceId = log.resistanceId ?? 'resistance_' + log.id
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.saveWorkspaceRecord('db_resistance', {
        id: resistanceId, title: 'Morning routine · ' + item.title,
        date: input.date, source: 'morning_routine', routineItemId: item.id,
        exactThought: thought, rawThought: thought, resistanceType: 'routine', identityVoteId: '',
        twoMinuteAction: item.title, status: 'Active', defeated: false, resolved: false
      })
      this.upsert('morningRoutineLogs', { ...log, resistanceId, resistanceThought: thought })
      this.db.exec('COMMIT')
    } catch (error) { this.db.exec('ROLLBACK'); throw error }
    return this.getMorningRoutine(input.date)
  }

  private repairDeletedMetricLinks(deletedId?: string): void {
    const liveIds = new Set(this.listWorkspaceRecords('db_metrics').map((metric) => metric.id))
    if (deletedId) liveIds.delete(deletedId)
    // Repair stale goal links left by older builds, preserving history.
    for (const databaseId of ['db_goals', 'db_input_goals']) {
      for (const goal of this.listWorkspaceRecords(databaseId)) {
        const ids = this.relationIds(goal.metricIds)
        const filtered = ids.filter((id) => liveIds.has(id))
        if (filtered.length !== ids.length) {
          const wrapper = this.get('workspaceRecords', databaseId + ':' + goal.id)
          if (wrapper) this.upsert('workspaceRecords', { ...wrapper, values: { ...(wrapper.values as Record<string, unknown>), metricIds: filtered } })
          // A targeted repair must not fail because a different legacy relation
          // needs attention. Keep the canonical Goal mirror consistent as well.
          if (databaseId === 'db_goals') {
            const mirrored = this.get('goals', goal.id)
            if (mirrored) this.upsert('goals', { ...mirrored, metricIds: filtered })
          }
        }
      }
    }
    if (deletedId) {
      const wrapper = this.get('workspaceRecords', 'db_metrics:' + deletedId)
      if (wrapper) this.upsert('workspaceRecords', { ...wrapper,
        values: { ...(wrapper.values as Record<string, unknown>), inputGoalIds: [], goalId: null } })
      const metric = this.get('metrics', deletedId)
      if (metric) this.upsert('metrics', { ...metric, inputGoalIds: [], goalId: null })
    }
  }

  private relationIds(value: unknown): string[] {
    const values = Array.isArray(value) ? value : value === null || value === undefined || value === '' ? [] : [value]
    return values
      .map((candidate) => typeof candidate === 'object' && candidate !== null && 'id' in candidate
        ? String((candidate as { id: unknown }).id)
        : String(candidate))
      .map((candidate) => candidate.trim())
      .filter(Boolean)
  }

  /**
   * Resolve only an Area that the user actually assigned to a record or one of
   * its owning Goal containers. Unlike resolveAreaId, this deliberately has no
   * Work fallback. The fallback is useful for starting an unscoped timer, but
   * treating it as inheritance makes every unassigned Goal inflate Work's
   * mastery driver count.
   */
  private resolveAssignedAreaId(databaseId: string, recordId: string, seen = new Set<string>()): string | undefined {
    const key = `${databaseId}:${recordId}`
    if (seen.has(key)) return undefined
    seen.add(key)
    const record = this.getWorkspaceRecord(databaseId, recordId)
    if (!record) return undefined

    if (databaseId !== 'db_metrics') {
      const assignedAreaId = this.relationIds(record.areaId)[0]
      if (assignedAreaId && this.getWorkspaceRecord('db_areas', assignedAreaId)) return assignedAreaId
    }

    if (databaseId === 'db_input_goals') {
      const directGoalId = this.relationIds(record.goalId)[0]
      if (directGoalId) {
        const inherited = this.resolveAssignedAreaId('db_goals', directGoalId, new Set(seen))
        if (inherited) return inherited
      }
      const parent = this.listWorkspaceRecords('db_goals').find((goal) =>
        this.relationIds(goal.inputGoals).includes(recordId)
        || this.relationIds(goal.inputGoalIds).includes(recordId))
      return parent ? this.resolveAssignedAreaId('db_goals', parent.id, new Set(seen)) : undefined
    }

    if (databaseId === 'db_projects') {
      const parentId = this.relationIds(record.inputGoalIds)[0]
      return parentId ? this.resolveAssignedAreaId('db_input_goals', parentId, new Set(seen)) : undefined
    }

    if (databaseId === 'db_tasks') {
      const projectId = this.relationIds(record.projectId)[0]
      return projectId ? this.resolveAssignedAreaId('db_projects', projectId, new Set(seen)) : undefined
    }

    if (databaseId === 'db_metrics') {
      const inputGoals = this.listWorkspaceRecords('db_input_goals')
      const linkedInputGoalIds = new Set([
        ...this.relationIds(record.inputGoalIds),
        ...inputGoals.filter((goal) => this.relationIds(goal.metricIds).includes(recordId)).map((goal) => goal.id)
      ])
      const inheritedAreas = [...linkedInputGoalIds]
        .map((id) => this.resolveAssignedAreaId('db_input_goals', id, new Set(seen)))
        .filter((id): id is string => Boolean(id))
      if (inheritedAreas.length) return inheritedAreas.find((id) => id !== DEFAULT_AREA_ID) ?? inheritedAreas[0]
      const projects = this.listWorkspaceRecords('db_projects')
      for (const project of projects.filter((candidate) => this.relationIds(candidate.metricIds).includes(recordId))) {
        const inherited = this.resolveAssignedAreaId('db_projects', project.id, new Set(seen))
        if (inherited) return inherited
      }
      const goals = this.listWorkspaceRecords('db_goals')
      const linkedGoalIds = new Set([
        ...this.relationIds(record.goalId),
        ...goals.filter((goal) => this.relationIds(goal.metricIds).includes(recordId)).map((goal) => goal.id)
      ])
      for (const goalId of linkedGoalIds) {
        const inherited = this.resolveAssignedAreaId('db_goals', goalId, new Set(seen))
        if (inherited) return inherited
      }
    }

    return undefined
  }

  resolveAreaId(databaseId: string, recordId: string, seen = new Set<string>()): string {
    return this.resolveAssignedAreaId(databaseId, recordId, seen) ?? DEFAULT_AREA_ID
  }

  private normalizeAreaWeights(input: unknown): Record<string, number> {
    if (!input || typeof input !== 'object' || Array.isArray(input)) return {}
    const weights: Record<string, number> = {}
    for (const [candidateId, rawWeight] of Object.entries(input as Record<string, unknown>)) {
      const weight = Math.max(0, Number(rawWeight) || 0)
      if (weight <= 0) continue
      const areaId = this.areaRecord(candidateId).id
      weights[areaId] = (weights[areaId] ?? 0) + weight
    }
    return weights
  }

  private kpiMetricId(item: { id: string; metricId?: string }): string {
    if (item.metricId) return item.metricId
    // Older summaries used Floor IDs. Recover their underlying Metric, never
    // pass the Floor ID to the Metric resolver (which silently falls to Work).
    const floor = this.getWorkspaceRecord('db_floors', item.id)
    return this.relationIds(floor?.metricId)[0] ?? this.relationIds(floor?.metricIds)[0] ?? item.id
  }

  private areaWeightsForKpis(items: Array<{ id: string; metricId?: string; completion: number }>): Record<string, number> {
    const weights: Record<string, number> = {}
    for (const item of items) {
      const contribution = Math.max(0, Math.min(100, Number(item.completion) || 0))
      if (contribution <= 0) continue
      const areaId = this.resolveAreaId('db_metrics', this.kpiMetricId(item))
      weights[areaId] = (weights[areaId] ?? 0) + contribution
    }
    return Object.keys(weights).length ? weights : { [DEFAULT_AREA_ID]: 1 }
  }

  private kpiAreaRewardMetadata(sourceId: string, items: CommandCenterSummary['todayOutput'], evidenceMetricIds: string[] = []): Record<string, unknown> {
    const contributions = items.map((item) => ({
      id: item.id, metricId: this.kpiMetricId(item),
      areaId: this.resolveAreaId('db_metrics', this.kpiMetricId(item)),
      completion: Math.max(0, Math.min(100, item.completion)) / Math.max(1, items.length)
    }))
    const evidence = contributions.filter((item) => evidenceMetricIds.includes(item.metricId))
    const priorEvent = this.progressionEvents().filter((event) => event.sourceId === sourceId).at(-1)
    const prior = priorEvent?.metadata?.kpiContributions
    const previous = new Map((Array.isArray(prior) ? prior : []).map((item: typeof contributions[number]) => [item.id, item]))
    const deltas = contributions.map((item) => ({ ...item, delta: item.completion - (previous.get(item.id)?.completion ?? 0) }))
    for (const [id, item] of previous) {
      if (!contributions.some((current) => current.id === id)) deltas.push({ ...item, delta: -item.completion })
    }
    const net = deltas.reduce((sum, item) => sum + item.delta, 0)
    const changed = deltas.filter((item) => net < 0 ? item.delta < 0 : item.delta > 0)
    // A single metric edit must not spread its XP over other Areas that already
    // had progress earlier in the pool. Snapshot deltas cover batch recalculations.
    const source = previous.size && changed.length ? changed.map((item) => ({ ...item, weight: Math.abs(item.delta) }))
      : priorEvent && evidence.length ? evidence.map((item) => ({ ...item, weight: 1 })) : []
    const weights: Record<string, number> = {}
    for (const item of source) weights[item.areaId] = (weights[item.areaId] ?? 0) + item.weight
    return {
      areaAttributionVersion: 2,
      areaWeights: Object.keys(weights).length ? weights : this.areaWeightsForKpis(items),
      kpiContributions: contributions,
      evidenceMetricIds: [...new Set(evidence.map((item) => item.metricId))]
    }
  }

  repairLegacyKpiAreaXp(): AreaXpRepair {
    const saved = this.getSetting(AREA_XP_REPAIR_KEY)
    if (saved) {
      const repair = JSON.parse(saved) as AreaXpRepair
      if (repair.version === 2 && repair.overrides) return repair
      throw new Error('Area XP repair record is invalid; existing history was left untouched.')
    }
    const poolMetricIds = { daily_kpi: new Set<string>(), weekly_kpi: new Set<string>() }
    const floors = this.list('floors').filter((floor) => floor.active !== false)
    for (const metric of this.listWorkspaceRecords('db_metrics')) {
      if (metric.active === false || metric.status === 'Paused' || metric.showInTodayOutput !== true) continue
      const linkedFloors = floors.filter((floor) => floor.metricId === metric.id)
      const cadences = linkedFloors.length ? linkedFloors.map((floor) => floor.cadence ?? 'daily') : [metric.inputFrequency === 'weekly' ? 'weekly' : 'daily']
      if (cadences.includes('daily')) poolMetricIds.daily_kpi.add(metric.id)
      if (cadences.includes('weekly')) poolMetricIds.weekly_kpi.add(metric.id)
    }
    const repair = buildAreaXpRepair({
      events: this.progressionEvents(), observations: this.list('observations'), audits: this.list('auditEvents'),
      poolMetricIds, resolveMetricArea: (id) => this.resolveAreaId('db_metrics', id), completedAt: now()
    })
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.setSetting(AREA_XP_REPAIR_KEY, JSON.stringify(repair))
      this.audit('area_xp_attribution_repaired', { version: 2, reclassifiedEvents: Object.keys(repair.overrides).length, unresolvedEvents: repair.unresolvedEventIds.length, mainXpChanged: false, coinsChanged: false })
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
    return repair
  }

  private areaWeightsForFocusDate(date: string): Record<string, number> {
    const range = this.timeRangeForDate(date)
    const weights: Record<string, number> = {}
    for (const session of this.list('focusSessions')) {
      const seconds = this.focusSessionOverlapSeconds(session, range)
      if (seconds <= 0) continue
      const areaId = this.areaRecord(session.areaId).id
      weights[areaId] = (weights[areaId] ?? 0) + seconds
    }
    return Object.keys(weights).length ? weights : { [DEFAULT_AREA_ID]: 1 }
  }

  private progressionEventAreaWeights(event: RewardEvent): Record<string, number> {
    if (event.source === 'morning_routine') return {}
    if (event.source === 'system' || event.kind === 'claim' || event.kind === 'level_up' || event.xp === 0) return {}
    const stored = this.normalizeAreaWeights(event.metadata?.areaWeights)
    if (Object.keys(stored).length) return stored
    const sourceId = String(event.sourceId ?? '')
    const direct = (databaseId: string, prefix: string): Record<string, number> => {
      const recordId = sourceId.slice(prefix.length).split(':')[0] ?? ''
      return recordId ? { [this.resolveAreaId(databaseId, recordId)]: 1 } : { [DEFAULT_AREA_ID]: 1 }
    }
    if (sourceId.startsWith('input_goal:')) return direct('db_input_goals', 'input_goal:')
    if (sourceId.startsWith('outcome_goal:')) return direct('db_goals', 'outcome_goal:')
    if (sourceId.startsWith('floor_promotion:')) return direct('db_floors', 'floor_promotion:')
    // Priority tasks and unscoped legacy rewards belong to Work. Other Areas
    // never receive task XP unless a future task model explicitly supports it.
    return { [DEFAULT_AREA_ID]: 1 }
  }

  private progressionAreaXpTotals(): Map<string, number> {
    const totals = new Map<string, number>()
    const repairSetting = this.getSetting(AREA_XP_REPAIR_KEY)
    const repairs = repairSetting ? (JSON.parse(repairSetting) as AreaXpRepair).overrides : {}
    for (const event of this.progressionEvents()) {
      const repaired = repairs[event.id]?.areaWeights
      const weights = Object.entries(repaired ?? this.progressionEventAreaWeights(event)).filter(([, weight]) => weight > 0)
      const totalWeight = weights.reduce((sum, [, weight]) => sum + weight, 0)
      if (!weights.length || totalWeight <= 0) continue
      let remainder = Math.round(event.xp)
      weights.forEach(([areaId, weight], index) => {
        const share = index === weights.length - 1
          ? remainder
          : event.xp >= 0 ? Math.floor(event.xp * weight / totalWeight) : Math.ceil(event.xp * weight / totalWeight)
        remainder -= share
        totals.set(areaId, (totals.get(areaId) ?? 0) + share)
      })
    }
    for (const [areaId, xp] of totals) totals.set(areaId, Math.max(0, xp))
    return totals
  }

  getAreaOverview(date = localDateKey()): AreaOverview {
    const requirement = Math.max(1, this.getProgressionSettings().xpPerLevel)
    const range = this.timeRangeForDate(date)
    const areaXpTotals = this.progressionAreaXpTotals()
    const areaRecords = this.listWorkspaceRecords('db_areas')
      .filter((area) => area.active !== false && String(area.status ?? 'Active') !== 'Archived')
    const totalSecondsByArea = new Map<string, number>()
    const todaySecondsByArea = new Map<string, number>()
    for (const session of this.list('focusSessions')) {
      const areaId = this.areaRecord(session.areaId).id
      totalSecondsByArea.set(areaId, (totalSecondsByArea.get(areaId) ?? 0) + this.focusElapsedSeconds(session))
      todaySecondsByArea.set(areaId, (todaySecondsByArea.get(areaId) ?? 0) + this.focusSessionOverlapSeconds(session, range))
    }
    const activeContainer = (record: EntityRecord): boolean => {
      if (record.active === false) return false
      return !['archived', 'paused', 'done', 'completed', 'cancelled'].includes(String(record.status ?? 'Active').toLowerCase())
    }
    const inputGoals = this.listWorkspaceRecords('db_input_goals').filter(activeContainer)
    const inputGoalById = new Map(inputGoals.map((goal) => [goal.id, goal]))
    const goals = this.listWorkspaceRecords('db_goals').filter(activeContainer)
    const goalById = new Map(goals.map((goal) => [goal.id, goal]))
    const metricIdsByArea = new Map<string, string[]>()
    for (const metric of this.listWorkspaceRecords('db_metrics').filter(activeContainer)) {
      const linkedInputGoals = [
        ...this.relationIds(metric.inputGoalIds).map((id) => inputGoalById.get(id)).filter((goal): goal is EntityRecord => Boolean(goal)),
        ...inputGoals.filter((goal) => this.relationIds(goal.metricIds).includes(metric.id))
      ]
      const directGoal = this.relationIds(metric.goalId).map((id) => goalById.get(id)).find((goal): goal is EntityRecord => Boolean(goal))
        ?? goals.find((goal) => this.relationIds(goal.metricIds).includes(metric.id))
      // Operationally an unassigned timer still falls back to Work, but that is
      // not inheritance. Only a real Goal/Input Goal relationship belongs in
      // the Area mastery driver count.
      if (!linkedInputGoals.length && !directGoal) continue
      const inheritedAreaIds = linkedInputGoals
        .map((goal) => this.resolveAssignedAreaId('db_input_goals', goal.id))
        .filter((areaId): areaId is string => Boolean(areaId))
      const areaId = inheritedAreaIds.find((candidate) => candidate !== DEFAULT_AREA_ID)
        ?? inheritedAreaIds[0]
        ?? (directGoal ? this.resolveAssignedAreaId('db_goals', directGoal.id) : undefined)
      // No explicit assignment means no Area inheritance. Work remains the
      // operational fallback for timers, but it must not absorb unrelated KPIs.
      if (!areaId) continue
      const current = metricIdsByArea.get(areaId) ?? []
      if (!current.includes(metric.id)) metricIdsByArea.set(areaId, [...current, metric.id])
    }
    const areas = areaRecords
      .map((area) => {
        const areaId = area.id
        const totalSeconds = Math.floor(totalSecondsByArea.get(areaId) ?? 0)
        const todaySeconds = Math.floor(todaySecondsByArea.get(areaId) ?? 0)
        const totalXp = Math.max(0, Math.round(areaXpTotals.get(areaId) ?? 0))
        const levelState = areaLevelState(totalXp, requirement)
        const metricIds = metricIdsByArea.get(areaId) ?? []
        const rawKind = String(area.kind ?? 'custom')
        const kind: AreaKind = ['work', 'fitness', 'hobby', 'custom'].includes(rawKind) ? rawKind as AreaKind : 'custom'
        return {
          id: areaId,
          title: String(area.title ?? area.name ?? 'Area'),
          kind,
          color: String(area.color ?? '#8b7cf6'),
          level: levelState.level,
          currentXp: levelState.currentXp,
          requiredXp: levelState.requiredXp,
          totalXp,
          todaySeconds,
          totalSeconds,
          metricIds,
          active: true,
          sortOrder: Number(area.sortOrder ?? 99)
        }
      })
      .sort((left, right) => left.sortOrder - right.sortOrder || left.title.localeCompare(right.title))
      .map((area) => ({
        id: area.id,
        title: area.title,
        kind: area.kind,
        color: area.color,
        level: area.level,
        currentXp: area.currentXp,
        requiredXp: area.requiredXp,
        totalXp: area.totalXp,
        todaySeconds: area.todaySeconds,
        totalSeconds: area.totalSeconds,
        metricIds: area.metricIds,
        active: area.active
      }))
    return { defaultAreaId: DEFAULT_AREA_ID, areas }
  }

  private ensureWorkspaceClone(): void {
    const workspaceId = String(this.getSetting('active_workspace_id') ?? 'workspace_primary')
    const templateDatabases = getWorkspaceTemplate('template_general').databases
    const retiredProperties: Record<string, Set<string>> = {
      db_goals: new Set(['gemReward']),
      db_input_goals: new Set(['sourceType', 'sourceId', 'target', 'manualCurrent', 'unit', 'taskIds', 'habitIds', 'workflowStepIds']),
      db_floors: new Set(['habitIds', 'floorPromotionXp', 'floorPromotionCoins', 'floorPromotionGems']),
      db_identity_votes: new Set(['xpReward', 'projectIds', 'taskIds', 'habitIds', 'workflowStepIds'])
    }
    const templateCore = templateDatabases
      .filter((database) => ['db_goals', 'db_input_goals', 'db_projects', 'db_tasks'].includes(database.id))
      .map((database) => ({
        ...database,
        workspaceId,
        archived: false,
        properties: database.properties.filter((property) => !retiredProperties[database.id]?.has(property.id)).map((property) => {
          if (database.id === 'db_projects' && ['outcome', 'priority'].includes(property.id)) return { ...property, required: false }
          if (database.id === 'db_tasks' && ['successCondition', 'estimateMinutes', 'taskType'].includes(property.id)) return { ...property, required: false }
          if (database.id === 'db_projects' && property.id === 'inputGoalIds') return { ...property, name: 'Parent Input Goal', config: { ...property.config, multiple: false } }
          return property
        })
      }))
    const projectTemplate = templateCore.find((database) => database.id === 'db_projects')
    if (projectTemplate) projectTemplate.properties.push(
      { id: 'metricIds', name: 'KPIs', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true } },
      { id: 'sourceTargets', name: 'KPI targets', type: 'formula', required: false, protected: true, options: [], config: {} },
      { id: 'areaId', name: 'Area', type: 'relation', relationDatabaseId: 'db_areas', required: false, protected: false, options: [], config: { multiple: false } },
      { id: 'startDate', name: 'Start date', type: 'date', required: false, protected: false, options: [], config: {} }
    )
    const taskTemplate = templateCore.find((database) => database.id === 'db_tasks')
    if (taskTemplate) taskTemplate.properties.push(
      { id: 'plannedWeekStart', name: 'Planned week', type: 'date', required: false, protected: false, options: [], config: {} },
      { id: 'calendarId', name: 'Calendar ID', type: 'text', required: false, protected: false, options: [], config: {} },
      { id: 'calendarEventId', name: 'Calendar event ID', type: 'text', required: false, protected: false, options: [], config: {} },
      { id: 'calendarEtag', name: 'Calendar version', type: 'text', required: false, protected: false, options: [], config: {} },
      { id: 'calendarSyncStatus', name: 'Calendar sync', type: 'text', required: false, protected: false, options: [], config: {} }
    )
    const canonicalDatabases: WorkspaceDatabase[] = [
      ...templateCore,
      {
        id: 'db_war_notes', workspaceId, name: 'War Map Notes', icon: 'notebook', color: '#a78bfa', systemType: 'warMapNotes', archived: false, sortOrder: 7,
        properties: [
          { id: 'title', name: 'Period', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'text', name: 'Notes', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'periodType', name: 'Type', type: 'select', required: false, protected: false, options: ['quarter', 'month'], config: {} },
          { id: 'periodKey', name: 'Starts', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'companyScope', name: 'Workspace', type: 'select', required: false, protected: false, options: ['personal', 'company'], config: {} }
        ]
      },
      {
        id: 'db_metrics', workspaceId, name: 'Metrics', icon: 'gauge', color: '#38bdf8', systemType: 'metrics', archived: false, sortOrder: 8,
        properties: [
          { id: 'title', name: 'Name', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Paused'], config: { completedOption: 'Paused' } },
          { id: 'unit', name: 'Unit', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'valueType', name: 'Value type', type: 'select', required: false, protected: false, options: ['number', 'currency', 'duration_minutes', 'percent', 'boolean', 'text'], config: {} },
          { id: 'direction', name: 'Direction', type: 'select', required: false, protected: false, options: ['higher_better', 'lower_better', 'target_range'], config: {} },
          { id: 'aggregation', name: 'Aggregation', type: 'select', required: false, protected: false, options: ['sum', 'average', 'count_true', 'percent_true', 'min', 'max', 'last'], config: {} },
          { id: 'requiredForDayClose', name: 'Day-close gate', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'showInTodayOutput', name: "Show in Today's Output", type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'showInDailyScorecard', name: 'Show in Daily Scorecard', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'inputGoalIds', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'metricIds' } }
        ]
      },
      {
        id: 'db_floors', workspaceId, name: 'Floors', icon: 'layers', color: '#4ade80', systemType: 'floors', archived: false, sortOrder: 9,
        properties: [
          { id: 'title', name: 'Name', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Paused'], config: {} },
          { id: 'metricIds', name: 'Metrics', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true } },
          { id: 'combineMode', name: 'Combine sources', type: 'select', required: false, protected: false, options: ['average', 'minimum'], config: {} },
          { id: 'cadence', name: 'Floor cadence', type: 'select', required: false, protected: false, options: ['daily', 'weekly', 'monthly'], config: {} },
          { id: 'showOnDashboard', name: 'Show on dashboard', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'trackFrom', name: 'Track from', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'trackUntil', name: 'Track until', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'method', name: 'Method', type: 'select', required: false, protected: false, options: ['percentile', 'rolling_average', 'sustained_minimum', 'compliance_rate', 'manual'], config: {} },
          { id: 'desiredFloor', name: 'Desired floor', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'confirmedFloor', name: 'Confirmed floor', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'promotionEvidenceReps', name: 'Promotion evidence reps', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'promotionStep', name: 'Promotion step', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'activeStage', name: 'Active stage', type: 'number', required: false, protected: false, options: [], config: {} },
          ...Array.from({ length: 5 }, (_, index) => ([
            { id: `floor${index + 1}`, name: `Stage ${index + 1} floor`, type: 'number' as const, required: false, protected: false, options: [], config: {} },
            { id: `roof${index + 1}`, name: `Stage ${index + 1} roof`, type: 'number' as const, required: false, protected: false, options: [], config: {} }
          ])).flat(),
          { id: 'sampleWindowDays', name: 'Sample window', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'minimumCoverage', name: 'Coverage', type: 'progress', required: false, protected: false, options: [], config: {} },
          { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'inputGoalIds', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'floorIds' } }
        ]
      },
      {
        id: 'db_identity_votes', workspaceId, name: 'Identity Votes', icon: 'vote', color: '#c084fc', systemType: 'identityVotes', archived: false, sortOrder: 11,
        properties: [
          { id: 'title', name: 'Vote', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Paused'], config: {} },
          { id: 'identityStatement', name: 'Identity statement', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'category', name: 'Category', type: 'select', required: false, protected: false, options: ['keystone', 'productivity', 'acquisition', 'body', 'lifestyle', 'money'], config: {} },
          { id: 'required', name: 'Required', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'weight', name: 'Weight', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'adoptionThreshold', name: 'Adoption target', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'trackFrom', name: 'Track from', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'trackUntil', name: 'Track until', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'metricIds', name: 'Metrics and KPIs', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true } },
          { id: 'evidenceRules', name: 'Evidence repetition rules', type: 'rich_text', required: false, protected: true, options: [], config: {} }
        ]
      },
      {
        id: 'db_standards', workspaceId, name: 'Standards', icon: 'shield', color: '#fbbf24', systemType: 'standards', archived: false, sortOrder: 12,
        properties: [
          { id: 'title', name: 'Standard', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Paused'], config: {} },
          { id: 'minimumBehavior', name: 'Minimum behavior', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'breachCondition', name: 'Breach condition', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'breachPenalty', name: 'Recovery action', type: 'text', required: false, protected: false, options: [], config: {} }
        ]
      },
      {
        id: 'db_events', workspaceId, name: 'Events', icon: 'calendar', color: '#a78bfa', systemType: 'events', archived: false, sortOrder: 13,
        properties: [
          { id: 'title', name: 'Name', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Scheduled', 'Done', 'Cancelled'], config: { semanticOptions: { Done: 'completed' } } },
          { id: 'scheduledStart', name: 'Start', type: 'date_range', required: true, protected: false, options: [], config: { semanticRole: 'scheduled_start' } },
          { id: 'scheduledEnd', name: 'End', type: 'date_range', required: false, protected: false, options: [], config: { semanticRole: 'scheduled_end' } },
          { id: 'allDay', name: 'All day', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'notes', name: 'Notes', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'recurrence', name: 'Repeats', type: 'select', required: false, protected: false, options: ['None', 'Daily', 'Weekly', 'Monthly'], config: { semanticRole: 'recurrence' } },
          { id: 'reminderMinutes', name: 'Reminder', type: 'number', required: false, protected: false, options: [], config: { semanticRole: 'reminder' } }
        ]
      },
      {
        id: 'db_drive_vacuum', workspaceId, name: 'Drive Vacuum', icon: 'flame', color: '#f59e0b', systemType: 'drive_vacuum', archived: false, sortOrder: 20,
        properties: [
          { id: 'title', name: 'Drive map', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Flat', 'Recharged', 'Retired'], config: {} },
          { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'whyChain', name: 'Why chain', type: 'rich_text', required: true, protected: false, options: [], config: {} },
          { id: 'painIfUnchanged', name: 'Pain if unchanged', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'identityAtStake', name: 'Identity at stake', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'nextProof', name: 'Next proof', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'lastRecharged', name: 'Last recharged', type: 'date', required: false, protected: false, options: [], config: {} }
        ]
      },
      {
        id: 'db_fitness', workspaceId, name: 'Fitness', icon: 'activity', color: '#34d399', systemType: 'fitness', archived: false, sortOrder: 17,
        properties: [
          { id: 'title', name: 'Profile', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Active', 'Paused'], config: {} },
          { id: 'heightCm', name: 'Height', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'age', name: 'Age', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'sex', name: 'Sex', type: 'select', required: false, protected: false, options: ['male', 'female'], config: {} },
          { id: 'neatStepMultiplier', name: 'NEAT step multiplier', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'baseNeat', name: 'Base NEAT', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'thermicFoodRatio', name: 'Thermic food ratio', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'targetDeficit', name: 'Target deficit', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'notificationsEnabled', name: 'Reminders enabled', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'calorieReminderTime', name: 'Calorie reminder time', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'workoutReminderTime', name: 'Workout reminder time', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'aiModel', name: 'AI food model', type: 'text', required: false, protected: false, options: [], config: {} }
        ]
      },
      {
        id: 'db_meals', workspaceId, name: 'Meal Logs', icon: 'utensils', color: '#f59e0b', systemType: 'meal_logs', archived: false, sortOrder: 18,
        properties: [
          { id: 'title', name: 'Meal', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Estimated', 'Confirmed', 'Ignored'], config: {} },
          { id: 'date', name: 'Date', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'description', name: 'Description', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'calories', name: 'Calories', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'proteinGrams', name: 'Protein', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'carbsGrams', name: 'Carbs', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'fatGrams', name: 'Fat', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'confidence', name: 'Confidence', type: 'progress', required: false, protected: false, options: [], config: {} },
          { id: 'source', name: 'Source', type: 'select', required: false, protected: false, options: ['offline', 'openai', 'manual'], config: {} }
        ]
      },
      {
        id: 'db_resistance', workspaceId, name: 'Resistance', icon: 'alert', color: '#f97316', systemType: 'resistanceLogs', archived: false, sortOrder: 14,
        properties: [
          { id: 'title', name: 'Pattern', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'Status', type: 'status', required: true, protected: false, options: ['Observed', 'Failed', 'Resolved'], config: { completedOption: 'Resolved' } },
          { id: 'date', name: 'Date', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'resistanceType', name: 'Resistance type', type: 'select', required: false, protected: false, options: [...RESISTANCE_TYPES], config: {} },
          { id: 'severity', name: 'Severity', type: 'select', required: false, protected: false, options: ['low', 'medium', 'high'], config: {} },
          { id: 'exactThought', name: 'Exact thought', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'whatNeedsDone', name: 'What needs to be done', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'inputGoalId', name: 'Input Goal', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'metricIds', name: 'Metrics', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true } },
          { id: 'twoMinuteAction', name: 'Two-minute action', type: 'rich_text', required: false, protected: false, options: [], config: {} },
          { id: 'defeated', name: 'Defeated', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'defeatedAt', name: 'Defeated at', type: 'date_range', required: false, protected: false, options: [], config: {} },
          { id: 'failed', name: 'Failed', type: 'boolean', required: false, protected: false, options: [], config: {} },
          { id: 'failedAt', name: 'Failed at', type: 'date_range', required: false, protected: false, options: [], config: {} },
          { id: 'focusSessionId', name: 'Focus session', type: 'text', required: false, protected: false, options: [], config: {} },
          { id: 'identityVoteId', name: 'Identity evidence', type: 'relation', relationDatabaseId: 'db_identity_votes', required: false, protected: false, options: [], config: { multiple: false } },
          { id: 'mutationId', name: 'HUD mutation', type: 'text', required: false, protected: false, options: [], config: {} }
        ]
      },
      {
        id: 'db_recovery', workspaceId, name: 'Recovery', icon: 'battery', color: '#2dd4bf', systemType: 'recoveryLogs', archived: false, sortOrder: 15,
        properties: [
          { id: 'title', name: 'Entry', type: 'title', required: true, protected: true, options: [], config: {} },
          { id: 'status', name: 'State', type: 'status', required: true, protected: false, options: ['Normal', 'Light day', 'Floor only', 'Full recovery'], config: {} },
          { id: 'date', name: 'Date', type: 'date', required: false, protected: false, options: [], config: {} },
          { id: 'debtScore', name: 'Debt score', type: 'progress', required: false, protected: false, options: [], config: {} },
          { id: 'sleepHours', name: 'Sleep', type: 'number', required: false, protected: false, options: [], config: {} },
          { id: 'stressScore', name: 'Stress', type: 'number', required: false, protected: false, options: [], config: {} }
        ]
      }
    ]

    for (const definition of canonicalDatabases) {
      const existing = this.get('workspaceDatabases', definition.id) as unknown as WorkspaceDatabase | undefined
      if (!existing) {
        this.saveWorkspaceDatabase(definition)
        continue
      }
      const retired = retiredProperties[definition.id] ?? new Set<string>()
      const retained = existing.properties.filter((property) => !retired.has(property.id))
      const canonicalById = new Map(definition.properties.map((property) => [property.id, property]))
      const properties = retained.map((property) => canonicalById.get(property.id) ?? property)
      for (const property of definition.properties) {
        if (!properties.some((candidate) => candidate.id === property.id)) properties.push(property)
      }
      this.saveWorkspaceDatabase({ ...existing, archived: false, properties })
    }

    const mirrors: Array<{ databaseId: string; entity: AppEntity; title: (record: EntityRecord) => string }> = [
      { databaseId: 'db_metrics', entity: 'metrics', title: (record) => String(record.name ?? record.title ?? 'Metric') },
      { databaseId: 'db_floors', entity: 'floors', title: (record) => String(record.name ?? record.title ?? 'Floor') },
      { databaseId: 'db_identity_votes', entity: 'identityVotes', title: (record) => String(record.title ?? 'Identity vote') },
      { databaseId: 'db_standards', entity: 'standards', title: (record) => String(record.title ?? 'Standard') }
    ]
    for (const mirror of mirrors) {
      for (const record of this.list(mirror.entity)) {
        if (this.getWorkspaceRecord(mirror.databaseId, record.id)) continue
        this.saveWorkspaceRecord(mirror.databaseId, {
          ...record,
          id: record.id,
          title: mirror.title(record),
          status: record.active === false ? 'Paused' : String(record.status ?? 'Active')
        })
      }
    }
    if (!this.getWorkspaceRecord('db_identity_votes', PRODUCTIVITY_IDENTITY_ID)) {
      this.saveWorkspaceRecord('db_identity_votes', {
        id: PRODUCTIVITY_IDENTITY_ID,
        domainId: 'discipline',
        title: PRODUCTIVITY_IDENTITY_TITLE,
        identityStatement: PRODUCTIVITY_IDENTITY_STATEMENT,
        status: 'Active',
        category: 'productivity',
        required: false,
        weight: 3,
        adoptionThreshold: 400,
        metricIds: [],
        evidenceRules: {}
      })
    }
    if (!this.listWorkspaceRecords('db_drive_vacuum').length) {
      const legacyDrive = this.list('driveVacuums').find((record) => record.active !== false) ?? this.list('driveVacuums')[0]
      if (legacyDrive) {
        const legacyStatus = String(legacyDrive.status ?? 'Active')
        this.saveWorkspaceRecord('db_drive_vacuum', {
          ...legacyDrive,
          id: legacyDrive.id,
          title: String(legacyDrive.title ?? 'My Why / Drive Vacuum'),
          status: legacyDrive.active === false
            ? 'Retired'
            : ['Active', 'Flat', 'Recharged', 'Retired'].includes(legacyStatus) ? legacyStatus : 'Active',
          whyChain: legacyDrive.whyChain ?? '',
          painIfUnchanged: legacyDrive.painIfUnchanged ?? legacyDrive.danger ?? '',
          identityAtStake: legacyDrive.identityAtStake ?? legacyDrive.coreDrive ?? '',
          nextProof: legacyDrive.nextProof ?? legacyDrive.healthyUse ?? ''
        })
      }
    }
    if (!this.getWorkspaceRecord('db_fitness', 'fitness_profile_default')) {
      this.saveWorkspaceRecord('db_fitness', {
        id: 'fitness_profile_default',
        title: 'Default fitness profile',
        status: 'Active',
        heightCm: 170,
        age: 21,
        sex: 'male',
        neatStepMultiplier: 0.05,
        baseNeat: 200,
        thermicFoodRatio: 0.1,
        targetDeficit: 700,
        notificationsEnabled: true,
        calorieReminderTime: '20:30',
        workoutReminderTime: '18:00',
        aiModel: 'gpt-5-mini'
      })
    }
    if (!this.get('calendarSources', 'calendar_source_events')) {
      this.upsert('calendarSources', {
        id: 'calendar_source_events', workspaceId, databaseId: 'db_events', name: 'Events',
        startPropertyId: 'scheduledStart', endPropertyId: 'scheduledEnd', color: '#a78bfa', active: true
      })
    }
    this.setSetting('workspace_clone_version', '2')
  }

  installWorkspaceTemplate(templateId: string): void {
    const template = getWorkspaceTemplate(templateId)
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.upsert('workspaces', template.workspace)
      const retiredProperties = new Set([
        'sourceType', 'sourceId', 'target', 'manualCurrent', 'unit',
        'projectIds', 'taskIds', 'habitIds', 'workflowStepIds',
        'gemReward'
      ])
      for (const database of template.databases.filter((item) => item.id === 'db_goals' || item.id === 'db_input_goals')) {
        this.saveWorkspaceDatabase({
          ...database,
          properties: database.properties.filter((property) => !retiredProperties.has(property.id))
        })
      }
      for (const item of template.records.filter((record) => record.databaseId === 'db_goals')) {
        this.saveWorkspaceRecord(item.databaseId, item.record)
      }
      this.setSetting('active_workspace_id', String(template.workspace.id))
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  private seedInitialRecords(): void {
    const createdAt = now()
    const records: Array<[AppEntity, EntityRecord]> = [
      [
        'profiles',
        {
          id: 'profile_primary',
          name: '',
          onboardingComplete: false,
          createdAt,
          updatedAt: createdAt
        }
      ]
    ]
    for (const [entity, record] of records) this.upsert(entity, record)
  }

  private seedDoctrine(directory: string): void {
    if (!existsSync(directory)) return
    for (const file of readdirSync(directory).filter((name) => name.endsWith('.md'))) {
      const content = readFileSync(join(directory, file), 'utf8')
      const title = content.match(/^#\s+(.+)$/m)?.[1] ?? basename(file, '.md')
      const id = `doctrine_${safeName(file)}`
      const summary = content
        .replace(/^#.+$/gm, '')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, 320)
      this.upsert('doctrineDocs', {
        id,
        title,
        sourceFileName: file,
        category: 'structured_doctrine',
        summary,
        content,
        keyPrinciples: [],
        appRules: []
      })
      this.indexDoctrine(id, title, content)
    }
  }

  indexDoctrine(id: string, title: string, content: string): void {
    this.db.prepare('DELETE FROM doctrine_fts WHERE doc_id = ?').run(id)
    const normalized = content.replace(/\s+/g, ' ').trim()
    const chunkSize = 2_000
    for (let offset = 0; offset < normalized.length; offset += chunkSize) {
      const chunk = normalized.slice(offset, offset + chunkSize)
      this.db.prepare('INSERT INTO doctrine_fts(doc_id, title, content) VALUES (?, ?, ?)').run(id, title, chunk)
    }
  }

  list(entity: AppEntity): EntityRecord[] {
    const table = ENTITY_TABLES[entity]
    return (this.db.prepare(`SELECT data_json FROM ${table} ORDER BY updated_at DESC`).all() as unknown[]).map(parseRow)
  }

  get(entity: AppEntity, id: string): EntityRecord | undefined {
    const table = ENTITY_TABLES[entity]
    const row = this.db.prepare(`SELECT data_json FROM ${table} WHERE id = ?`).get(id)
    return row ? parseRow(row) : undefined
  }

  upsert(entity: AppEntity, record: EntityRecord): EntityRecord {
    const godModeRunning = (entity === 'activityRules' || entity === 'workspaceRecords') && this.isGodModeEnforced()
    if (godModeRunning && entity === 'activityRules') throw new Error('GOD MODE cannot change Activity Rules. Stop or complete the session first.')
    if (godModeRunning && entity === 'workspaceRecords' && (record.databaseId === 'db_time_labels' || this.get('workspaceRecords', record.id)?.databaseId === 'db_time_labels')) {
      throw new Error('GOD MODE cannot change Time Labels. Stop or complete the session first.')
    }
    const table = ENTITY_TABLES[entity]
    const timestamp = now()
    const sharedMetric = entity === 'observations' && isCompanyRecord(this.getWorkspaceRecord('db_metrics', String(record.metricId ?? '')))
    const observationId = sharedMetric && !this.companyApplying && !this.get('observations', record.id) && !record.id.startsWith('company_')
      ? `company_${this.companyDeviceId()}_${record.id}` : record.id
    const existing = this.get(entity, observationId)
    const candidate: EntityRecord = { ...(existing ?? {}), ...record, id: observationId }
    if (sharedMetric && !this.companyApplying && !candidate.contributorDeviceId) candidate.contributorDeviceId = this.companyDeviceId()
    const extraSchemas: Partial<Record<AppEntity, { parse(value: unknown): unknown }>> = {
      workspaceDatabases: workspaceDatabaseSchema,
      savedViews: savedViewSchema,
      dashboards: dashboardSchema,
      formulas: formulaDefinitionSchema,
      automations: automationDefinitionSchema,
      habits: habitDefinitionSchema
    }
    const schema =
      (DEFINITION_SCHEMAS[entity as keyof typeof DEFINITION_SCHEMAS] as
        | { parse(value: unknown): unknown }
        | undefined) ?? extraSchemas[entity]
    const validated = schema ? (schema.parse(candidate) as EntityRecord) : candidate
    if (schema) this.validateDefinitionReferences(entity, validated)
    const comparable = {
      ...validated,
      createdAt: existing?.createdAt ?? candidate.createdAt
    }
    if (existing && recordsEqual(existing, comparable)) return existing
    const merged: EntityRecord = {
      ...validated,
      createdAt: existing?.createdAt ?? candidate.createdAt ?? timestamp,
      updatedAt: timestamp
    }
    this.db
      .prepare(
        `INSERT INTO ${table}(id, data_json, created_at, updated_at)
         VALUES (?, ?, ?, ?)
         ON CONFLICT(id) DO UPDATE SET data_json = excluded.data_json, updated_at = excluded.updated_at`
      )
      .run(merged.id, JSON.stringify(merged), merged.createdAt as string, timestamp)
    if (!NON_AUDITED_ENTITIES.has(entity)) this.audit('entity_upsert', { entity, id: merged.id })
    if (entity === 'observations' && sharedMetric && !this.companyApplying) this.recordCompanyEvent('observation', 'observations', merged.id, merged)
    return merged
  }

  private quietUpdate(entity: AppEntity, id: string, patch: Record<string, unknown>, timestamp = now()): EntityRecord | undefined {
    const table = ENTITY_TABLES[entity]
    const existing = this.get(entity, id)
    if (!existing) return undefined
    const merged: EntityRecord = { ...existing, ...patch, id, updatedAt: timestamp }
    this.db.prepare(`UPDATE ${table} SET data_json = ?, updated_at = ? WHERE id = ?`)
      .run(JSON.stringify(merged), timestamp, id)
    return merged
  }

  private sanitizeLevelingSettings(input: LevelingSettingsPatch): LevelingSettings {
    const difficulty: LevelingDifficulty = ['relaxed', 'balanced', 'hard', 'brutal', 'custom'].includes(String(input.difficulty))
      ? input.difficulty as LevelingDifficulty
      : DEFAULT_LEVELING_SETTINGS.difficulty
    const customXp = Math.round(boundedNumber(input.customXpPerLevel, DEFAULT_LEVELING_SETTINGS.xpPerLevel, 100, 20_000))
    const xpPerLevel = difficulty === 'custom' ? customXp : XP_DIFFICULTY_PRESETS[difficulty]
    const sourceInput = input.sources && typeof input.sources === 'object' ? input.sources : DEFAULT_LEVELING_SETTINGS.sources
    const sources = Object.fromEntries((Object.keys(DEFAULT_LEVELING_SETTINGS.sources) as ProgressionSource[]).map((source) => {
      const fallback = DEFAULT_LEVELING_SETTINGS.sources[source]
      const legacyMit = source === 'calendar_task_mit' && sourceInput.calendar_task && typeof sourceInput.calendar_task === 'object'
        ? { ...sourceInput.calendar_task, label: fallback.label }
        : undefined
      const raw = sourceInput[source] && typeof sourceInput[source] === 'object' ? sourceInput[source] : legacyMit ?? fallback
      const limitWindow = ['day', 'week', 'lifetime'].includes(String(raw.limitWindow)) ? raw.limitWindow : fallback.limitWindow
      const limitValue = raw.limit === undefined ? fallback.limit : Math.round(boundedNumber(raw.limit, fallback.limit ?? 0, 0, 10_000))
      return [source, {
        label: String(raw.label ?? fallback.label).trim().slice(0, 80) || fallback.label,
        enabled: typeof raw.enabled === 'boolean' ? raw.enabled : fallback.enabled,
        // XP-for-level-up recursively creates levels, so this canonical source
        // is intentionally Coin-only even though other source payouts are editable.
        xp: source === 'level_up' ? 0 : Math.round(boundedNumber(raw.xp, fallback.xp, 0, 100_000)),
        coins: Math.round(boundedNumber(raw.coins, fallback.coins, 0, 100_000)),
        ...(limitValue === undefined ? {} : { limit: limitValue }),
        limitWindow,
        ...(raw.unitMinutes === undefined && fallback.unitMinutes === undefined
          ? {}
          : { unitMinutes: Math.round(boundedNumber(raw.unitMinutes, fallback.unitMinutes ?? 1, 1, 1_440)) })
      }]
    })) as LevelingSettings['sources']
    return {
      version: 1,
      enabled: typeof input.enabled === 'boolean' ? input.enabled : DEFAULT_LEVELING_SETTINGS.enabled,
      difficulty,
      xpPerLevel,
      ...(difficulty === 'custom' ? { customXpPerLevel: customXp } : {}),
      safeConsequence: String(input.safeConsequence ?? DEFAULT_LEVELING_SETTINGS.safeConsequence).trim().slice(0, 500),
      monthlyRewardSpendCap: Math.round(boundedNumber(input.monthlyRewardSpendCap, DEFAULT_LEVELING_SETTINGS.monthlyRewardSpendCap, 1, 10_000_000)),
      sources
    }
  }

  // ── Empire HUD (plan 2026-11-17-empire-hud.md): hole.fm RP + the cut season ─────────────────────────────

  /**
   * One hole.fm RP event into the reward ledger, once: the reward event id IS the hole.fm event id, so a repeated read, a restart
   * or a second client returns the existing row. XP comes from Self's own (tunable) source rule; an event with amount 0 (an MIT
   * ticked without an outcome) records 0 XP. Coins are always 0: RP never buys money perks.
   */
  recordGameProgression(input: { id: string; source: ProgressionSource; amount: number; occurredAt?: string; note: string; boost?: number }): { created: boolean; event?: RewardEvent } {
    this.ensureProgressionMigration()
    if (this.get('rewardEvents', input.id)) return { created: false }
    const settings = this.getProgressionSettings()
    const rule = settings.sources[input.source]
    if (!settings.enabled || !rule?.enabled) return { created: false }
    const occurredAt = input.occurredAt && Number.isFinite(Date.parse(input.occurredAt)) ? new Date(input.occurredAt).toISOString() : now()
    const event = this.appendProgressionEvent({
      // Loop v2 weekly 2x: hole.fm marks work on the week's tightest step with boost 2 (the only multiplier honoured).
      id: input.id, sourceId: input.id, source: input.source, kind: 'earned', xp: input.amount > 0 ? rule.xp * (input.boost === 2 ? 2 : 1) : 0, coins: 0,
      date: localDateKey(new Date(occurredAt)), occurredAt, note: `${rule.label}: ${input.note}`.slice(0, 300),
      metadata: { holefm: true, requestedAmount: input.amount, ...(input.boost === 2 ? { boost: 2 } : {}) }
    })
    return { created: true, event }
  }

  private seasonObservations(metricId: string): Array<{ date: string; value: number }> {
    return (this.list('observations') as MetricObservation[])
      .filter((row) => row.metricId === metricId && typeof row.numericValue === 'number' && Number.isFinite(row.numericValue))
      .map((row) => ({ date: String(row.date), value: Number(row.numericValue), at: String(row.updatedAt ?? row.createdAt ?? '') }))
      .sort((left, right) => left.date.localeCompare(right.date) || left.at.localeCompare(right.at))
      .map(({ date, value }) => ({ date, value }))
  }

  private seasonLatest(metricId: string, date: string, withinDays?: number): { date: string; value: number } | undefined {
    const from = withinDays === undefined ? '' : seasonAddDays(date, -(withinDays - 1))
    return this.seasonObservations(metricId).filter((row) => row.date <= date && row.date >= from).at(-1)
  }

  getSeason(): SeasonRecord | null {
    try {
      const parsed = JSON.parse(this.getSetting(SEASON_SETTING_KEY) ?? 'null') as Partial<SeasonRecord> | null
      if (!parsed || !parsed.endDate || !parsed.startedAt) return null
      // First-cut records (no segment fields) read as one segment from the season start.
      return {
        goalType: 'bodyfat', goalValue: Number(parsed.targetBodyFat), bandHalfWidth: SEASON_BAND_HALF_WIDTH, proteinGPerKgLean: SEASON_PROTEIN_G_PER_KG_LEAN,
        segmentStart: parsed.startedAt, segmentWeightKg: Number(parsed.startWeightKg), segmentBodyFat: Number(parsed.startBodyFat),
        targetWeightKg: seasonGoal(Number(parsed.startWeightKg), Number(parsed.startBodyFat), { targetBodyFat: Number(parsed.targetBodyFat) }).targetWeightKg,
        ...parsed
      } as SeasonRecord
    } catch { return null }
  }

  getSeasonHistory(): SeasonHistoryRow[] {
    try {
      const rows = JSON.parse(this.getSetting(SEASON_HISTORY_KEY) ?? '[]') as SeasonHistoryRow[]
      return Array.isArray(rows) ? rows : []
    } catch { return [] }
  }

  private archiveSeason(season: SeasonRecord, today: string, reason: SeasonHistoryRow['reason']): void {
    const history = this.getSeasonHistory()
    history.push({ ...season, endedAt: today, endedEarly: today < season.endDate, reason })
    this.setSetting(SEASON_HISTORY_KEY, JSON.stringify(history.slice(-50)))
  }

  /**
   * The season editor (Vincent 2026-11-17: "fully customisable"): kind (cut / bulk / maintain), ONE goal (fat to lose kg, target body
   * fat % or target weight; the others are derived with lean mass held), an end date OR a pace preset, protein (default 2.8 g per kg
   * lean mass) and the deficit band half-width (default 100 kcal). A pace over 1 % of bodyweight a week is refused ("push the date").
   * An edit mid-season keeps the history (the old record goes to season_history_v1, RP already paid stays) and recomputes from the
   * latest weigh-in; a different kind starts a new season.
   */
  setSeason(input: HudSeasonInput, today = localDateKey()): HudSeasonState {
    const kind: SeasonKind = input.kind === 'bulk' || input.kind === 'maintain' ? input.kind : 'cut'
    const weight = this.seasonLatest('body_weight_kg', today)
    const bodyFat = this.seasonLatest('body_fat_percent', today)
    if (!weight || !bodyFat) throw new Error('Log a weigh-in (weight and body fat) first.')
    const num = (value: unknown) => value === undefined || value === null || value === '' ? undefined : Number(value)
    const fat = num(input.fatToLoseKg), bf = num(input.targetBodyFat), tw = num(input.targetWeightKg)
    const goalType: SeasonRecord['goalType'] = kind === 'maintain' ? 'weight' : fat !== undefined ? 'fat' : tw !== undefined ? 'weight' : 'bodyfat'
    const goalValue = kind === 'maintain' ? (tw ?? weight.value) : goalType === 'fat' ? fat! : goalType === 'weight' ? tw! : bf!
    if (!Number.isFinite(goalValue) || goalValue <= 0) throw new Error('Enter one goal: fat to lose (kg), target body fat % or target weight.')
    if (goalType === 'bodyfat' && (goalValue < 3 || goalValue > 40)) throw new Error('Enter a target body fat between 3 and 40 %.')
    const goal = seasonGoal(weight.value, bodyFat.value, goalType === 'fat' ? { fatToLoseKg: goalValue } : goalType === 'weight' ? { targetWeightKg: goalValue } : { targetBodyFat: goalValue })
    if (kind === 'cut' && !(goal.changeKg > 0)) throw new Error('A cut needs a goal below your current weight.')
    if (kind === 'bulk' && !(goal.changeKg < 0)) throw new Error('A bulk needs a goal above your current weight.')
    const pace = num(input.paceKgWeek)
    let endDate = String(input.endDate ?? '').slice(0, 10)
    if (kind !== 'maintain' && pace !== undefined) {
      if (!(pace > 0)) throw new Error('Choose a pace in kg per week.')
      endDate = seasonAddDays(today, Math.ceil(Math.abs(goal.changeKg) / pace * 7))
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(endDate) || endDate <= today) throw new Error('Choose an end date after today, or a pace.')
    const band = num(input.bandHalfWidth)
    const plan = seasonPlan({ weightKg: weight.value, bodyFat: bodyFat.value, targetWeightKg: goal.targetWeightKg, weeksLeft: seasonDaysBetween(today, endDate) / 7,
      ...(kind !== 'maintain' && pace !== undefined ? { paceKgWeek: pace } : {}) })
    if (kind !== 'maintain' && plan.tooFast) throw new Error('Too fast: that needs more than 1 % of your weight a week. Push the date.')
    const perLean = num(input.proteinGPerKgLean) ?? SEASON_PROTEIN_G_PER_KG_LEAN
    const proteinTarget = num(input.proteinTargetG)
    const current = this.getSeason()
    if (current) this.archiveSeason(current, today, current.kind === kind ? 'edited' : 'switched')
    const record: SeasonRecord = {
      kind, goalType, goalValue, targetWeightKg: Math.round(goal.targetWeightKg * 100) / 100, targetBodyFat: Math.round(goal.targetBodyFat * 10) / 10, endDate,
      ...(kind !== 'maintain' && pace !== undefined ? { paceKgWeek: pace } : {}),
      startedAt: current && current.kind === kind ? current.startedAt : today,
      segmentStart: today, segmentWeightKg: weight.value, segmentBodyFat: bodyFat.value,
      proteinGPerKgLean: perLean, proteinTargetG: proteinTarget && proteinTarget > 0 ? Math.round(proteinTarget) : Math.round(perLean * goal.leanKg),
      bandHalfWidth: band !== undefined && band >= 0 && band <= 1000 ? Math.round(band) : SEASON_BAND_HALF_WIDTH
    }
    this.setSetting(SEASON_SETTING_KEY, JSON.stringify(record))
    this.ensureSeasonMetrics()
    return this.seasonState(today)
  }

  /** Ends the season now. Ending before the end date pays no finale RP (only a season that reaches its end date can). */
  endSeason(today = localDateKey()): HudSeasonState {
    const current = this.getSeason()
    if (current) {
      this.archiveSeason(current, today, 'ended')
      this.setSetting(SEASON_SETTING_KEY, 'null')
    }
    return this.seasonState(today)
  }

  /** meals_prepped and workout_volume_kg (for "beat your last session"), created once; a person who deletes one keeps it deleted. */
  private ensureSeasonMetrics(): void {
    const metrics: Array<[string, string, string, string]> = [
      ['meals_prepped', 'Meals prepped', 'meals', 'Meals prepared ahead for the season. Any value of 1 or more counts as meal prep for the day.'],
      ['workout_volume_kg', 'Workout volume', 'kg', 'Session volume (sets x reps x kg). Beating your last session pays RP in a season.']
    ]
    for (const [id, title, unit, description] of metrics) {
      const flag = `season_metric_created:${id}`
      if (this.getSetting(flag) || this.getWorkspaceRecord('db_metrics', id)) continue
      this.saveWorkspaceRecord('db_metrics', { id, title, unit, description, domainId: 'body', valueType: 'number', direction: 'higher_better',
        aggregation: id === 'meals_prepped' ? 'sum' : 'last', inputFrequency: 'daily', status: 'Active', showInTodayOutput: false })
      this.setSetting(flag, '1')
    }
  }

  seasonState(date = localDateKey()): HudSeasonState {
    const season = this.getSeason()
    const empty: HudSeasonState = { set: false, weekOf: 0, weeks: 0, deficitBand: null, paceKgWeek: null, onPace: null, toGoKg: null, tooFast: false, needWeighIn: false, message: 'Set your cut goal' }
    if (!season) return empty
    const totalDays = Math.max(1, seasonDaysBetween(season.startedAt, season.endDate))
    const elapsed = Math.max(0, Math.min(totalDays, seasonDaysBetween(season.startedAt, date)))
    const recent = this.seasonLatest('body_weight_kg', date, SEASON_WEIGH_IN_DAYS)
    const weight = (recent ?? this.seasonLatest('body_weight_kg', date))?.value ?? season.segmentWeightKg
    const bodyFat = this.seasonLatest('body_fat_percent', date)?.value ?? season.segmentBodyFat
    const plan = seasonPlan({ weightKg: weight, bodyFat, targetWeightKg: season.targetWeightKg, weeksLeft: Math.max(1, seasonDaysBetween(date, season.endDate)) / 7,
      bandHalfWidth: season.bandHalfWidth, ...(season.paceKgWeek ? { paceKgWeek: season.paceKgWeek } : {}) })
    // The planned line runs from the latest edit's weigh-in to the target by the end date.
    const segDays = Math.max(1, seasonDaysBetween(season.segmentStart, season.endDate))
    const segElapsed = Math.max(0, Math.min(segDays, seasonDaysBetween(season.segmentStart, date)))
    const planned = season.segmentWeightKg + (season.targetWeightKg - season.segmentWeightKg) * (segElapsed / segDays)
    const needWeighIn = !recent
    const onPace = needWeighIn ? null
      : season.kind === 'cut' ? recent.value <= planned + SEASON_PACE_SLACK_KG
        : season.kind === 'bulk' ? recent.value >= planned - SEASON_PACE_SLACK_KG
          : Math.abs(recent.value - season.targetWeightKg) <= 1
    const tooFast = season.kind !== 'maintain' && plan.tooFast
    const band: [number, number] = season.kind === 'maintain' ? [-season.bandHalfWidth, season.bandHalfWidth] : plan.deficitBand
    return {
      set: true, kind: season.kind, targetBodyFat: season.targetBodyFat, targetWeightKg: season.targetWeightKg, endDate: season.endDate,
      goalType: season.goalType, goalValue: season.goalValue, bandHalfWidth: season.bandHalfWidth, proteinGPerKgLean: season.proteinGPerKgLean,
      ...(season.paceKgWeek ? { pacePreset: season.paceKgWeek } : {}),
      weekOf: Math.min(Math.ceil(totalDays / 7), Math.floor(elapsed / 7) + 1), weeks: Math.ceil(totalDays / 7),
      deficitBand: band, paceKgWeek: season.kind === 'maintain' ? 0 : plan.paceKgWeek, onPace, toGoKg: season.kind === 'maintain' ? 0 : plan.toGoKg,
      tooFast, needWeighIn, proteinTargetG: season.proteinTargetG,
      message: needWeighIn ? 'Log a weigh-in' : tooFast ? 'Too fast: push the date' : onPace ? 'On pace' : 'Behind pace'
    }
  }

  /** Which body dailies already paid on a day (ids body:<date>:<kind>). */
  seasonDailiesDone(date = localDateKey()): Record<string, boolean> {
    return Object.fromEntries(['deficit', 'protein', 'pr', 'mealprep'].map((kind) => [kind, Boolean(this.get('rewardEvents', `body:${date}:${kind}`))]))
  }

  /**
   * Body RP for a day, each kind once (id body:<date>:<kind>). Nothing at all without a season. Missing a daily costs nothing.
   * Returns how many new events were written.
   */
  /**
   * Loop v2 (plan 2026-11-18 Task 3, Vincent: "miss floor drain it"). Judges each CLOSED floor day in the HUD timezone, once by id:
   * a missed daily floor drains FLOOR_DRAIN health (floor:<day>:<floorId>); all daily floors held refills FLOOR_REFILL and pays
   * floor_day_complete (floorday:<day>), with streak bonuses on the 7th and 28th day in a row. Weekly floors are judged once,
   * after their Monday-Sunday week closes (dated that Sunday). Days before loopv2_floor_start never drain (set on first run).
   * The drain never kills: death stays the week-close system's call. Returns the number of new events.
   */
  reconcileFloorDays(now: Date = new Date(), earliest?: string): number {
    this.ensureProgressionMigration()
    const timeZone = this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const today = hudDateKey(now, timeZone)
    let start = this.getSetting('loopv2_floor_start')
    if (!start) { this.setSetting('loopv2_floor_start', today); start = today }
    const yesterday = addDateKeyDays(today, -1)
    let from = earliest && earliest > start ? earliest : start
    if (!earliest && from < addDateKeyDays(today, -7)) from = addDateKeyDays(today, -7)
    const preset = this.exportPreset()
    const observations = this.list('observations') as MetricObservation[]
    const noon = (day: string) => new Date(`${day}T12:00:00Z`)
    const tracked = (floor: FloorDefinition, day: string) => (!floor.trackFrom || day >= floor.trackFrom.slice(0, 10)) && (!floor.trackUntil || day <= floor.trackUntil.slice(0, 10))
    let made = 0
    const health = (delta: number) => {
      const character = this.getCharacterState()
      if (!character.alive) return
      const next = Math.max(Math.min(character.health, 1), Math.min(character.maxHealth, character.health + delta))
      if (next !== character.health) this.upsert('characterStates', { ...character, health: next, updatedAt: now.toISOString() } as unknown as EntityRecord)
    }
    const drain = (day: string, floor: { id: string; name: string }, why: string) => {
      const id = `floor:${day}:${floor.id}`
      if (this.get('rewardEvents', id)) return
      this.insertRewardEvent({ id, sourceId: id, source: 'system', kind: 'penalty', xp: 0, coins: 0, date: day, occurredAt: now.toISOString(),
        note: `${floor.name} missed: ${why}`.slice(0, 300), metadata: { floorId: floor.id, floorName: floor.name, healthDelta: -FLOOR_DRAIN } })
      health(-FLOOR_DRAIN)
      made += 1
    }
    for (let day = from; day <= yesterday; day = addDateKeyDays(day, 1)) {
      const defs = preset.floors.filter((floor) => floor.active && tracked(floor, day))
      const floors = buildFloorsToday(defs, preset.metrics, observations, noon(day), 'UTC')
      const daily = floors.filter((floor) => floor.period === 'day')
      for (const floor of daily) if (!floor.held) drain(day, floor, `${Math.round(floor.value)} of ${floor.target}`)
      // Weekly floors: judged on their week's Sunday, once the week is closed.
      if (new Date(`${day}T00:00:00Z`).getUTCDay() === 0)
        for (const floor of floors) if (floor.period === 'week' && !floor.held) drain(day, floor, `${floor.value} of ${floor.target} this week`)
      if (daily.length && daily.every((floor) => floor.held) && !this.get('rewardEvents', `floorday:${day}`)) {
        const paid = this.recordGameProgression({ id: `floorday:${day}`, source: 'floor_day_complete', amount: 1, occurredAt: `${day}T12:00:00.000Z`, note: `${daily.length} floors held` })
        if (paid.created) { made += 1; health(FLOOR_REFILL) }
        let run = 0
        for (let back = day; this.get('rewardEvents', `floorday:${back}`); back = addDateKeyDays(back, -1)) run += 1
        if (run === 7 && this.recordGameProgression({ id: `streak7:${day}`, source: 'floor_streak_7', amount: 1, occurredAt: `${day}T12:00:00.000Z`, note: '7 days in a row' }).created) made += 1
        if (run === 28 && this.recordGameProgression({ id: `streak28:${day}`, source: 'floor_streak_28', amount: 1, occurredAt: `${day}T12:00:00.000Z`, note: '28 days in a row' }).created) made += 1
      }
    }
    return made
  }

  reconcileSeasonRewards(date = localDateKey()): number {
    const season = this.getSeason()
    if (!season || date < season.startedAt) return 0
    let made = 0
    const award = (kind: string, source: ProgressionSource, day: string, note: string): boolean => {
      const result = this.recordGameProgression({ id: `body:${day}:${kind}`, source, amount: 1, occurredAt: `${day}T12:00:00.000Z`, note })
      if (result.created) made += 1
      return Boolean(this.get('rewardEvents', `body:${day}:${kind}`))
    }
    const value = (metricId: string, day: string) => this.seasonObservations(metricId).filter((row) => row.date === day).at(-1)?.value ?? null
    if (date <= season.endDate) {
      const state = this.seasonState(date)
      const deficit = this.getFitnessSummary(date).deficit
      const band = state.deficitBand
      const deficitOk = band !== null && deficit !== null && deficit >= band[0] && deficit <= band[1] && award('deficit', 'body_deficit', date, `deficit ${Math.round(deficit)} kcal in band`)
      const protein = value('protein_grams', date)
      const proteinOk = protein !== null && protein >= season.proteinTargetG && award('protein', 'body_protein', date, `protein ${protein} g`)
      const volume = value('workout_volume_kg', date)
      const previous = this.seasonObservations('workout_volume_kg').filter((row) => row.date < date).at(-1)
      if (volume !== null && previous && volume > previous.value) award('pr', 'body_pr', date, `${volume} kg beats ${previous.value} kg`)
      const meals = value('meals_prepped', date)
      const mealsOk = meals !== null && meals >= 1 && award('mealprep', 'body_mealprep', date, `${meals} meals prepped`)
      // Nov 18 (Vincent): deficit + protein are one food target; meal prep is weekly, so it no longer gates the daily bonus.
      void mealsOk
      if (deficitOk && proteinOk) award('dailies', 'body_all_dailies', date, 'food on target')
      // Week on pace: each finished season week, judged on its own last weigh-in.
      for (let end = seasonAddDays(season.startedAt, 6); end <= date && end <= season.endDate; end = seasonAddDays(end, 7)) {
        if (this.get('rewardEvents', `body:${end}:week_pace`)) continue
        if (this.seasonState(end).onPace === true) award('week_pace', 'body_week_pace', end, 'week on pace')
      }
    }
    if (date >= season.endDate && season.kind === 'cut') {
      const bodyFat = this.seasonLatest('body_fat_percent', date)
      if (bodyFat && bodyFat.date >= season.endDate && bodyFat.value <= season.targetBodyFat)
        award('finale', 'body_finale', season.endDate, `reached ${bodyFat.value} % body fat`)
    }
    return made
  }

  getProgressionSettings(): LevelingSettings {
    let parsed: Partial<LevelingSettings> = {}
    try {
      parsed = JSON.parse(this.getSetting(PROGRESSION_SETTINGS_KEY) ?? '{}') as Partial<LevelingSettings>
    } catch {
      parsed = {}
    }
    return this.sanitizeLevelingSettings(parsed)
  }

  updateProgressionSettings(patch: LevelingSettingsPatch): LevelingSettings {
    this.ensureProgressionMigration()
    const current = this.getProgressionSettings()
    const patchedSources = Object.fromEntries(
      (Object.keys(current.sources) as ProgressionSource[]).map((source) => [
        source,
        { ...current.sources[source], ...(patch.sources?.[source] ?? {}) }
      ])
    ) as LevelingSettings['sources']
    const merged = this.sanitizeLevelingSettings({
      ...current,
      ...patch,
      sources: patchedSources
    })
    if (merged.xpPerLevel !== current.xpPerLevel) {
      const totalXp = this.progressionTotals().xp
      const state = this.progressionLevelState(totalXp)
      const atBoundary = state.currentLevelXp === 0 && totalXp === state.levelStartXp
      const epoch: LevelEpoch = {
        id: `epoch_${Date.now()}_${randomUUID()}`,
        startsAtXp: atBoundary ? totalXp : state.levelStartXp + state.requiredXp,
        startsAtLevel: atBoundary ? state.level : state.level + 1,
        xpPerLevel: merged.xpPerLevel,
        difficulty: merged.difficulty,
        createdAt: now()
      }
      this.upsert('levelEpochs', epoch as unknown as EntityRecord)
    }
    this.setSetting(PROGRESSION_SETTINGS_KEY, JSON.stringify(merged))
    return merged
  }

  private insertRewardEvent(event: RewardEvent): RewardEvent {
    const existing = this.get('rewardEvents', event.id) as unknown as RewardEvent | undefined
    if (existing) return existing
    const table = ENTITY_TABLES.rewardEvents
    this.db.prepare(`INSERT OR IGNORE INTO ${table}(id, data_json, created_at, updated_at) VALUES (?, ?, ?, ?)`)
      .run(event.id, JSON.stringify(event), event.occurredAt, event.occurredAt)
    return this.get('rewardEvents', event.id) as unknown as RewardEvent
  }

  private progressionEvents(): RewardEvent[] {
    return (this.list('rewardEvents') as unknown as RewardEvent[])
      .sort((left, right) => left.occurredAt.localeCompare(right.occurredAt) || left.id.localeCompare(right.id))
  }

  private progressionTotals(events = this.progressionEvents()): { xp: number; coins: number } {
    return events.reduce((total, event) => ({ xp: total.xp + event.xp, coins: total.coins + event.coins }), { xp: 0, coins: 0 })
  }

  private progressionLevelState(totalXp: number): {
    level: number
    currentLevelXp: number
    requiredXp: number
    xpRemaining: number
    levelStartXp: number
  } {
    const rewardEvents = this.list('rewardEvents') as unknown as RewardEvent[]
    const latestReset = rewardEvents
      .filter((event) => event.metadata?.progressionReset === true)
      .sort((left, right) => right.occurredAt.localeCompare(left.occurredAt))[0]
    const resetAt = latestReset?.occurredAt
    const epochs = (this.list('levelEpochs') as unknown as LevelEpoch[])
      .filter((epoch) => !resetAt || epoch.createdAt >= resetAt)
      .sort((left, right) => left.startsAtXp - right.startsAtXp || left.createdAt.localeCompare(right.createdAt))
    const fallback: LevelEpoch = {
      id: 'epoch_default', startsAtXp: 0, startsAtLevel: 1,
      xpPerLevel: this.getProgressionSettings().xpPerLevel,
      difficulty: this.getProgressionSettings().difficulty,
      createdAt: new Date(0).toISOString()
    }
    let epoch = epochs[0] ?? fallback
    for (const candidate of epochs) if (candidate.startsAtXp <= totalXp) epoch = candidate
    let requiredXp = Math.max(1, Math.round(epoch.xpPerLevel))
    const relativeXp = totalXp - epoch.startsAtXp
    const levelOffset = Math.floor(relativeXp / requiredXp)
    let level = Math.max(1, epoch.startsAtLevel + levelOffset)
    let levelStartXp = epoch.startsAtXp + (level - epoch.startsAtLevel) * requiredXp
    const baselineEpoch = resetAt ? undefined : epochs.find((candidate) => candidate.id === 'epoch_migration_v1') ?? epochs[0]
    if (baselineEpoch && level < baselineEpoch.startsAtLevel) {
      level = baselineEpoch.startsAtLevel
      levelStartXp = baselineEpoch.startsAtXp
      requiredXp = Math.max(1, baselineEpoch.xpPerLevel)
    }
    const levelUps = rewardEvents
      .filter((event) => event.kind === 'level_up' && Number(event.metadata?.level ?? 0) > 0)
      .filter((event) => !resetAt || event.occurredAt >= resetAt)
      .sort((left, right) => Number(right.metadata?.level ?? 0) - Number(left.metadata?.level ?? 0))
    const highest = levelUps[0]
    const highestLevel = Number(highest?.metadata?.level ?? 0)
    if (highestLevel > level) {
      level = highestLevel
      levelStartXp = Number(highest?.metadata?.levelStartXp ?? totalXp)
      requiredXp = Math.max(1, Number(highest?.metadata?.requiredXp ?? requiredXp))
    }
    const currentLevelXp = Math.max(0, totalXp - levelStartXp)
    return {
      level,
      currentLevelXp,
      requiredXp,
      xpRemaining: Math.max(0, requiredXp - currentLevelXp),
      levelStartXp
    }
  }

  private appendProgressionEvent(input: Omit<RewardEvent, 'occurredAt'> & { occurredAt?: string }): RewardEvent {
    const existing = this.get('rewardEvents', input.id) as unknown as RewardEvent | undefined
    if (existing) return existing
    const before = this.progressionLevelState(this.progressionTotals().xp)
    const occurredAt = input.occurredAt ?? now()
    const event: RewardEvent = { ...input, occurredAt }
    const stored = this.insertRewardEvent(event)
    const after = this.progressionLevelState(this.progressionTotals().xp)
    const levelRule = this.getProgressionSettings().sources.level_up
    const levelMultiplier = this.getCharacterState().earningMultiplier
    if (after.level > before.level) {
      const latestReset = this.progressionEvents().filter((candidate) => candidate.metadata?.progressionReset === true).at(-1)
      const levelCycle = latestReset ? `${stableKey(latestReset.id)}_` : ''
      for (let level = before.level + 1; level <= after.level; level += 1) {
        this.insertRewardEvent({
          id: `level_up_${levelCycle}${level}`,
          sourceId: `level_up:${levelCycle}${level}`,
          source: 'level_up',
          kind: 'level_up',
          xp: 0,
          coins: levelRule.enabled ? Math.round(levelRule.coins * levelMultiplier) : 0,
          date: input.date,
          occurredAt,
          note: `${levelRule.label}: reached Level ${level}`,
          metadata: {
            level,
            levelStartXp: after.levelStartXp,
            requiredXp: after.requiredXp,
            frozenXpPerUnit: 0,
            frozenCoinsPerUnit: levelRule.coins,
            frozenEarningMultiplier: levelMultiplier,
            frozenLimit: levelRule.limit ?? 0,
            frozenLimitWindow: levelRule.limitWindow
          }
        })
      }
    }
    return stored
  }

  private reconcileProgressionSource(
    sourceId: string,
    source: ProgressionSource | 'system',
    desiredXp: number,
    desiredCoins: number,
    date: string,
    note: string,
    weekStart?: string,
    rate?: {
      quantity: number
      xpPerUnit: number
      coinsPerUnit: number
      limit?: number
      limitWindow?: ProgressionSourceRule['limitWindow']
      unitMinutes?: number
      earningMultiplier?: number
    },
    metadata?: Record<string, unknown>
  ): RewardEvent | undefined {
    const current = this.progressionEvents().filter((event) => event.sourceId === sourceId)
    const totals = this.progressionTotals(current)
    const firstMetadata = current[0]?.metadata ?? {}
    const lastMetadata = current.at(-1)?.metadata ?? {}
    // Reward rates are live for the next unit of evidence. Earlier units retain
    // the XP/Coins already recorded in the immutable reward ledger.
    const appliedXpPerUnit = Number(rate?.xpPerUnit ?? firstMetadata.frozenXpPerUnit ?? desiredXp)
    const appliedCoinsPerUnit = Number(rate?.coinsPerUnit ?? firstMetadata.frozenCoinsPerUnit ?? desiredCoins)
    const frozenLimitValue = rate?.limit ?? firstMetadata.frozenLimit
    const configuredLimit = frozenLimitValue === undefined || frozenLimitValue === null
      ? undefined
      : Math.max(0, Math.round(Number(frozenLimitValue)))
    const frozenLimitWindow = String(rate?.limitWindow ?? firstMetadata.frozenLimitWindow ?? '')
    const frozenUnitMinutes = rate?.unitMinutes === undefined && firstMetadata.frozenUnitMinutes === undefined
      ? undefined
      : Math.max(1, Number(firstMetadata.frozenUnitMinutes ?? rate?.unitMinutes ?? 1))
    const previousQuantity = Math.max(0, Number(lastMetadata.quantity ?? 0))
    const cappedQuantity = rate
      ? Math.max(0, configuredLimit && configuredLimit > 0 ? Math.min(configuredLimit, rate.quantity) : rate.quantity)
      : desiredXp === 0 && desiredCoins === 0 ? 0 : 1
    // Lowering a limit must not claw back already-earned rewards. A real
    // evidence correction can still reduce quantity and reverse its reward.
    const quantity = rate && current.length && rate.quantity >= previousQuantity
      ? Math.max(previousQuantity, cappedQuantity)
      : cappedQuantity
    const quantityDelta = rate ? quantity - previousQuantity : 0
    const fixedAllocation = metadata?.recalculateFixedAllocation === true
    const nominalXpDelta = rate && current.length && !fixedAllocation ? Math.round(appliedXpPerUnit * quantityDelta) : undefined
    const nominalCoinsDelta = rate && current.length && !fixedAllocation ? Math.round(appliedCoinsPerUnit * quantityDelta) : undefined
    const nominalDesiredXp = nominalXpDelta === undefined ? (rate ? Math.round(appliedXpPerUnit * quantity) : Math.round(desiredXp)) : totals.xp + nominalXpDelta
    const nominalDesiredCoins = nominalCoinsDelta === undefined ? (rate ? Math.round(appliedCoinsPerUnit * quantity) : Math.round(desiredCoins)) : totals.coins + nominalCoinsDelta
    const appliedMultiplier = Number(rate?.earningMultiplier ?? (source === 'system' || source === 'morning_routine' ? 1 : this.getCharacterState().earningMultiplier))
    const scaledXpDelta = nominalXpDelta === undefined ? undefined : source === 'system' || nominalXpDelta < 0 ? nominalXpDelta : Math.round(nominalXpDelta * appliedMultiplier)
    const scaledCoinsDelta = nominalCoinsDelta === undefined ? undefined : source === 'system' || nominalCoinsDelta < 0 ? nominalCoinsDelta : Math.round(nominalCoinsDelta * appliedMultiplier)
    const scaledDesiredXp = scaledXpDelta === undefined
      ? source === 'system' || nominalDesiredXp < 0 ? nominalDesiredXp : Math.round(nominalDesiredXp * appliedMultiplier)
      : totals.xp + scaledXpDelta
    const scaledDesiredCoins = scaledCoinsDelta === undefined
      ? source === 'system' || nominalDesiredCoins < 0 ? nominalDesiredCoins : Math.round(nominalDesiredCoins * appliedMultiplier)
      : totals.coins + scaledCoinsDelta
    const previousProtectedXp = Math.max(0, Number(lastMetadata.protectedXpCarry ?? 0))
    let protectedXpCarry = previousProtectedXp
    let xp = scaledDesiredXp - totals.xp
    if (xp < 0) {
      // Crossing a level is permanent. A correction may remove only XP in the
      // active bar; the unapplied remainder becomes a source-local carry so it
      // never turns into hidden XP debt against future work.
      const availableBarXp = this.progressionLevelState(this.progressionTotals().xp).currentLevelXp
      const appliedXp = Math.max(xp, -availableBarXp)
      protectedXpCarry += appliedXp - xp
      xp = appliedXp
    }
    const coins = scaledDesiredCoins - totals.coins
    if (xp === 0 && coins === 0 && protectedXpCarry === previousProtectedXp) return undefined
    const previousNominalXp = current.reduce((sum, event) => sum + Number(event.metadata?.nominalXpDelta ?? event.xp), 0)
    const previousNominalCoins = current.reduce((sum, event) => sum + Number(event.metadata?.nominalCoinsDelta ?? event.coins), 0)
    return this.appendProgressionEvent({
      id: `source_${stableKey(sourceId)}_r${current.length + 1}_${scaledDesiredXp}_${scaledDesiredCoins}`,
      sourceId,
      source,
      kind: current.length ? 'correction' : xp < 0 || coins < 0 ? 'penalty' : 'earned',
      xp,
      coins,
      date,
      note,
      weekStart,
      metadata: {
        ...(metadata ?? {}),
        desiredXp: scaledDesiredXp,
        requestedDesiredXp: scaledDesiredXp,
        desiredCoins: scaledDesiredCoins,
        protectedXpCarry,
        nominalXpDelta: nominalXpDelta ?? nominalDesiredXp - previousNominalXp,
        nominalCoinsDelta: nominalCoinsDelta ?? nominalDesiredCoins - previousNominalCoins,
        frozenXpPerUnit: appliedXpPerUnit,
        frozenCoinsPerUnit: appliedCoinsPerUnit,
        frozenEarningMultiplier: appliedMultiplier,
        ...(configuredLimit === undefined ? {} : { frozenLimit: configuredLimit }),
        ...(frozenLimitWindow ? { frozenLimitWindow } : {}),
        ...(frozenUnitMinutes === undefined ? {} : { frozenUnitMinutes }),
        quantity
      }
    })
  }

  private frozenProgressionUnitMinutes(sourceId: string, configuredMinutes: number): number {
    const first = this.progressionEvents().find((event) => event.sourceId === sourceId)
    return Math.max(1, Number(first?.metadata?.frozenUnitMinutes ?? configuredMinutes))
  }

  private awardProgressionSource(source: ProgressionSource, sourceId: string, date: string, note: string, weekStart?: string, metadata?: Record<string, unknown>): RewardEvent | undefined {
    const rule = this.getProgressionSettings().sources[source]
    if (!this.getProgressionSettings().enabled || !rule.enabled) return undefined
    return this.reconcileProgressionSource(sourceId, source, rule.xp, rule.coins, date, `${rule.label}: ${note}`, weekStart, {
      quantity: 1,
      xpPerUnit: rule.xp,
      coinsPerUnit: rule.coins,
      limit: rule.limit,
      limitWindow: rule.limitWindow,
      unitMinutes: rule.unitMinutes
    }, metadata)
  }

  private ensureProgressionMigration(): void {
    if (this.progressionMigrationInProgress || this.getSetting(PROGRESSION_MIGRATION_KEY) === 'complete') return
    this.progressionMigrationInProgress = true
    this.db.exec('BEGIN IMMEDIATE')
    try {
      const settings = this.getProgressionSettings()
      this.setSetting(PROGRESSION_SETTINGS_KEY, JSON.stringify(settings))
      const legacyRewards = this.list('rewards').filter((reward) => !String(reward.id).startsWith('reward_progression_'))
      let legacyXp = 0
      let legacyGems = 0
      for (const reward of legacyRewards) {
        const xp = Math.round(Number(reward.xp ?? 0))
        const coins = Math.round(Number(reward.coins ?? 0))
        const gems = Math.round(Number(reward.gems ?? 0))
        legacyXp += xp
        legacyGems += gems
        const date = dateValueKey(reward.date) ?? dateValueKey(reward.createdAt) ?? localDateKey()
        const occurredAt = typeof reward.createdAt === 'string' && Number.isFinite(Date.parse(reward.createdAt))
          ? reward.createdAt
          : `${date}T12:00:00.000Z`
        this.insertRewardEvent({
          id: `legacy_reward_${stableKey(reward.id)}`,
          sourceId: `legacy:${reward.id}`,
          source: 'legacy',
          kind: xp < 0 || coins < 0 ? 'penalty' : 'earned',
          xp,
          coins,
          date,
          occurredAt,
          note: String(reward.note ?? reward.reason ?? reward.source ?? 'Legacy reward'),
          metadata: { legacyRewardId: reward.id, legacyGems: gems }
        })
      }
      if (legacyGems !== 0) {
        const occurredAt = now()
        this.insertRewardEvent({
          id: 'migration_gems_to_coins_v1',
          sourceId: 'migration:gems_to_coins:v1',
          source: 'system',
          kind: 'migration',
          xp: 0,
          coins: legacyGems * GEM_TO_COIN_RATE,
          date: localDateKey(),
          occurredAt,
          note: `Converted ${legacyGems} legacy Gems at 1 Gem = ${GEM_TO_COIN_RATE} Coins.`,
          metadata: { gems: legacyGems, rate: GEM_TO_COIN_RATE }
        })
      }
      if (!this.list('levelEpochs').length) {
        const legacyRules = this.get('workspaceDatabases', 'db_game_rules')
          ? this.listWorkspaceRecords('db_game_rules').find((rule) => rule.status !== 'Paused') ?? { id: 'default_game_rules' }
          : { id: 'default_game_rules' }
        const legacyBaseXp = Math.max(1, Number(legacyRules.baseXpRequirement ?? 100))
        const legacyCurve = Math.max(1.01, Number(legacyRules.levelCurveMultiplier ?? 1.45))
        const thresholdFor = (level: number): number => level <= 0 ? 0 : Math.round(legacyBaseXp * Math.pow(legacyCurve, level - 1))
        let calculatedLegacyLevel = 0
        while (calculatedLegacyLevel < 999 && legacyXp >= thresholdFor(calculatedLegacyLevel + 1)) calculatedLegacyLevel += 1
        const storedLegacyLevel = Number(this.getSetting('current_level'))
        const rawLegacyLevel = Number.isFinite(storedLegacyLevel) ? Math.max(calculatedLegacyLevel, Math.round(storedLegacyLevel)) : calculatedLegacyLevel
        const legacyLevel = Math.max(1, rawLegacyLevel)
        const legacyBarStart = thresholdFor(rawLegacyLevel)
        const legacyBarXp = Math.max(0, Math.min(settings.xpPerLevel - 1, legacyXp - legacyBarStart))
        this.upsert('levelEpochs', {
          id: 'epoch_migration_v1',
          startsAtXp: legacyXp - legacyBarXp,
          startsAtLevel: legacyLevel,
          xpPerLevel: settings.xpPerLevel,
          difficulty: settings.difficulty,
          createdAt: now()
        } as unknown as EntityRecord)
      }
      if (!this.get('characterStates', 'primary')) {
        const character: CharacterState = {
          id: 'primary', health: CHARACTER_MAX_HEALTH, maxHealth: CHARACTER_MAX_HEALTH,
          earningMultiplier: 1, alive: true, deathCount: 0, updatedAt: now()
        }
        this.upsert('characterStates', character as unknown as EntityRecord)
      }
      this.setSetting(PROGRESSION_MIGRATION_KEY, 'complete')
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    } finally {
      this.progressionMigrationInProgress = false
    }
  }

  private getCharacterState(): CharacterState {
    this.ensureProgressionMigration()
    const stored = this.get('characterStates', 'primary') as unknown as CharacterState | undefined
    return stored ?? {
      id: 'primary', health: CHARACTER_MAX_HEALTH, maxHealth: CHARACTER_MAX_HEALTH,
      earningMultiplier: 1, alive: true, deathCount: 0, updatedAt: now()
    }
  }

  listProgressionRewards(): RewardCatalogItem[] {
    this.ensureProgressionMigration()
    const rewards = (this.list('rewardCatalog') as unknown as RewardCatalogItem[])
      .filter((reward) => !('deletedAt' in reward))
      // Catalog records created before the Available switch existed have no
      // `active` field. Missing means available; only an explicit false hides
      // a reward. This keeps older installs from moving valid milestones into
      // the collapsed "unavailable" section after an update.
      .map((reward) => ({ ...reward, active: reward.active !== false }))
    const date = localDateKey()
    const inputCompletionById = rewards.some((reward) => reward.requiredGoalType === 'input_goal')
      ? new Map(this.performanceGoals(date).map((goal) => [goal.id, Number(goal.inputCompletion ?? 0)]))
      : undefined
    const areaById = rewards.some((reward) => String(reward.requiredAreaId ?? '').trim() && Number(reward.requiredAreaLevel ?? 0) > 0)
      ? new Map(this.getAreaOverview(date).areas.map((area) => [area.id, area]))
      : undefined
    // Claims come from the one reward ledger, so the HUD's Rewards tab and the Leveling page always agree (Empire HUD).
    const claims = new Map<string, number>()
    for (const event of this.progressionEvents()) if (event.kind === 'claim' && String(event.sourceId ?? '').startsWith('claim:'))
      claims.set(String(event.sourceId).slice(6), (claims.get(String(event.sourceId).slice(6)) ?? 0) + 1)
    return rewards
      .map((reward) => {
        const goalRequirement = this.progressionRewardGoalRequirement(reward, date, inputCompletionById)
        const areaRequirement = this.progressionRewardAreaRequirement(reward, date, areaById)
        return { ...reward, claimedCount: claims.get(reward.id) ?? 0, ...(goalRequirement ? { goalRequirement } : {}), ...(areaRequirement ? { areaRequirement } : {}) }
      })
      .sort((left, right) => Number(right.active) - Number(left.active)
        || Number((left.kind ?? 'standard') === 'milestone') - Number((right.kind ?? 'standard') === 'milestone')
        || Number(left.milestoneOrder ?? 0) - Number(right.milestoneOrder ?? 0)
        || left.costCoins - right.costCoins
        || left.title.localeCompare(right.title))
  }

  private progressionRewardGoalRequirement(reward: RewardCatalogItem, date = localDateKey(), inputCompletionById?: Map<string, number>): RewardCatalogItem['goalRequirement'] {
    const type = reward.requiredGoalType
    const id = String(reward.requiredGoalId ?? '').trim()
    if (!id || (type !== 'outcome_goal' && type !== 'input_goal')) return undefined
    const databaseId = type === 'outcome_goal' ? 'db_goals' : 'db_input_goals'
    const goal = this.getWorkspaceRecord(databaseId, id)
    const title = String(goal?.title ?? goal?.name ?? 'Missing goal')
    const statusDone = String(goal?.status ?? '').toLowerCase() === 'done'
    const completed = Boolean(goal) && (statusDone || (type === 'input_goal'
      && Number(inputCompletionById?.get(id) ?? this.performanceGoals(date).find((candidate) => candidate.id === id)?.inputCompletion ?? 0) >= 100))
    return { type, id, title, completed }
  }

  private progressionRewardAreaRequirement(reward: RewardCatalogItem, date = localDateKey(), areaById?: Map<string, AreaProgress>): RewardCatalogItem['areaRequirement'] {
    const id = String(reward.requiredAreaId ?? '').trim()
    const requiredLevel = Math.max(0, Math.round(Number(reward.requiredAreaLevel ?? 0)))
    if (!id || requiredLevel <= 0) return undefined
    const area = areaById?.get(id) ?? this.getAreaOverview(date).areas.find((candidate) => candidate.id === id)
    if (!area) return { id, title: 'Missing Area', level: 0, requiredLevel, completed: false }
    return { id, title: area.title, level: area.level, requiredLevel, completed: area.level >= requiredLevel }
  }

  private rewardMarketSummary(date = localDateKey()): RewardMarketSummary {
    const month = date.slice(0, 7)
    const monthlyCap = this.getProgressionSettings().monthlyRewardSpendCap
    const spentThisMonth = this.progressionEvents()
      .filter((event) => event.kind === 'claim' && event.source === 'shop' && event.date.startsWith(month))
      .reduce((sum, event) => sum + Math.max(0, -Number(event.coins ?? 0)), 0)
    const unlockGoal = this.listWorkspaceRecords('db_goals').find((goal) => {
      if (goal.unlocksUnlimitedRewardMarket !== true || String(goal.status ?? '').toLowerCase() !== 'done') return false
      return String(goal.rewardMarketUnlockedMonth ?? '') === month || dateValueKey(goal.completedAt)?.startsWith(month) === true
    })
    return {
      month,
      monthlyCap,
      spentThisMonth,
      remainingThisMonth: Math.max(0, monthlyCap - spentThisMonth),
      unlimited: Boolean(unlockGoal),
      ...(unlockGoal ? { unlockedByGoal: { id: unlockGoal.id, title: String(unlockGoal.title ?? unlockGoal.name ?? 'Outcome Goal') } } : {})
    }
  }

  saveProgressionReward(input: Partial<RewardCatalogItem> & Pick<RewardCatalogItem, 'id' | 'title' | 'costCoins'>): RewardCatalogItem {
    this.ensureProgressionMigration()
    const id = stableKey(String(input.id).trim())
    const existing = this.get('rewardCatalog', id) as unknown as RewardCatalogItem | undefined
    const timestamp = now()
    const imageUrl = String(input.imageUrl ?? '').trim()
    if (imageUrl && !/^data:image\/(?:png|jpe?g|webp|gif);base64,/i.test(imageUrl) && !/^https:\/\//i.test(imageUrl)) {
      throw new Error('Reward images must be an uploaded image or a secure image URL.')
    }
    if (imageUrl.length > 2_500_000) throw new Error('Reward image is too large. Choose a smaller image.')
    const requiredGoalType = input.requiredGoalType === 'outcome_goal' || input.requiredGoalType === 'input_goal'
      ? input.requiredGoalType
      : undefined
    const requiredGoalId = requiredGoalType ? String(input.requiredGoalId ?? '').trim() : ''
    if (requiredGoalType && requiredGoalId) {
      const databaseId = requiredGoalType === 'outcome_goal' ? 'db_goals' : 'db_input_goals'
      if (!this.getWorkspaceRecord(databaseId, requiredGoalId)) throw new Error('Choose an existing Goal or Input Goal for this reward lock.')
    }
    const requiredAreaId = String(input.requiredAreaId ?? '').trim()
    const requiredAreaLevel = Math.max(0, Math.round(Number(input.requiredAreaLevel ?? 0)))
    if ((requiredAreaId && requiredAreaLevel <= 0) || (!requiredAreaId && requiredAreaLevel > 0)) {
      throw new Error('Choose both an Area and an Area level for this reward lock.')
    }
    if (requiredAreaId && !this.getWorkspaceRecord('db_areas', requiredAreaId)) throw new Error('Choose an existing Area for this reward lock.')
    const requiredBalanceMinor = Math.round(boundedNumber(input.requiredBalanceMinor, 0, 0, Number.MAX_SAFE_INTEGER))
    const requiredCurrentMonthRevenueMinor = Math.round(boundedNumber(input.requiredCurrentMonthRevenueMinor, 0, 0, Number.MAX_SAFE_INTEGER))
    const requiredAverageMonthlyRevenueMinor = Math.round(boundedNumber(input.requiredAverageMonthlyRevenueMinor, 0, 0, Number.MAX_SAFE_INTEGER))
    const reward: RewardCatalogItem = {
      id,
      title: String(input.title).trim().slice(0, 120),
      ...(String(input.description ?? '').trim() ? { description: String(input.description).trim().slice(0, 2_000) } : {}),
      ...(String(input.category ?? '').trim() ? { category: String(input.category).trim().slice(0, 60) } : {}),
      kind: input.kind === 'milestone' ? 'milestone' : 'standard',
      ...(input.kind === 'milestone' ? { milestoneOrder: Math.round(boundedNumber(input.milestoneOrder, 1, 1, 10_000)) } : {}),
      ...(imageUrl ? { imageUrl } : {}),
      costCoins: Math.round(boundedNumber(input.costCoins, 0, 0, 10_000_000)),
      repeatable: input.repeatable === true,
      ...(input.requiredLevel === undefined ? {} : { requiredLevel: Math.round(boundedNumber(input.requiredLevel, 1, 1, 10_000)) }),
      ...(requiredAreaId && requiredAreaLevel > 0 ? { requiredAreaId, requiredAreaLevel } : {}),
      ...(requiredBalanceMinor > 0 ? { requiredBalanceMinor } : {}),
      ...(requiredCurrentMonthRevenueMinor > 0 ? { requiredCurrentMonthRevenueMinor } : {}),
      ...(requiredAverageMonthlyRevenueMinor > 0 ? { requiredAverageMonthlyRevenueMinor } : {}),
      ...(requiredGoalType && requiredGoalId ? { requiredGoalType, requiredGoalId } : {}),
      ...(input.restoreHp === undefined ? {} : { restoreHp: Math.round(boundedNumber(input.restoreHp, 0, 0, 10_000)) }),
      active: input.active !== false,
      createdAt: existing?.createdAt ?? timestamp,
      updatedAt: timestamp
    }
    if (!reward.id || !reward.title) throw new Error('A reward needs an id and title.')
    return this.upsert('rewardCatalog', reward as unknown as EntityRecord) as unknown as RewardCatalogItem
  }

  deleteProgressionReward(id: string): void {
    this.ensureProgressionMigration()
    const reward = this.get('rewardCatalog', id)
    if (!reward) return
    this.quietUpdate('rewardCatalog', id, { active: false, deletedAt: now() })
  }

  claimProgressionReward(input: RewardClaimInput, financials?: AccountingMotivationSummary): RewardClaimResult {
    this.ensureProgressionMigration()
    const mutationId = stableKey(String(input.mutationId ?? '').trim())
    if (!mutationId) throw new Error('A stable mutationId is required.')
    const eventId = `claim_${mutationId}`
    const existingEvent = this.get('rewardEvents', eventId) as unknown as RewardEvent | undefined
    const rewardId = stableKey(String(input.rewardId ?? '').trim())
    const reward = this.get('rewardCatalog', rewardId) as unknown as RewardCatalogItem | undefined
    if (existingEvent) {
      if (String(existingEvent.metadata?.rewardId ?? '') !== rewardId) {
        throw new Error('This mutationId was already used for a different reward.')
      }
      if (!reward) throw new Error('The reward for this completed claim is no longer available.')
      return { claimed: true, event: existingEvent, reward, summary: this.getProgressionSummary(financials) }
    }
    if (!reward || 'deletedAt' in reward) throw new Error('Reward not found.')
    if (reward.active === false) throw new Error('This reward is inactive.')
    const summary = this.getProgressionSummary(financials)
    if (reward.requiredLevel && summary.level < reward.requiredLevel) throw new Error(`Reach Level ${reward.requiredLevel} first.`)
    const goalRequirement = this.progressionRewardGoalRequirement(reward)
    if (goalRequirement && !goalRequirement.completed) throw new Error(`Complete ${goalRequirement.title} first.`)
    const areaRequirement = this.progressionRewardAreaRequirement(reward)
    if (areaRequirement && !areaRequirement.completed) throw new Error(`Reach ${areaRequirement.title} Level ${areaRequirement.requiredLevel} first.`)
    const financialLock = rewardFinancialLockState(reward, financials)
    if (financialLock.configured && !financialLock.available) throw new Error('Accounting is unavailable. Open Accounting before claiming this reward.')
    const blockedFinancial = financialLock.checks.find((check) => !check.completed)
    if (blockedFinancial) {
      throw new Error(`${rewardMoney(blockedFinancial.gapMinor, financialLock.currency)} more ${blockedFinancial.label.toLowerCase()} is needed.`)
    }
    if (summary.coins < reward.costCoins) throw new Error(`You need ${reward.costCoins - summary.coins} more Coins.`)
    const market = summary.rewardMarket
    if (!market.unlimited && reward.costCoins > market.remainingThisMonth) {
      throw new Error(`Monthly Market lock: ${market.remainingThisMonth} Coins remain. Complete a designated Outcome Goal to unlock unlimited spending this month.`)
    }
    const priorClaims = this.progressionEvents().filter((event) => event.sourceId === `claim:${reward.id}`)
    if (!reward.repeatable && priorClaims.length) throw new Error('This one-time reward has already been claimed.')
    this.db.exec('BEGIN IMMEDIATE')
    try {
      const event = this.appendProgressionEvent({
        id: eventId,
        mutationId,
        sourceId: `claim:${reward.id}`,
        source: 'shop',
        kind: 'claim',
        xp: 0,
        coins: -reward.costCoins,
        date: localDateKey(),
        note: `Claimed reward: ${reward.title}`,
        metadata: { rewardId: reward.id, title: reward.title, costCoins: reward.costCoins, marketMonth: market.month, marketUnlimited: market.unlimited }
      })
      if (Number(reward.restoreHp ?? 0) > 0) {
        const character = this.getCharacterState()
        if (!character.alive || character.pendingSafeConsequence) throw new Error('Complete the safe consequence before using a Health reward.')
        const health = Math.min(character.maxHealth, character.health + Number(reward.restoreHp))
        this.upsert('characterStates', {
          ...character,
          health,
          updatedAt: now()
        } as unknown as EntityRecord)
      }
      this.db.exec('COMMIT')
      return { claimed: true, event, reward, summary: this.getProgressionSummary(financials) }
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  confirmSafeConsequence(input: { mutationId: string }): SafeConsequenceResult {
    this.ensureProgressionMigration()
    const mutationId = stableKey(String(input.mutationId ?? '').trim())
    if (!mutationId) throw new Error('A stable mutationId is required.')
    const eventId = `safe_consequence_${mutationId}`
    const existing = this.get('rewardEvents', eventId) as unknown as RewardEvent | undefined
    const character = this.getCharacterState()
    if (existing) {
      if (character.pendingSafeConsequence && !character.alive) {
        throw new Error('This mutationId confirmed an earlier safe consequence; use a new one for this death.')
      }
      return { confirmed: true, event: existing, summary: this.getProgressionSummary() }
    }
    if (!character.pendingSafeConsequence || character.alive) throw new Error('There is no pending safe consequence to confirm.')
    this.db.exec('BEGIN IMMEDIATE')
    try {
      const timestamp = now()
      const event = this.insertRewardEvent({
        id: eventId,
        mutationId,
        sourceId: 'safe_consequence:confirmed',
        source: 'system',
        kind: 'correction',
        xp: 0,
        coins: 0,
        date: localDateKey(),
        occurredAt: timestamp,
        note: 'Safe consequence completed; revived at 50 Health.'
      })
      this.upsert('characterStates', {
        ...character,
        health: REVIVE_HEALTH,
        alive: true,
        pendingSafeConsequence: undefined,
        updatedAt: timestamp
      } as unknown as EntityRecord)
      this.db.exec('COMMIT')
      return { confirmed: true, event, summary: this.getProgressionSummary() }
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  getProgressionSummary(financials?: AccountingMotivationSummary): ProgressionSummary {
    this.ensureProgressionMigration()
    const settings = this.getProgressionSettings()
    const events = this.progressionEvents()
    const totals = this.progressionTotals(events)
    const level = this.progressionLevelState(totals.xp)
    const character = this.getCharacterState()
    const rewardMarket = this.rewardMarketSummary()
    const nextReward = this.listProgressionRewards()
      .filter((reward) => reward.active
        && (!reward.requiredLevel || level.level >= reward.requiredLevel)
        && (reward.repeatable || !events.some((event) => event.sourceId === `claim:${reward.id}`)))
      .sort((left, right) => Math.max(0, left.costCoins - totals.coins) - Math.max(0, right.costCoins - totals.coins) || left.costCoins - right.costCoins)[0]
    const lastEvent = [...events].reverse().find((event) => event.kind !== 'claim' && event.kind !== 'migration')
    const recentEvents = [...events].reverse().slice(0, 20)
    const fourteenDaysAgo = Date.now() - 14 * 86_400_000
    const recentXp = events
      .filter((event) => event.xp > 0 && Date.parse(event.occurredAt) >= fourteenDaysAgo)
      .reduce((sum, event) => sum + event.xp, 0)
    const averageDailyXp = recentXp / 14
    const nextRewardFinancial = nextReward ? rewardFinancialLockState(nextReward, financials) : undefined
    return {
      enabled: settings.enabled,
      lifetimeXp: totals.xp,
      level: level.level,
      currentLevelXp: level.currentLevelXp,
      requiredXp: level.requiredXp,
      xpRemaining: level.xpRemaining,
      coins: Math.max(0, totals.coins),
      health: character.health,
      earningMultiplier: character.earningMultiplier,
      rewardMarket,
      difficulty: settings.difficulty,
      xpPerLevel: level.requiredXp,
      estimatedDaysToNext: averageDailyXp > 0 ? Math.max(1, Math.ceil(level.xpRemaining / averageDailyXp)) : null,
      recentEvents,
      alive: character.alive,
      ...(character.pendingSafeConsequence ? { safeConsequence: character.pendingSafeConsequence } : {}),
      ...(nextReward ? {
        nextReward: {
          id: nextReward.id,
          title: nextReward.title,
          costCoins: nextReward.costCoins,
          ...(nextReward.requiredLevel === undefined ? {} : { requiredLevel: nextReward.requiredLevel }),
          coinGap: Math.max(0, nextReward.costCoins - Math.max(0, totals.coins)),
          goalReady: nextReward.goalRequirement?.completed !== false,
          areaReady: nextReward.areaRequirement?.completed !== false,
          financialReady: nextRewardFinancial?.ready ?? true,
          marketReady: rewardMarket.unlimited || nextReward.costCoins <= rewardMarket.remainingThisMonth,
          ready: Math.max(0, totals.coins) >= nextReward.costCoins
            && (!nextReward.requiredLevel || level.level >= nextReward.requiredLevel)
            && nextReward.goalRequirement?.completed !== false
            && nextReward.areaRequirement?.completed !== false
            && (nextRewardFinancial?.ready ?? true)
            && (rewardMarket.unlimited || nextReward.costCoins <= rewardMarket.remainingThisMonth)
        }
      } : {}),
      ...(lastEvent ? {
        lastEvent: {
          id: lastEvent.id,
          xp: lastEvent.xp,
          coins: lastEvent.coins,
          kind: lastEvent.kind === 'level_up' ? 'level_up' : lastEvent.xp < 0 || lastEvent.coins < 0 ? 'penalty' : 'earned',
          source: lastEvent.source,
          occurredAt: lastEvent.occurredAt
        }
      } : {})
    }
  }

  completeOutcomeGoal(input: OutcomeGoalCompletionInput): OutcomeGoalCompletionResult {
    this.ensureProgressionMigration()
    const goalId = String(input.goalId ?? '').trim()
    if (!goalId) throw new Error('Choose an Outcome Goal to complete.')
    const sourceId = `outcome_goal:${goalId}:completion`
    const occurredAt = now()
    const date = localDateKey(new Date(occurredAt))
    const mutationId = String(input.mutationId ?? '').trim() || randomUUID()

    this.db.exec('BEGIN IMMEDIATE')
    try {
      const goal = this.getWorkspaceRecord('db_goals', goalId)
      if (!goal) throw new Error('Outcome Goal not found.')
      const previousEvents = this.progressionEvents().filter((candidate) => candidate.sourceId === sourceId)
      const alreadyRewarded = previousEvents.length > 0
      const xpReward = Math.round(boundedNumber(goal.xpReward, 0, 0, 100_000_000))
      const coinReward = Math.round(boundedNumber(goal.coinReward, 0, 0, 100_000_000))
      const saved = goal.status === 'Done'
        ? goal
        : this.saveWorkspaceRecord('db_goals', {
          ...goal,
          status: 'Done',
          completedAt: occurredAt,
          completionRewardSourceId: sourceId,
          ...(goal.unlocksUnlimitedRewardMarket === true ? { rewardMarketUnlockedMonth: date.slice(0, 7) } : {})
        })

      let event = previousEvents.at(-1)
      if (!isCompanyRecord(saved) && !alreadyRewarded && goal.status !== 'Done') {
        const settings = this.getProgressionSettings()
        const rule = settings.sources.outcome_goal_completion
        if (settings.enabled && rule.enabled && (xpReward > 0 || coinReward > 0)) {
          event = this.reconcileProgressionSource(
            sourceId,
            'outcome_goal_completion',
            xpReward,
            coinReward,
            date,
            `${String(goal.title ?? 'Outcome Goal')} completed`,
            undefined,
            {
              quantity: 1,
              xpPerUnit: xpReward,
              coinsPerUnit: coinReward,
              limit: 1,
              limitWindow: 'lifetime'
            },
            {
              goalId,
              mutationId,
              configuredXp: xpReward,
              configuredCoins: coinReward,
              areaWeights: { [this.resolveAreaId('db_goals', goalId)]: 1 }
            }
          )
        }
      }
      this.db.exec('COMMIT')
      if (isCompanyRecord(saved)) {
        this.reconcileCompanyGoalRewards(date)
        event = this.progressionEvents().filter((candidate) => candidate.sourceId === sourceId).at(-1)
      }
      return {
        completed: saved.status === 'Done',
        alreadyRewarded,
        goal: saved,
        event,
        xpAwarded: alreadyRewarded ? 0 : Math.max(0, Number(event?.xp ?? 0)),
        coinsAwarded: alreadyRewarded ? 0 : Math.max(0, Number(event?.coins ?? 0)),
        summary: this.getProgressionSummary()
      }
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  getHudProgressionSummary(financials?: AccountingMotivationSummary): HudProgressionSummary {
    const summary = this.getProgressionSummary(financials)
    return {
      enabled: summary.enabled,
      level: summary.level,
      currentLevelXp: summary.currentLevelXp,
      requiredXp: summary.requiredXp,
      xpRemaining: summary.xpRemaining,
      coins: summary.coins,
      health: summary.health,
      earningMultiplier: summary.earningMultiplier,
      rewardMarket: summary.rewardMarket,
      ...(summary.nextReward ? { nextReward: summary.nextReward } : {}),
      ...(summary.lastEvent ? { lastEvent: summary.lastEvent } : {})
    }
  }

  getHudPenaltySummary(date = localDateKey()): HudPenaltySummary {
    this.ensureProgressionMigration()
    const bounds = executionWeekState(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    // Forecast the week from evidence that exists now. Future eligible days must
    // not depress the HUD before they happen.
    const scoring = this.progressionWeekScore(bounds.startDate, date)
    const failing = this.getProgressionSettings().enabled && scoring.eligible && scoring.score < WEEK_PASS_SCORE
    const events = this.progressionEvents()
    const coinsEarned = Math.max(0, events.filter((event) => {
      if (event.date < bounds.startDate || event.date > bounds.endDate) return false
      if (!event.source || !CANONICAL_PROGRESSION_SOURCES.has(event.source as ProgressionSource)) return false
      if (failing && event.source === 'week_pass') return false
      return true
    }).reduce((sum, event) => sum + event.coins, 0))
    const pendingCoinLoss = failing ? Math.floor(coinsEarned * FAILED_WEEK_COIN_PENALTY_PERCENT / 100) : 0

    const currentGoals = this.performanceGoals(date)
    const startingGoals = new Map(this.performanceGoals(addDateKeyDays(bounds.startDate, -1))
      .map((goal) => [goal.id, Number(goal.inputCompletion ?? 0)]))
    const stalledGoals = failing ? currentGoals.filter((goal) => {
      const metricDrivers = goal.drivers.filter((driver) => driver.kind === 'metric' || driver.kind === 'floor')
      const progress = Number(goal.inputCompletion ?? 0)
      return metricDrivers.length > 0 && progress < 100 && progress - Number(startingGoals.get(goal.id) ?? 0) <= 0
    }).slice(0, 3) : []
    const stalled = stalledGoals.length
    const pendingHealthDamage = Math.min(MAX_WEEKLY_HEALTH_DAMAGE, stalled * GOAL_STALL_DAMAGE)
    const pendingDebt = failing
      ? this.desiredIdentityDebt(bounds.startDate, date).reduce((sum, item) => sum + Math.max(0, -item.adjustment), 0)
      : 0
    const outstandingDebt = Math.max(0, -(this.list('identityRepDebt') as unknown as IdentityRepDebt[])
      .reduce((sum, item) => sum + Number(item.adjustment ?? 0), 0))
    const character = this.getCharacterState()
    const projectedHealth = Math.max(0, character.health - pendingHealthDamage)
    const deathRisk = character.alive && pendingHealthDamage > 0 && projectedHealth <= 0
    const activePenalty = !character.alive || Boolean(character.pendingSafeConsequence) || character.earningMultiplier < 1 || outstandingDebt > 0
    const finalDayPenalty = bounds.daysLeft === 0 && failing && (pendingCoinLoss > 0 || pendingHealthDamage > 0 || pendingDebt > 0)
    const alert = activePenalty || finalDayPenalty
    const goalTitleById = new Map(this.listWorkspaceRecords('db_input_goals').map((goal) => [goal.id, String(goal.title ?? goal.name ?? goal.id)]))
    const recentHealthDamage = (this.list('weekGameResults') as unknown as WeekGameResult[])
      .filter((result) => Number(result.healthDamage ?? 0) > 0)
      .sort((left, right) => Date.parse(right.calculatedAt) - Date.parse(left.calculatedAt))
      .slice(0, 6)
      .map((result) => ({
        id: result.id,
        weekStart: result.weekStart,
        weekEnd: result.weekEnd,
        occurredAt: result.calculatedAt,
        amount: Number(result.healthDamage),
        score: Number(result.score),
        goalTitles: result.stalledGoalIds.map((id) => goalTitleById.get(id) ?? id)
      }))
    const reasons: HudPenaltySummary['reasons'] = []
    if (!character.alive) reasons.push({
      kind: 'death',
      title: 'Character is at 0 HP',
      detail: 'A failed week reduced Health to zero. Complete the configured safe consequence to revive.'
    })
    if (character.pendingSafeConsequence) reasons.push({
      kind: 'revival',
      title: 'Revival is pending',
      detail: character.pendingSafeConsequence
    })
    if (character.earningMultiplier < 1) reasons.push({
      kind: 'earnings',
      title: `${Math.round(character.earningMultiplier * 100)}% earnings debuff`,
      detail: 'This remained after a prior 0 HP event. Pass the current week to clear it.'
    })
    if (outstandingDebt > 0) reasons.push({
      kind: 'rep_debt',
      title: `${outstandingDebt} Rep Debt active`,
      detail: 'Past identity inactivity created debt. New repetitions repay it before increasing identity progress.'
    })
    for (const event of this.progressionEvents().filter((row) => String(row.id).startsWith('floor:') && row.date >= addDateKeyDays(date, -1) && row.date <= date))
      reasons.push({ kind: 'floor', title: `${String(event.metadata?.floorName ?? 'Floor')} missed`, detail: `${event.note} · −${FLOOR_DRAIN} HP (${event.date})` })
    if (failing) reasons.push({
      kind: 'week',
      title: `Week score is ${scoring.score}%`,
      detail: bounds.daysLeft === 0
        ? `The week closes below the ${WEEK_PASS_SCORE}% pass threshold today.`
        : `This is a forecast. Reach ${WEEK_PASS_SCORE}% within ${bounds.daysLeft} day${bounds.daysLeft === 1 ? '' : 's'} to prevent it.`
    })
    if (finalDayPenalty && pendingCoinLoss > 0) reasons.push({
      kind: 'coins',
      title: `−${pendingCoinLoss} Coins due at close`,
      detail: `${FAILED_WEEK_COIN_PENALTY_PERCENT}% of the ${coinsEarned} Coins earned this week.`
    })
    if (pendingHealthDamage > 0) reasons.push({
      kind: 'health',
      title: `${finalDayPenalty ? 'Due today' : 'Forecast'} · −${pendingHealthDamage} HP`,
      detail: `${stalledGoals.map((goal) => goal.title).join(', ')} ${stalledGoals.length === 1 ? 'has' : 'have'} no favorable progress this week.`
    })
    if (pendingDebt > 0) reasons.push({
      kind: 'rep_debt',
      title: `${finalDayPenalty ? 'Due today' : 'Forecast'} · +${pendingDebt} Rep Debt`,
      detail: 'Linked identity metrics have no favorable progress in the current week.'
    })
    return {
      alert,
      status: activePenalty ? 'active' : failing ? 'watch' : 'clear',
      reasons,
      week: {
        score: scoring.score,
        passScore: WEEK_PASS_SCORE,
        eligible: scoring.eligible,
        day: bounds.day,
        daysLeft: bounds.daysLeft,
        failing,
        coinsEarned,
        pendingCoinLoss
      },
      goals: {
        stalled,
        pendingHealthDamage,
        stalledGoals: stalledGoals.map((goal) => ({ id: goal.id, title: goal.title, pendingHealthDamage: GOAL_STALL_DAMAGE }))
      },
      identity: { pendingDebt, outstandingDebt },
      character: {
        health: character.health,
        maxHealth: character.maxHealth,
        projectedHealth,
        alive: character.alive,
        deathRisk,
        earningMultiplier: character.earningMultiplier,
        recentHealthDamage
      }
    }
  }

  capturePriorityDay(calendar: GoogleCalendarHudState, capturedAt = now()): PriorityDayLog | undefined {
    if (!['connected', 'offline'].includes(calendar.status)) return undefined
    const timezone = String(calendar.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone)
    const date = hudAgendaWindow(
      new Date(capturedAt),
      timezone,
      '00:00',
      '00:00'
    ).date
    const priorityForColor = (colorId?: string): GoogleCalendarTaskPriority | undefined => {
      if (colorId === '11' || colorId === '4') return 'mit'
      if (colorId === '6') return 'secondary'
      if (colorId === '5') return 'delegate'
      return undefined
    }
    const tasks = (calendar.priorities ?? calendar.agenda)
      .map((event): PriorityHistoryTask | undefined => {
        const priority = priorityForColor(event.colorId)
        if (!priority) return undefined
        const done = /\s+\(done\)\s*$/i.test(event.title)
        return {
          id: `${event.calendarId}:${event.id}`,
          eventId: event.id,
          calendarId: event.calendarId,
          ...(event.calendarTitle ? { calendarTitle: event.calendarTitle } : {}),
          title: event.title.replace(/\s+\(done\)\s*$/i, '').trim() || 'Busy',
          priority,
          done,
          start: event.start,
          end: event.end,
          ...(event.allDay === undefined ? {} : { allDay: event.allDay })
        }
      })
      .filter((task): task is PriorityHistoryTask => Boolean(task))
      .sort((left, right) => left.start.localeCompare(right.start) || left.priority.localeCompare(right.priority) || left.title.localeCompare(right.title))
    const id = `priority_day_${date}`
    const existing = this.get('priorityDayLogs', id) as unknown as PriorityDayLog | undefined
    if (existing && JSON.stringify(existing.tasks ?? []) === JSON.stringify(tasks)) return existing
    return this.upsert('priorityDayLogs', {
      id,
      date,
      timezone,
      tasks,
      total: tasks.length,
      completed: tasks.filter((task) => task.done).length,
      mitCount: tasks.filter((task) => task.priority === 'mit').length,
      secondaryCount: tasks.filter((task) => task.priority === 'secondary').length,
      delegateCount: tasks.filter((task) => task.priority === 'delegate').length,
      capturedAt
    }) as unknown as PriorityDayLog
  }

  setCalendarTaskCompletionReward(input: { calendarId: string; eventId: string; done: boolean; date: string; priority: GoogleCalendarTaskPriority; areaId?: string }): RewardEvent | undefined {
    this.ensureProgressionMigration()
    const settings = this.getProgressionSettings()
    const sourceByPriority: Record<GoogleCalendarTaskPriority, ProgressionSource> = {
      mit: 'calendar_task_mit',
      secondary: 'calendar_task_secondary',
      delegate: 'calendar_task_delegate'
    }
    const source = sourceByPriority[input.priority]
    const rule = settings.sources[source]
    const sourceId = `calendar_task:${stableKey(`${input.calendarId}_${input.eventId}`)}`
    const current = this.progressionEvents().filter((event) => event.sourceId === sourceId)
    if (!input.done) {
      if (!current.length) return undefined
      return this.reconcileProgressionSource(
        sourceId,
        source,
        0,
        0,
        input.date,
        `${rule.label}: completion was unchecked`,
        undefined,
        undefined,
        { calendarId: input.calendarId, eventId: input.eventId, priority: input.priority, completed: false }
      )
    }
    if (!settings.enabled || !rule.enabled) return undefined

    const existingTotals = this.progressionTotals(current)
    const alreadyRewarded = existingTotals.xp > 0 || existingTotals.coins > 0
    const dailyLimit = Math.max(0, Math.round(Number(rule.limit ?? 0)))
    const rewardedToday = new Set(this.progressionEvents()
      .filter((event) => event.source === source && event.date === input.date && event.sourceId !== sourceId)
      .map((event) => event.sourceId))
    const activeRewardCount = [...rewardedToday].filter((id) => {
      const totals = this.progressionTotals(this.progressionEvents().filter((event) => event.sourceId === id))
      return totals.xp > 0 || totals.coins > 0
    }).length
    if (!alreadyRewarded && dailyLimit > 0 && activeRewardCount >= dailyLimit) return undefined

    return this.reconcileProgressionSource(
      sourceId,
      source,
      rule.xp,
      rule.coins,
      input.date,
      `${rule.label}: Google Calendar priority completed`,
      undefined,
      {
        quantity: 1,
        xpPerUnit: rule.xp,
        coinsPerUnit: rule.coins,
        limit: 1,
        limitWindow: 'lifetime'
      },
      { calendarId: input.calendarId, eventId: input.eventId, priority: input.priority, completed: true, areaWeights: { [input.areaId ?? DEFAULT_AREA_ID]: 1 } }
    )
  }

  private reconcileFocusRewards(date: string): RewardEvent | undefined {
    this.ensureProgressionMigration()
    const rule = this.getProgressionSettings().sources.focus
    if (!this.getProgressionSettings().enabled || !rule.enabled) return undefined
    const sourceId = `focus:${date}`
    const focusSeconds = this.getTimeTrackingReport(this.timeRangeForDate(date)).focusEvidence.focusSeconds
    const unitMinutes = this.frozenProgressionUnitMinutes(sourceId, Number(rule.unitMinutes ?? 50))
    const units = Math.floor(focusSeconds / (unitMinutes * 60))
    return this.reconcileProgressionSource(
      sourceId, 'focus', units * rule.xp, units * rule.coins, date,
      `${rule.label}: ${units} verified block${units === 1 ? '' : 's'}`, undefined,
      { quantity: units, xpPerUnit: rule.xp, coinsPerUnit: rule.coins, limit: rule.limit, limitWindow: rule.limitWindow, unitMinutes },
      { areaWeights: this.areaWeightsForFocusDate(date) }
    )
  }

  private reconcileResistanceRewards(date: string, at = new Date()): RewardEvent | undefined {
    this.ensureProgressionMigration()
    const rule = this.getProgressionSettings().sources.resistance
    if (!this.getProgressionSettings().enabled || !rule.enabled) return undefined
    const timeZone = this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const sessions = new Map(this.list('focusSessions').map((session) => [session.id, session]))
    const sourceId = `resistance:${date}`
    const unitMinutes = this.frozenProgressionUnitMinutes(sourceId, Number(rule.unitMinutes ?? 3))
    const requiredSeconds = unitMinutes * 60
    const atMs = at.getTime()
    let units = 0
    const areaWeights: Record<string, number> = {}
    for (const record of this.resistanceRecords()) {
      if (!this.resistanceWasOvercome(record) || this.resistanceDate(record, timeZone) !== date) continue
      const defeatedAt = this.resistanceTimestamp(record)
      const session = record.focusSessionId ? sessions.get(String(record.focusSessionId)) : undefined
      if (defeatedAt === undefined || defeatedAt > atMs || !session) continue
      const seconds = this.focusSessionSegments(session, atMs).reduce((total, segment) => {
        const start = Date.parse(segment.startedAt)
        const end = segment.endedAt ? Date.parse(segment.endedAt) : atMs
        if (!Number.isFinite(start) || !Number.isFinite(end)) return total
        return total + Math.max(0, Math.floor((Math.min(end, atMs) - Math.max(start, defeatedAt)) / 1000))
      }, 0)
      if (seconds >= requiredSeconds) {
        units += 1
        const areaId = this.areaRecord(record.areaId ?? session.areaId).id
        areaWeights[areaId] = (areaWeights[areaId] ?? 0) + 1
      }
    }
    return this.reconcileProgressionSource(
      sourceId, 'resistance', units * rule.xp, units * rule.coins, date,
      `${rule.label}: ${units} continuation${units === 1 ? '' : 's'}`, undefined,
      { quantity: units, xpPerUnit: rule.xp, coinsPerUnit: rule.coins, limit: rule.limit, limitWindow: rule.limitWindow, unitMinutes },
      { areaWeights: Object.keys(areaWeights).length ? areaWeights : { [DEFAULT_AREA_ID]: 1 } }
    )
  }

  /**
   * Awards verified resistance continuations while their focus timer is still
   * running. The checkpoint loop calls this separately so earning the reward
   * never pauses, replaces, or otherwise mutates the active timer.
   */
  reconcileActiveResistanceRewards(at = new Date()): RewardEvent | undefined {
    const active = this.activeFocusSession()
    if (active?.status !== 'running' || active.accountingSuspended === true) return undefined
    return this.reconcileResistanceRewards(String(active.date ?? localDateKey(at)), at)
  }

  recalculateProgression(input: { apply: boolean }): ProgressionRecalculation {
    this.ensureProgressionMigration()
    const changedSourceIds: string[] = []
    const before = new Set(this.progressionEvents().map((event) => event.id))
    const existingWeekResults = (this.list('weekGameResults') as unknown as WeekGameResult[])
      .sort((left, right) => right.weekStart.localeCompare(left.weekStart))
    const weekResults: WeekGameResult[] = []
    for (const existing of existingWeekResults) {
      if (Date.now() > Date.parse(existing.correctionDeadline)) {
        weekResults.push(existing)
        continue
      }
      const snapshot = this.buildPerformanceSnapshot(existing.weekStart, existing.weekEnd, 'closed', 'automatic', existing.weekEnd, existing.weekEnd)
      weekResults.push(this.processWeekGameResult(snapshot, input.apply))
    }
    if (input.apply) {
      const date = localDateKey()
      this.applyDailyCompletionRewards(date)
      this.reconcileFocusRewards(date)
      this.reconcileResistanceRewards(date)
      for (const event of this.progressionEvents()) if (!before.has(event.id)) changedSourceIds.push(event.sourceId)
    }
    return {
      applied: input.apply,
      generatedAt: now(),
      correctionWindowHours: CORRECTION_WINDOW_HOURS,
      changedSourceIds: [...new Set(changedSourceIds)],
      weekResults,
      summary: this.getProgressionSummary()
    }
  }

  resetProgression(input: { mutationId: string }): ProgressionResetResult {
    this.ensureProgressionMigration()
    const mutationId = String(input?.mutationId ?? '').trim()
    if (!mutationId) throw new Error('A reset mutation ID is required.')
    const eventId = `progression_reset_${stableKey(mutationId)}`
    const existing = this.get('rewardEvents', eventId) as unknown as RewardEvent | undefined
    if (existing) return { reset: true, event: existing, summary: this.getProgressionSummary() }

    const totals = this.progressionTotals()
    const timestamp = now()
    const event: RewardEvent = {
      id: eventId,
      sourceId: `progression_reset:${stableKey(mutationId)}`,
      source: 'system',
      kind: 'correction',
      xp: -totals.xp,
      coins: -totals.coins,
      date: localDateKey(),
      occurredAt: timestamp,
      note: 'Manual progression reset: Level, XP, and Coins returned to their starting state.',
      mutationId,
      metadata: {
        progressionReset: true,
        previousLifetimeXp: totals.xp,
        previousCoins: totals.coins
      }
    }
    const settings = this.getProgressionSettings()
    const epoch: LevelEpoch = {
      id: `epoch_reset_${stableKey(mutationId)}`,
      startsAtXp: 0,
      startsAtLevel: 1,
      xpPerLevel: settings.xpPerLevel,
      difficulty: settings.difficulty,
      createdAt: timestamp
    }
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.insertRewardEvent(event)
      this.upsert('levelEpochs', epoch as unknown as EntityRecord)
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
    return { reset: true, event, summary: this.getProgressionSummary() }
  }

  resetLatestPenalty(input: { mutationId: string }): PenaltyResetResult {
    this.ensureProgressionMigration()
    const mutationId = String(input?.mutationId ?? '').trim()
    if (!mutationId) throw new Error('A penalty reset mutation ID is required.')
    const eventId = `penalty_reset_${stableKey(mutationId)}`
    const existingEvent = this.get('rewardEvents', eventId) as unknown as RewardEvent | undefined
    if (existingEvent) {
      const weekStart = String(existingEvent.metadata?.weekStart ?? '')
      const weekResult = weekStart
        ? this.get('weekGameResults', `week_game_${weekStart}`) as unknown as WeekGameResult | undefined
        : undefined
      return { reset: true, event: existingEvent, weekResult, summary: this.getProgressionSummary() }
    }

    const weekResult = (this.list('weekGameResults') as unknown as WeekGameResult[])
      .filter((result) => !result.penaltyResetAt && (result.coinPenalty > 0 || result.healthDamage > 0 || result.identityDebt > 0))
      .sort((left, right) => right.weekStart.localeCompare(left.weekStart))[0]
    if (!weekResult) return { reset: false, summary: this.getProgressionSummary() }

    const timestamp = now()
    const character = this.getCharacterState()
    const allEvents = this.progressionEvents()
    const deathSourceId = `death:${weekResult.weekStart}`
    const deathEvents = allEvents.filter((event) => event.sourceId === deathSourceId)
    const deathTotals = this.progressionTotals(deathEvents)
    const deathMetadata = deathEvents[0]?.metadata ?? {}
    const hadDeathPenalty = deathTotals.xp < 0 || deathTotals.coins < 0
    const laterActiveDeath = [...new Set(allEvents
      .filter((event) => event.sourceId.startsWith('death:') && event.sourceId !== deathSourceId && String(event.weekStart ?? '') > weekResult.weekStart)
      .map((event) => event.sourceId))]
      .some((sourceId) => {
        const totals = this.progressionTotals(allEvents.filter((event) => event.sourceId === sourceId))
        return totals.xp < 0 || totals.coins < 0
      })
    const auditEvent: RewardEvent = {
      id: eventId,
      sourceId: `penalty_reset:${weekResult.weekStart}`,
      source: 'system',
      kind: 'correction',
      xp: 0,
      coins: 0,
      date: localDateKey(),
      occurredAt: timestamp,
      note: `Manual penalty reset for ${weekResult.weekStart}–${weekResult.weekEnd}.`,
      mutationId,
      weekStart: weekResult.weekStart,
      metadata: {
        weekStart: weekResult.weekStart,
        weekEnd: weekResult.weekEnd,
        reversedCoinPenalty: weekResult.coinPenalty,
        reversedHealthDamage: weekResult.healthDamage,
        reversedIdentityDebt: weekResult.identityDebt,
        reversedDeathPenalty: hadDeathPenalty
      }
    }

    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.reconcileProgressionSource(
        `week_failure:${weekResult.weekStart}`, 'system', 0, 0,
        weekResult.weekEnd, 'Manual exception: failed-week Coin penalty reversed.', weekResult.weekStart
      )
      if (hadDeathPenalty) {
        this.reconcileProgressionSource(
          deathSourceId, 'system', 0, 0,
          weekResult.weekEnd, 'Manual exception: death XP and Coin penalty reversed.', weekResult.weekStart
        )
      }
      this.reconcileIdentityDebt(weekResult.weekStart, [])

      let health = Math.min(character.maxHealth, character.health + weekResult.healthDamage)
      let alive = character.alive
      let pendingSafeConsequence = character.pendingSafeConsequence
      let earningMultiplier = character.earningMultiplier
      let deathCount = character.deathCount
      let diedAt = character.diedAt
      if (hadDeathPenalty && !laterActiveDeath) {
        health = Math.min(character.maxHealth, Math.max(health, Number(deathMetadata.preDeathHealth ?? health)))
        alive = true
        pendingSafeConsequence = undefined
        earningMultiplier = Math.max(character.earningMultiplier, Math.max(0.25, Math.min(1, Number(deathMetadata.preDeathMultiplier ?? 1))))
        deathCount = Math.max(0, Number(deathMetadata.preDeathCount ?? character.deathCount - 1))
        diedAt = typeof deathMetadata.preDeathDiedAt === 'string' ? deathMetadata.preDeathDiedAt : undefined
      }
      this.upsert('characterStates', {
        ...character,
        health,
        alive,
        pendingSafeConsequence,
        earningMultiplier,
        deathCount,
        diedAt,
        updatedAt: timestamp
      } as unknown as EntityRecord)

      const resetResult: WeekGameResult = {
        ...weekResult,
        coinPenalty: 0,
        healthDamage: 0,
        identityDebt: 0,
        penaltyResetAt: timestamp,
        penaltyResetMutationId: mutationId,
        revision: weekResult.revision + 1
      }
      this.upsert('weekGameResults', resetResult as unknown as EntityRecord)
      this.insertRewardEvent(auditEvent)
      this.db.exec('COMMIT')
      return { reset: true, event: auditEvent, weekResult: resetResult, summary: this.getProgressionSummary() }
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  private getXpLevelState(totalXp: number): {
    level: number
    title: string
    currentRankXp: number
    nextRankXp: number
    rewardMultiplier: number
  } {
    const state = this.progressionLevelState(totalXp)
    return {
      level: state.level,
      title: `Level ${state.level}`,
      currentRankXp: state.levelStartXp,
      nextRankXp: state.levelStartXp + state.requiredXp,
      rewardMultiplier: 1
    }
  }

  private applyDailyCompletionRewards(date: string, evidenceMetricIds: string[] = []): void {
    this.ensureProgressionMigration()
    const settings = this.getProgressionSettings()
    if (!settings.enabled) return
    // KPI pools deliberately ignore the focus-generated observation. The same
    // verified minutes may update the visible KPI, but earn through `focus` only.
    const summary = this.getOutputSummary(date, true)
    const dailyRule = settings.sources.daily_kpi
    if (dailyRule.enabled) {
      const completion = summary.todayOutput.length
        ? Math.max(0, Math.min(1, summary.todayOutput.reduce((sum, item) => sum + item.completion, 0) / summary.todayOutput.length / 100))
        : 0
      this.reconcileProgressionSource(
        `daily_kpi:${date}`, 'daily_kpi',
        Math.round(dailyRule.xp * completion), Math.round(dailyRule.coins * completion),
        date, `${dailyRule.label}: ${Math.round(completion * 100)}%`, undefined,
        { quantity: completion, xpPerUnit: dailyRule.xp, coinsPerUnit: dailyRule.coins, limit: dailyRule.limit, limitWindow: dailyRule.limitWindow },
        { provisional: date >= localDateKey(), finalization: 'day_close', recalculatedFromLatestKpis: true, ...this.kpiAreaRewardMetadata(`daily_kpi:${date}`, summary.todayOutput, evidenceMetricIds) }
      )
    }
    const bounds = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const weeklyRule = settings.sources.weekly_kpi
    if (weeklyRule.enabled) {
      const completion = summary.weeklyOutput.length
        ? Math.max(0, Math.min(1, summary.weeklyOutput.reduce((sum, item) => sum + item.completion, 0) / summary.weeklyOutput.length / 100))
        : 0
      this.reconcileProgressionSource(
        `weekly_kpi:${bounds.startDate}`, 'weekly_kpi',
        Math.round(weeklyRule.xp * completion), Math.round(weeklyRule.coins * completion),
        date, `${weeklyRule.label}: ${Math.round(completion * 100)}%`, bounds.startDate,
        { quantity: completion, xpPerUnit: weeklyRule.xp, coinsPerUnit: weeklyRule.coins, limit: weeklyRule.limit, limitWindow: weeklyRule.limitWindow },
        { provisional: true, finalization: 'week_close', recalculatedFromLatestKpis: true, ...this.kpiAreaRewardMetadata(`weekly_kpi:${bounds.startDate}`, summary.weeklyOutput, evidenceMetricIds) }
      )
    }
    for (const goal of this.performanceGoals(date)) {
      if (goal.companyScope === 'company') continue
      const completion = Number(goal.rawInputCompletion ?? goal.inputCompletion ?? 0)
      const milestoneRule = settings.sources.input_goal_milestone
      for (const milestone of [25, 50, 75]) {
        if (completion >= milestone && milestoneRule.enabled) {
          this.awardProgressionSource('input_goal_milestone', `input_goal:${goal.id}:milestone:${milestone}`, date, `${goal.title}: ${milestone}% Input Goal milestone`, undefined, { areaWeights: { [this.resolveAreaId('db_input_goals', goal.id)]: 1 } })
        }
      }
      const completionRule = settings.sources.input_goal_completion
      if (completion >= 100 && completionRule.enabled) {
        this.awardProgressionSource('input_goal_completion', `input_goal:${goal.id}:completion`, date, `${goal.title}: Input Goal completed`, undefined, { areaWeights: { [this.resolveAreaId('db_input_goals', goal.id)]: 1 } })
      }
    }
    this.reconcileCompanyGoalRewards(date)
  }

  private companyContributionShares(goal: EntityRecord, kind: 'db_goals' | 'db_input_goals', date: string): Map<string, number> {
    const owner = String(goal.companyOwnerDeviceId ?? this.companyDeviceId())
    const linkedInputs = kind === 'db_goals'
      ? this.listWorkspaceRecords('db_input_goals').filter((input) => this.relationIds(input.goalId).includes(goal.id)
        || this.relationIds(goal.inputGoalIds ?? goal.inputGoals).includes(input.id))
      : [goal]
    const inputs = linkedInputs.length ? linkedInputs : [goal]
    const metrics = this.listWorkspaceRecords('db_metrics')
    const projects = this.listWorkspaceRecords('db_projects')
    const tasks = this.listWorkspaceRecords('db_tasks')
    const observations = this.list('observations') as MetricObservation[]
    const weights = new Map<string, number>()
    const add = (deviceId: string, amount: number): void => {
      if (Number.isFinite(amount) && amount > 0) weights.set(deviceId, (weights.get(deviceId) ?? 0) + amount)
    }
    const included = new Set<string>()
    for (const input of inputs) {
      const linkedProjects = projects.filter((project) => this.relationIds(input.projectIds).includes(project.id)
        || this.relationIds(project.inputGoalIds).includes(input.id))
      const metricIds = new Set([...this.relationIds(input.metricIds), ...linkedProjects.flatMap((project) => this.relationIds(project.metricIds))])
      for (const metricId of metricIds) {
        if (included.has(`metric:${metricId}`)) continue
        included.add(`metric:${metricId}`)
        const metric = metrics.find((candidate) => candidate.id === metricId)
        const configured = input.sourceTargets && typeof input.sourceTargets === 'object'
          ? (input.sourceTargets as Record<string, unknown>)[`metric:${metricId}`] : undefined
        const target = Math.max(0.0001, Number(configured ?? metric?.target ?? metric?.targetMax ?? metric?.targetMin ?? 1))
        const latest = new Map<string, MetricObservation>()
        for (const observation of observations) {
          if (observation.metricId !== metricId || observation.date > date
            || input.startDate && observation.date < String(input.startDate).slice(0, 10)
            || input.endDate && observation.date > String(input.endDate).slice(0, 10)) continue
          const deviceId = String((observation as EntityRecord).contributorDeviceId ?? owner)
          const key = `${observation.date}:${deviceId}`
          if (String(observation.updatedAt ?? '') >= String(latest.get(key)?.updatedAt ?? '')) latest.set(key, observation)
        }
        const byDevice = new Map<string, number>()
        for (const observation of latest.values()) {
          const deviceId = String((observation as EntityRecord).contributorDeviceId ?? owner)
          const value = Math.max(0, Number(observation.numericValue ?? (observation.booleanValue ? 1 : 0)))
          byDevice.set(deviceId, (byDevice.get(deviceId) ?? 0) + value / target)
        }
        const total = [...byDevice.values()].reduce((sum, value) => sum + value, 0)
        for (const [deviceId, value] of byDevice) add(deviceId, value / Math.max(1, total))
      }
      const linkedTaskIds = new Set([...this.relationIds(input.taskIds), ...tasks.filter((task) => linkedProjects.some((project) => this.relationIds(task.projectId).includes(project.id))).map((task) => task.id)])
      for (const task of tasks.filter((candidate) => linkedTaskIds.has(candidate.id))) {
        if (included.has(`task:${task.id}`) || !['Done', 'Completed'].includes(String(task.status))) continue
        included.add(`task:${task.id}`)
        add(String(task.companyCompletedByDeviceId ?? task.companyOwnerDeviceId ?? owner), 1)
      }
    }
    if (![...weights.values()].some((weight) => weight > 0)) weights.set(owner, 1)
    return weights
  }

  private companyRewardAllocation(total: number, weights: Map<string, number>): number {
    const people = [...weights].filter(([, weight]) => weight > 0).sort(([left], [right]) => left.localeCompare(right))
    const weightTotal = people.reduce((sum, [, weight]) => sum + weight, 0)
    if (!weightTotal) return 0
    const portions = people.map(([deviceId, weight]) => ({ deviceId, exact: total * weight / weightTotal }))
    const remainder = Math.round(total) - portions.reduce((sum, part) => sum + Math.floor(part.exact), 0)
    const bonus = new Set([...portions].sort((a, b) => (b.exact % 1) - (a.exact % 1) || a.deviceId.localeCompare(b.deviceId)).slice(0, remainder).map((part) => part.deviceId))
    const mine = portions.find((part) => part.deviceId === this.companyDeviceId())
    return mine ? Math.floor(mine.exact) + Number(bonus.has(mine.deviceId)) : 0
  }

  reconcileCompanyGoalRewards(date = localDateKey()): void {
    if (this.companyRewardsReconciling) return
    const companyInputs = this.listWorkspaceRecords('db_input_goals').filter(isCompanyRecord)
    const companyOutcomes = this.listWorkspaceRecords('db_goals').filter(isCompanyRecord)
    if (!companyInputs.length && !companyOutcomes.length) return
    const settings = this.getProgressionSettings()
    if (!settings.enabled) return
    this.companyRewardsReconciling = true
    try {
      const progress = new Map(this.performanceGoals(date).map((goal) => [goal.id, Number(goal.rawInputCompletion ?? goal.inputCompletion ?? 0)]))
      for (const goal of companyInputs) {
        const weights = this.companyContributionShares(goal, 'db_input_goals', date)
        const baseline = new Set(this.relationIds(goal.companyBaselineRewardSources))
        for (const milestone of [25, 50, 75, 100]) {
          const sourceId = milestone === 100 ? `input_goal:${goal.id}:completion` : `input_goal:${goal.id}:milestone:${milestone}`
          if (baseline.has(sourceId) || goal.companyCompletionBaselineAwarded === true && goal.status === 'Done') continue
          const source = milestone === 100 ? 'input_goal_completion' : 'input_goal_milestone'
          const rule = settings.sources[source]
          const earned = rule.enabled && (progress.get(goal.id) ?? 0) >= milestone
          const xp = earned ? this.companyRewardAllocation(rule.xp, weights) : 0
          const coins = earned ? this.companyRewardAllocation(rule.coins, weights) : 0
          this.reconcileProgressionSource(sourceId, source, xp, coins, date, `${String(goal.title ?? goal.id)}: Company goal ${milestone}%`, undefined,
            { quantity: 1, xpPerUnit: xp, coinsPerUnit: coins, earningMultiplier: 1 },
            { goalId: goal.id, companyContribution: true, recalculateFixedAllocation: true, areaWeights: { area_work: 1 } })
        }
      }
      const outcomeRule = settings.sources.outcome_goal_completion
      for (const goal of companyOutcomes) {
        const sourceId = `outcome_goal:${goal.id}:completion`
        if (goal.companyCompletionBaselineAwarded === true || this.relationIds(goal.companyBaselineRewardSources).includes(sourceId)) continue
        const earned = goal.status === 'Done' && outcomeRule.enabled
        const weights = this.companyContributionShares(goal, 'db_goals', date)
        const totalXp = Math.round(Number(goal.xpReward ?? 0))
        const totalCoins = Math.round(Number(goal.coinReward ?? 0))
        const xp = earned ? this.companyRewardAllocation(totalXp, weights) : 0
        const coins = earned ? this.companyRewardAllocation(totalCoins, weights) : 0
        this.reconcileProgressionSource(sourceId, 'outcome_goal_completion', xp, coins, date, `${String(goal.title ?? goal.id)}: Company outcome completed`, undefined,
          { quantity: 1, xpPerUnit: xp, coinsPerUnit: coins, earningMultiplier: 1 },
          { goalId: goal.id, companyContribution: true, recalculateFixedAllocation: true, areaWeights: { area_work: 1 } })
      }
    } finally { this.companyRewardsReconciling = false }
  }

  private getRecoveryState(date: string): { debtScore: number; readinessScore: number; fatigueMultiplier: number; crashRisk: 'low' | 'rising' | 'high' | 'critical'; warning: string; prescription: string; reasons: string[]; ledger: EnergyLedgerEntry[]; latest?: EntityRecord } {
    const observations = this.list('observations') as MetricObservation[]
    const preset = this.exportPreset()
    const recoveryMetric = (pattern: RegExp, numericOnly = false): MetricDefinition | undefined =>
      preset.metrics
        .filter((item) => pattern.test(`${item.id} ${item.name}`))
        .filter((item) => !numericOnly || !['boolean', 'text'].includes(item.valueType))
        .sort((a, b) => {
          const score = (item: MetricDefinition): number =>
            (/hours?|minutes?|duration/i.test(item.unit) ? 4 : 0) +
            (/^sleep(_hours)?$|^focused_work_minutes$|^stress_score$/i.test(item.id) ? 5 : 0) -
            (/early|protected|quality|ritual/i.test(`${item.id} ${item.name}`) ? 6 : 0)
          return score(b) - score(a)
        })[0]
    const value = (pattern: RegExp, targetDate: string, fallback: number, numericOnly = false): number => {
      const metric = recoveryMetric(pattern, numericOnly)
      const observation = metric && observations.find((item) => item.metricId === metric.id && item.date === targetDate)
      return Number(observation?.numericValue ?? fallback)
    }
    const runs = this.listWorkspaceRecords('db_recovery')
    const methods = new Map(this.listWorkspaceRecords('db_recovery_methods').map((method) => [method.id, method]))
    const runSetting = (run: EntityRecord, key: 'dailyRechargePoints' | 'reserveRecoveryPoints' | 'missedPenalty', fallback: number): number => {
      const method = methods.get(String(run.methodId ?? ''))
      return Number(method?.[key] ?? run[key] ?? fallback)
    }
    const nowMs = Date.now()
    for (const run of runs.filter((item) => item.status === 'Scheduled' && item.scheduledEnd && Date.parse(String(item.scheduledEnd)) + 6 * 60 * 60_000 < nowMs)) {
      this.saveWorkspaceRecord('db_recovery', { ...run, status: 'Missed' })
    }
    const recoveryLogs = this.list('recoveryLogs')
    const latest = recoveryLogs.find((item) => item.date === date)
    const dates = Array.from({ length: 7 }, (_, index) => {
      const target = new Date(`${date}T00:00:00Z`)
      target.setUTCDate(target.getUTCDate() - (6 - index))
      return localDateKey(target)
    })
    let accumulatedDebt = 0
    let prescription = 'normal'
    const reasons = new Set<string>()
    const ledger: EnergyLedgerEntry[] = []
    for (const targetDate of dates) {
      const log = recoveryLogs.find((item) => item.date === targetDate)
      const liveFocusMinutes = targetDate === date
        ? this.list('focusSessions').filter((session) => session.date === targetDate).reduce((sum, session) => sum + this.focusElapsedSeconds(session) / 60, 0)
        : 0
      const calculated = calculateRecovery({
        sleepHours: value(/sleep/i, targetDate, Number(log?.sleepHours ?? 7), true),
        sleepQuality: Number(log?.sleepQuality ?? 3),
        deepWorkMinutes: Math.max(liveFocusMinutes, value(/focused work|deep work/i, targetDate, Number(log?.deepWorkMinutes ?? 0))),
        attackBlocksCompleted: value(/attack block/i, targetDate, Number(log?.attackBlocksCompleted ?? 0)),
        workoutDone: value(/workout/i, targetDate, log?.workoutDone ? 1 : 0) > 0,
        stressScore: value(/stress/i, targetDate, Number(log?.stressScore ?? 5)),
        badSleepStreak: Number(log?.badSleepStreak ?? 0)
      })
      calculated.reasons.forEach((reason) => reasons.add(reason))
      const dayRuns = runs.filter((item) => String(item.date ?? item.scheduledStart ?? '').startsWith(targetDate))
      const missedPenalty = dayRuns.filter((item) => item.status === 'Missed').reduce((sum, item) => sum + runSetting(item, 'missedPenalty', 10), 0)
      const completedGain = dayRuns.filter((item) => item.status === 'Done').reduce((sum, item) => sum + runSetting(item, 'reserveRecoveryPoints', Number(item.readinessGain ?? 10) * 0.4), 0)
      // Fatigue carries forward, but normal sleep and completed recovery gradually discharge it.
      const loadWeight = targetDate === date ? 1 : 0.55
      const debtBefore = accumulatedDebt
      const carriedDebt = debtBefore * 0.72
      const passiveRecovery = debtBefore - carriedDebt
      const loadDebt = calculated.debtScore * loadWeight
      accumulatedDebt = Math.max(0, Math.min(100, carriedDebt + loadDebt + missedPenalty - completedGain))
      const reserveBefore = Math.round(100 - debtBefore)
      const reserveAfter = Math.round(100 - accumulatedDebt)
      if (passiveRecovery > 0.05) ledger.push({ id: `reserve_decay_${targetDate}`, date: targetDate, source: 'Reserve recovery: natural decay', detail: `Old fatigue decayed. Reserve ${reserveBefore}% -> ${Math.round(100 - carriedDebt)}%.`, dailyBattery: 0, longTermEnergy: Math.round(passiveRecovery) })
      if (loadDebt > 0.05) ledger.push({ id: `reserve_load_${targetDate}`, date: targetDate, source: 'Reserve drain: daily load', detail: `${calculated.reasons.join(' ') || 'Workload exceeded recovered capacity.'} Reserve ${Math.round(100 - carriedDebt)}% -> ${Math.round(100 - carriedDebt - loadDebt)}%.`, dailyBattery: 0, longTermEnergy: -Math.round(loadDebt) })
      for (const run of dayRuns.filter((item) => item.status === 'Missed')) ledger.push({ id: `reserve_missed_${run.id}`, date: targetDate, source: `Reserve drain: ${String(run.title ?? 'Missed recovery')}`, detail: 'Scheduled recovery expired without completion.', dailyBattery: 0, longTermEnergy: -Math.round(runSetting(run, 'missedPenalty', 10)) })
      for (const run of dayRuns.filter((item) => item.status === 'Done')) ledger.push({ id: `reserve_done_${run.id}`, date: targetDate, source: `Reserve recovery: ${String(run.title ?? 'Completed recovery')}`, detail: 'Completed recovery restored reserve capacity.', dailyBattery: 0, longTermEnergy: Math.round(runSetting(run, 'reserveRecoveryPoints', Number(run.readinessGain ?? 10) * 0.4)) })
      if (Math.abs(reserveAfter - reserveBefore) > 0) ledger.push({ id: `reserve_checkpoint_${targetDate}`, date: targetDate, source: 'Reserve checkpoint', detail: `Long-term reserve ended at ${reserveAfter}% after this day's recovery and load.`, dailyBattery: 0, longTermEnergy: 0 })
      if (calculated.prescription !== 'normal') prescription = calculated.prescription
    }
    const debtScore = Math.round(accumulatedDebt)
    const readinessScore = 100 - debtScore
    const crashRisk = readinessScore < 20 ? 'critical' : readinessScore < 40 ? 'high' : readinessScore < 65 ? 'rising' : 'low'
    return {
      debtScore,
      readinessScore,
      fatigueMultiplier: readinessScore < 50 ? 0.5 : 1,
      crashRisk,
      warning: crashRisk === 'low' ? 'Capacity stable.' : crashRisk === 'rising' ? 'Fatigue is stacking. Recover before output degrades.' : 'Accumulated fatigue indicates crash risk. Start a recovery method.',
      prescription,
      reasons: [...reasons],
      ledger,
      latest
    }
  }

  private timeRangeForDate(date: string): TimeTrackingRange {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error('Expected a date in YYYY-MM-DD format.')
    const start = new Date(`${date}T00:00:00`)
    if (!Number.isFinite(start.getTime())) throw new Error('Invalid date.')
    const end = new Date(start)
    end.setDate(end.getDate() + 1)
    return { start: start.toISOString(), end: end.toISOString() }
  }

  private normalizeTimeRange(input?: string | TimeTrackingRange): TimeTrackingRange {
    if (!input || typeof input === 'string') return this.timeRangeForDate(input ?? localDateKey())
    const start = new Date(input.start)
    const end = new Date(input.end)
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start) {
      throw new Error('The time range must contain valid start and end timestamps, with end after start.')
    }
    return { start: start.toISOString(), end: end.toISOString() }
  }

  private segmentBounds(record: EntityRecord, fallbackEnd = Date.now()): { start: number; end: number } | null {
    const start = Date.parse(String(record.startedAt ?? record.start ?? ''))
    if (!Number.isFinite(start)) return null
    const explicitEnd = Date.parse(String(record.endedAt ?? record.end ?? ''))
    const end = Number.isFinite(explicitEnd) ? explicitEnd : fallbackEnd
    return { start, end: Math.max(start, end) }
  }

  private focusSessionSegments(session: EntityRecord, at = Date.now()): TimeSegment[] {
    const sessionEnd = Date.parse(String(session.endedAt ?? session.checkpointAt ?? session.updatedAt ?? ''))
    const checkpoint = Date.parse(String(session.checkpointAt ?? ''))
    const openFallback = session.status === 'running' ? Math.max(at, Number.isFinite(checkpoint) ? checkpoint : at) : Number.isFinite(sessionEnd) ? sessionEnd : at
    const physical = this.focusSegmentsForSession(session.id)
      .map((segment): TimeSegment | null => {
        const bounds = this.segmentBounds(segment, openFallback)
        if (!bounds) return null
        return {
          id: segment.id,
          sessionId: session.id,
          startedAt: new Date(bounds.start).toISOString(),
          endedAt: segment.endedAt || segment.end || session.status !== 'running' ? new Date(bounds.end).toISOString() : undefined,
          elapsedSeconds: Math.max(0, Math.floor((bounds.end - bounds.start) / 1000))
        }
      })
      .filter((segment): segment is TimeSegment => Boolean(segment))
      .sort((left, right) => left.startedAt.localeCompare(right.startedAt))
    const physicalSeconds = physical.reduce((sum, segment) => sum + segment.elapsedSeconds, 0)
    const savedSeconds = Math.max(0, Number(session.elapsedSeconds ?? 0))
    const legacyRunningSeconds = !physical.length && session.status === 'running' && session.startedAt
      ? Math.max(0, Math.floor((at - Date.parse(String(session.startedAt))) / 1000))
      : 0
    const legacyTotalSeconds = savedSeconds + legacyRunningSeconds
    const legacySeconds = Math.max(0, Math.floor(legacyTotalSeconds - physicalSeconds))
    if (!physical.length && legacyTotalSeconds > 0) {
      const endCandidate = Date.parse(String(session.endedAt ?? session.updatedAt ?? session.createdAt ?? ''))
      const end = session.status === 'running' ? at : Number.isFinite(endCandidate) ? endCandidate : at
      return [{
        id: `legacy:${session.id}`,
        sessionId: session.id,
        startedAt: new Date(end - legacyTotalSeconds * 1000).toISOString(),
        endedAt: new Date(end).toISOString(),
        elapsedSeconds: Math.floor(legacyTotalSeconds),
        virtual: true
      }]
    }
    if (legacySeconds > 0) {
      const firstStart = physical.length ? Date.parse(physical[0]!.startedAt) : at
      physical.unshift({
        id: `legacy-carry:${session.id}`,
        sessionId: session.id,
        startedAt: new Date(firstStart - legacySeconds * 1000).toISOString(),
        endedAt: new Date(firstStart).toISOString(),
        elapsedSeconds: legacySeconds,
        virtual: true
      })
    }
    return physical
  }

  private overlapSeconds(start: string, end: string | undefined, range: TimeTrackingRange, fallbackEnd = Date.now()): number {
    const startMs = Date.parse(start)
    const parsedEnd = end ? Date.parse(end) : fallbackEnd
    const rangeStart = Date.parse(range.start)
    const rangeEnd = Date.parse(range.end)
    if (![startMs, parsedEnd, rangeStart, rangeEnd].every(Number.isFinite)) return 0
    return Math.max(0, Math.floor((Math.min(parsedEnd, rangeEnd) - Math.max(startMs, rangeStart)) / 1000))
  }

  private focusSessionOverlapSeconds(session: EntityRecord, range: TimeTrackingRange, at = Date.now()): number {
    const checkpoint = Date.parse(String(session.checkpointAt ?? ''))
    const effectiveAt = Math.max(at, Number.isFinite(checkpoint) ? checkpoint : at)
    return this.focusSessionSegments(session, effectiveAt)
      .reduce((sum, segment) => sum + this.overlapSeconds(segment.startedAt, segment.endedAt, range, effectiveAt), 0)
  }

  private focusElapsedSeconds(session: EntityRecord, at = Date.now()): number {
    return this.focusSessionSegments(session, at).reduce((sum, segment) => sum + segment.elapsedSeconds, 0)
  }

  private physicalFocusElapsedSeconds(sessionId: string, at = Date.now()): number {
    return this.focusSegmentsForSession(sessionId)
      .reduce((sum, segment) => {
        const bounds = this.segmentBounds(segment, at)
        return sum + (bounds ? Math.max(0, Math.floor((bounds.end - bounds.start) / 1000)) : 0)
      }, 0)
  }

  private focusSessionDates(session: EntityRecord, at = Date.now()): string[] {
    const dates = new Set<string>()
    if (session.date) dates.add(String(session.date))
    for (const segment of this.focusSessionSegments(session, at)) {
      const start = new Date(segment.startedAt)
      const parsedEnd = segment.endedAt ? Date.parse(segment.endedAt) : at
      const end = new Date(Math.max(start.getTime(), parsedEnd - 1))
      const cursor = new Date(`${localDateKey(start)}T00:00:00`)
      while (cursor <= end) {
        dates.add(localDateKey(cursor))
        cursor.setDate(cursor.getDate() + 1)
      }
    }
    return [...dates]
  }

  private syncFocusedWorkForSession(session: EntityRecord, at = Date.now()): void {
    for (const date of this.focusSessionDates(session, at)) this.syncFocusedWork(date)
  }

  private activeFocusSession(): EntityRecord | undefined {
    const row = this.db.prepare(`
      SELECT data_json
      FROM focus_sessions
      WHERE json_extract(data_json, '$.status') IN ('running', 'paused')
      ORDER BY updated_at DESC
      LIMIT 1
    `).get()
    return row ? parseRow(row) : undefined
  }

  /** Lightweight focus lookup for background services that do not need the full dashboard state. */
  getActiveFocusSession(includeElapsed = true): EntityRecord | null {
    const active = this.activeFocusSession()
    if (!active) return null
    return includeElapsed ? { ...active, elapsedSeconds: this.focusElapsedSeconds(active) } : active
  }

  private focusSessionsForDate(date: string): EntityRecord[] {
    return (this.db.prepare(`
      SELECT data_json
      FROM focus_sessions
      WHERE json_extract(data_json, '$.date') = ?
      ORDER BY updated_at DESC
    `).all(date) as unknown[]).map(parseRow)
  }

  private focusSegmentsForSession(sessionId: string): EntityRecord[] {
    return (this.db.prepare(`
      SELECT data_json
      FROM focus_segments
      WHERE json_extract(data_json, '$.sessionId') = ?
      ORDER BY updated_at DESC
    `).all(sessionId) as unknown[]).map(parseRow)
  }

  private activitySegmentsForSession(sessionId: string): EntityRecord[] {
    return (this.db.prepare(`
      SELECT data_json
      FROM activity_segments
      WHERE json_extract(data_json, '$.sessionId') = ?
      ORDER BY updated_at DESC
    `).all(sessionId) as unknown[]).map(parseRow)
  }

  private openActivitySegmentForSession(sessionId: string): EntityRecord | undefined {
    const row = this.db.prepare(`
      SELECT data_json
      FROM activity_segments
      WHERE json_extract(data_json, '$.sessionId') = ?
        AND json_extract(data_json, '$.endedAt') IS NULL
      ORDER BY updated_at DESC
      LIMIT 1
    `).get(sessionId)
    return row ? parseRow(row) : undefined
  }

  private openActivitySegments(): EntityRecord[] {
    return (this.db.prepare(`
      SELECT data_json
      FROM activity_segments
      WHERE json_extract(data_json, '$.endedAt') IS NULL
      ORDER BY updated_at DESC
    `).all() as unknown[]).map(parseRow)
  }

  private openFocusSegmentForSession(sessionId: string): EntityRecord | undefined {
    const row = this.db.prepare(`
      SELECT data_json
      FROM focus_segments
      WHERE json_extract(data_json, '$.sessionId') = ?
        AND json_extract(data_json, '$.endedAt') IS NULL
        AND json_extract(data_json, '$.end') IS NULL
      ORDER BY updated_at DESC
      LIMIT 1
    `).get(sessionId)
    return row ? parseRow(row) : undefined
  }

  private pendingFocusCompletionReview(): EntityRecord | null {
    const row = this.db.prepare(`
      SELECT data_json
      FROM focus_sessions
      WHERE json_extract(data_json, '$.completionReviewPending') = 1
      ORDER BY COALESCE(
        json_extract(data_json, '$.endedAt'),
        json_extract(data_json, '$.updatedAt'),
        updated_at
      ) DESC
      LIMIT 1
    `).get()
    return row ? parseRow(row) : null
  }

  private openFocusSegment(sessionId: string, at = new Date()): EntityRecord {
    const existing = this.openFocusSegmentForSession(sessionId)
    if (existing) return existing
    return this.upsert('focusSegments', {
      id: randomUUID(),
      sessionId,
      startedAt: at.toISOString(),
      endedAt: null
    })
  }

  private closeFocusSegment(sessionId: string, at = new Date()): void {
    const segment = this.openFocusSegmentForSession(sessionId)
    if (!segment) return
    const start = Date.parse(String(segment.startedAt ?? segment.start ?? at.toISOString()))
    const end = Math.max(start, at.getTime())
    this.upsert('focusSegments', {
      ...segment,
      endedAt: new Date(end).toISOString(),
      elapsedSeconds: Math.max(0, Math.floor((end - start) / 1000))
    })
  }

  checkpointFocusSession(at = new Date()): FocusSessionState {
    const active = this.activeFocusSession()
    if (active?.status === 'running' && active.accountingSuspended !== true) {
      const elapsedSeconds = this.focusElapsedSeconds(active, at.getTime())
      this.quietUpdate('focusSessions', active.id, { elapsedSeconds, checkpointAt: at.toISOString() }, at.toISOString())
    }
    return this.getFocusState(String(active?.date ?? localDateKey(at)))
  }

  /**
   * Stop a stale automatic stopwatch at its last observed activity heartbeat.
   * Manual sessions and GOD MODE are never stopped by this reconciliation.
   */
  expireStaleAutomaticTracking(at = new Date(), includeUnchangedState = true): FocusSessionState | null {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey(at))
    if (active?.status !== 'running' || active.automatic !== true) return includeUnchangedState ? this.getFocusState(date) : null
    const observedTimes = this.activitySegmentsForSession(active.id)
      .flatMap((segment) => [segment.lastSeenAt, segment.endedAt])
      .map((value) => Date.parse(String(value ?? '')))
      .filter(Number.isFinite)
    if (this.lastActivitySampleAt !== undefined) observedTimes.push(this.lastActivitySampleAt)
    if (!observedTimes.length) return includeUnchangedState ? this.getFocusState(date) : null
    const lastObservedAt = Math.max(...observedTimes)
    if (at.getTime() - lastObservedAt <= ACTIVITY_SAMPLE_FRESHNESS_MS) return includeUnchangedState ? this.getFocusState(date) : null
    return this.stopFocusSession(false, new Date(lastObservedAt))
  }

  /**
   * Close accounting while preserving an unpausable GOD MODE commitment. The
   * next non-idle activity sample automatically opens a fresh focus segment.
   */
  suspendFocusAccounting(reason = 'system_idle', excludedSeconds = 0, at = new Date()): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey(at))
    if (active?.status !== 'running' || active.godMode !== true) {
      throw new Error('Focus accounting can only be suspended for a running GOD MODE session.')
    }
    if (active.accountingSuspended === true) return this.getFocusState(date)
    const safeExcluded = Number.isFinite(excludedSeconds) ? Math.max(0, excludedSeconds) : 0
    const requestedClosedAt = at.getTime() - safeExcluded * 1000
    const openSegment = this.openFocusSegmentForSession(active.id)
    const openSegmentStart = Date.parse(String(openSegment?.startedAt ?? openSegment?.start ?? ''))
    const closedAt = new Date(Number.isFinite(openSegmentStart) ? Math.max(openSegmentStart, requestedClosedAt) : requestedClosedAt)
    this.closeFocusSegment(active.id, closedAt)
    this.closeActivityTracking(reason, closedAt)
    const elapsedSeconds = this.physicalFocusElapsedSeconds(active.id, closedAt.getTime())
    this.quietUpdate('focusSessions', active.id, {
      elapsedSeconds,
      startedAt: null,
      checkpointAt: closedAt.toISOString(),
      accountingSuspended: true,
      accountingSuspendReason: reason,
      accountingSuspendedAt: closedAt.toISOString()
    }, closedAt.toISOString())
    this.automaticCandidate = undefined
    this.automaticNonFocusSince = undefined
    this.resetDistractionCandidate(true)
    this.godModeBlockedLabelId = undefined
    this.pendingGodModeBlock = undefined
    this.syncFocusedWorkForSession(active, closedAt.getTime())
    return this.getFocusState(date)
  }

  private resumeSuspendedFocusAccounting(session: EntityRecord, at: Date): EntityRecord {
    if (session.status !== 'running' || session.godMode !== true || session.accountingSuspended !== true) return session
    const resumed = this.quietUpdate('focusSessions', session.id, {
      startedAt: at.toISOString(),
      checkpointAt: at.toISOString(),
      accountingSuspended: false,
      accountingSuspendReason: null,
      accountingSuspendedAt: null
    }, at.toISOString()) ?? session
    this.openFocusSegment(session.id, at)
    return resumed
  }

  recoverInterruptedTracking(): void {
    for (const session of this.list('focusSessions').filter((candidate) => candidate.status === 'running')) {
      const openSegment = this.openFocusSegmentForSession(session.id)
      const evidenceTimes = [openSegment?.startedAt, openSegment?.updatedAt, session.startedAt, session.updatedAt, session.checkpointAt]
        .map((value) => Date.parse(String(value ?? '')))
        .filter(Number.isFinite)
      const evidenceAt = evidenceTimes.length ? Math.min(Date.now(), Math.max(...evidenceTimes)) : Date.now()
      const recoveredAt = new Date(evidenceAt)
      this.closeFocusSegment(session.id, recoveredAt)
      this.closeActivityTracking('interrupted', recoveredAt)
      const elapsedSeconds = this.focusElapsedSeconds(session, recoveredAt.getTime())
      const recovered = session.automatic === true
        ? {
            ...session,
            status: 'stopped',
            startedAt: null,
            endedAt: recoveredAt.toISOString(),
            checkpointAt: recoveredAt.toISOString(),
            elapsedSeconds,
            pauseReason: null,
            stopReason: 'app_interrupted',
            accountingSuspended: false
          }
        : session.godMode === true
          ? {
              ...session,
              status: 'running',
              startedAt: null,
              checkpointAt: recoveredAt.toISOString(),
              elapsedSeconds,
              pauseReason: null,
              accountingSuspended: true,
              accountingSuspendReason: 'app_interrupted',
              accountingSuspendedAt: recoveredAt.toISOString()
            }
          : {
              ...session,
              status: 'paused',
              startedAt: null,
              checkpointAt: recoveredAt.toISOString(),
              elapsedSeconds,
              pauseReason: 'app_interrupted',
              accountingSuspended: false
            }
      this.upsert('focusSessions', recovered)
      this.syncFocusedWorkForSession(session, recoveredAt.getTime())
    }
    this.lastActivitySampleAt = undefined
  }

  private configuredWorkMetricId(): string {
    try {
      const preferences = JSON.parse(this.getSetting(HUD_PREFERENCES_STORAGE_KEY) ?? '{}') as Record<string, unknown>
      if (Object.prototype.hasOwnProperty.call(preferences, 'workTodayMetricId')) {
        return typeof preferences.workTodayMetricId === 'string' ? preferences.workTodayMetricId.trim() : ''
      }
    } catch {
      // Fall through to the legacy name match.
    }
    return this.exportPreset().metrics.find((item) => /hours? worked|focused work|deep work/i.test(`${item.id} ${item.name}`))?.id ?? ''
  }

  private syncFocusedWork(date: string): void {
    const range = this.timeRangeForDate(date)
    const totalMinutes = Math.floor(this.list('focusSessions')
      .filter((session) => this.areaRecord(session.areaId).id === DEFAULT_AREA_ID)
      .reduce((sum, session) => sum + this.focusSessionOverlapSeconds(session, range) / 60, 0))
    const metrics = this.exportPreset().metrics
    const configuredMetricId = this.configuredWorkMetricId()
    if (!configuredMetricId) return
    const metric = metrics.find((item) => item.id === configuredMetricId)
    if (!metric) return
    if (!['number', 'duration_minutes'].includes(metric.valueType)) return
    const unit = metric.unit.toLowerCase()
    const numericValue = /seconds?|secs?\b/.test(unit)
      ? totalMinutes * 60
      : metric.valueType === 'duration_minutes' || /minutes?|mins?\b/.test(unit)
        ? totalMinutes
        : Math.round(totalMinutes / 60 * 100) / 100
    const id = `focus_sessions_${date}`
    const existing = (this.list('observations') as MetricObservation[]).find((item) => item.id === id)
    if (!existing && totalMinutes <= 0) return
    if (existing?.metricId === metric.id && Number(existing.numericValue ?? 0) === numericValue) {
      this.reconcileMetricIdentityEvidence(metric.id, date)
      return
    }
    this.logObservation({
      id,
      metricId: metric.id,
      date,
      numericValue,
      booleanValue: null,
      source: 'time_tracking'
    })
  }

  private getEnergyState(date: string): { dailyBattery: number; longTermEnergy: number; drainToday: number; rechargeToday: number; recommendation: string; energyLedger: EnergyLedgerEntry[] } {
    const recovery = this.getRecoveryState(date)
    const sessions = this.focusSessionsForDate(date)
    const minutes = sessions.reduce((sum, session) => sum + this.focusElapsedSeconds(session) / 60, 0)
    const taskById = new Map(this.listWorkspaceRecords('db_tasks').map((task) => [task.id, task]))
    let elapsedFocusMinutes = 0
    const energyLedger: EnergyLedgerEntry[] = [...recovery.ledger]
    const drainToday = Math.round(sessions.reduce((sum, session) => {
      const task = taskById.get(String(session.taskId))
      const intensity = String(task?.intensityZone ?? task?.difficulty ?? 'Standard')
      const taskType = String(task?.taskType ?? '')
      const intensityMultiplier = intensity === 'Boss' || intensity === '7' ? 1.8 : intensity === '6' ? 1.6 : intensity === 'Hard' || intensity === '5' ? 1.4 : intensity === 'Trivial' ? 0.6 : 1
      const cognitiveMultiplier = /deep work|focus|creative|strategy|coding|writing/i.test(taskType) ? 1.35 : 1
      const sessionMinutes = this.focusElapsedSeconds(session) / 60
      const midpoint = elapsedFocusMinutes + sessionMinutes / 2
      const sustainedLoadMultiplier = midpoint > 300 ? 2 : midpoint > 180 ? 1.65 : midpoint > 90 ? 1.3 : 1
      elapsedFocusMinutes += sessionMinutes
      const points = sessionMinutes / 60 * Number(task?.energyCostPerHour ?? 18) * intensityMultiplier * cognitiveMultiplier * sustainedLoadMultiplier
      if (points > 0.05) energyLedger.push({ id: `focus_${session.id}`, date, source: String(task?.title ?? session.taskTitle ?? 'Focus session'), detail: `${Math.round(sessionMinutes)} verified focus minutes`, dailyBattery: -Math.round(points), longTermEnergy: 0 })
      return sum + points
    }, 0))
    const recoveryRuns = this.listWorkspaceRecords('db_recovery').filter((run) => String(run.date ?? '').startsWith(date) && run.status === 'Done')
    const recoveryMethods = new Map(this.listWorkspaceRecords('db_recovery_methods').map((method) => [method.id, method]))
    const dailyRecovery = (run: EntityRecord): number => Number(recoveryMethods.get(String(run.methodId ?? ''))?.dailyRechargePoints ?? run.dailyRechargePoints ?? Number(run.readinessGain ?? 10) * 0.6)
    const habitById = new Map(this.listWorkspaceRecords('db_habits').map((habit) => [habit.id, habit]))
    const habitEnergy = this.list('habitLogs').filter((log) => log.date === date && log.skipped !== true && log.value !== false && Number(log.value) > 0).reduce((sum, log) => {
      const habit = habitById.get(String(log.habitId))
      const points = Number(habit?.energyPoints ?? 0)
      const effect = habit?.energyEffect === 'drain' ? -points : habit?.energyEffect === 'recovery' ? points : 0
      if (effect) energyLedger.push({ id: `habit_${log.id}`, date, source: String(habit?.title ?? 'Habit'), detail: 'Configured habit energy effect.', dailyBattery: Math.round(effect), longTermEnergy: 0 })
      return sum + effect
    }, 0)
    const metricById = new Map(this.listWorkspaceRecords('db_metrics').map((metric) => [metric.id, metric]))
    const metricEnergy = (this.list('observations') as MetricObservation[]).filter((observation) => observation.date === date).reduce((sum, observation) => {
      const metric = metricById.get(observation.metricId)
      const effect = String(metric?.energyEffect ?? (metric?.energyMode === 'independent' ? 'drain' : 'neutral'))
      if (effect === 'neutral') return sum
      const value = observation.numericValue ?? (observation.booleanValue ? 1 : 0)
      const points = Number(value ?? 0) * Number(metric?.energyPointsPerUnit ?? metric?.energyCostPerUnit ?? 0)
      const energy = effect === 'recovery' ? points : -points
      if (energy) energyLedger.push({ id: `metric_${observation.id}`, date, source: String(metric?.title ?? metric?.name ?? observation.metricId), detail: 'Configured trackable energy effect.', dailyBattery: Math.round(energy), longTermEnergy: 0 })
      return sum + energy
    }, 0)
    const rawRechargeToday = recoveryRuns.reduce((sum, run) => sum + dailyRecovery(run), 0) + Math.max(0, habitEnergy) + Math.max(0, metricEnergy)
    for (const run of recoveryRuns) energyLedger.push({ id: `battery_recovery_${run.id}`, date, source: String(run.title ?? 'Completed recovery'), detail: 'Completed recovery recharged today’s battery.', dailyBattery: Math.round(dailyRecovery(run)), longTermEnergy: 0 })
    const rechargeToday = Math.round(Math.min(40, rawRechargeToday))
    const longTermEnergy = recovery.readinessScore
    const observations = this.list('observations') as MetricObservation[]
    const sleepMetric = this.exportPreset().metrics
      .filter((item) => /sleep/i.test(`${item.id} ${item.name}`) && !['boolean', 'text'].includes(item.valueType))
      .sort((a, b) => (/^sleep_hours$/i.test(a.id) ? -1 : /^sleep_hours$/i.test(b.id) ? 1 : 0))[0]
    const sleep = observations.find((item) => item.date === date && item.metricId === sleepMetric?.id)?.numericValue
    const limit = (value: number): number => Math.max(0, Math.min(100, value))
    const sleepScore = sleep === null || sleep === undefined ? 70 : limit(Number(sleep) / 8 * 100)
    const previous = new Date(`${date}T00:00:00Z`)
    previous.setUTCDate(previous.getUTCDate() - 1)
    const previousDate = localDateKey(previous)
    const previousRecovery = this.listWorkspaceRecords('db_recovery')
      .filter((run) => String(run.date ?? run.scheduledStart ?? '').startsWith(previousDate) && run.status === 'Done')
      .reduce((sum, run) => sum + dailyRecovery(run), 0)
    const startBattery = limit(longTermEnergy * 0.6 + sleepScore * 0.25 + Math.min(100, previousRecovery * 5) * 0.15)
    const reserveCeiling = limit(40 + longTermEnergy * 0.6)
    const totalDrain = Math.round(drainToday + Math.max(0, -metricEnergy) + Math.max(0, -habitEnergy))
    const dailyBattery = Math.round(limit(Math.min(reserveCeiling, startBattery - totalDrain + rechargeToday)))
    energyLedger.push(
      { id: `battery_start_${date}`, date, source: 'Battery start', detail: `Started from reserve ${longTermEnergy}%, sleep score ${Math.round(sleepScore)}%, and yesterday's completed recovery. Ceiling ${Math.round(reserveCeiling)}%.`, dailyBattery: Math.round(startBattery), longTermEnergy: 0 },
      { id: `battery_total_drain_${date}`, date, source: 'Battery drain: total spend', detail: 'Verified focus, draining metrics, and draining habits consumed today’s spendable capacity.', dailyBattery: -totalDrain, longTermEnergy: 0 },
      { id: `battery_total_recharge_${date}`, date, source: 'Battery recovery: capped recharge', detail: `Completed recovery and restoring trackables recharged today. Raw ${Math.round(rawRechargeToday)}, capped at ${rechargeToday}.`, dailyBattery: rechargeToday, longTermEnergy: 0 },
      { id: `battery_result_${date}`, date, source: 'Battery checkpoint', detail: `Daily Battery ended at ${dailyBattery}% after ceiling, drain, and recharge.`, dailyBattery: 0, longTermEnergy: 0 }
    )
    const recommendation = dailyBattery < 15 || longTermEnergy < 30
      ? 'Crash risk: stop heavy work and complete recovery.'
      : dailyBattery < 40 || longTermEnergy < 55
        ? 'Strained: finish the current priority, then recover.'
        : minutes > 240
          ? 'Capacity is still stable. Integrate a recovery block soon.'
          : 'Capacity stable. Spend it on the highest-value task.'
    return { dailyBattery, longTermEnergy, drainToday: totalDrain, rechargeToday, recommendation, energyLedger: energyLedger.sort((a, b) => b.date.localeCompare(a.date)) }
  }

  getFocusState(date = localDateKey()): FocusSessionState {
    const sessions = this.focusSessionsForDate(date)
    const workSessions = sessions.filter((session) => this.areaRecord(session.areaId).id === DEFAULT_AREA_ID)
    const active = this.getActiveFocusSession()
    const pendingCompletionReview = this.pendingFocusCompletionReview()
    const tasks = this.listWorkspaceRecords('db_tasks').filter((task) =>
      task.status !== 'Done' && task.status !== 'Paused' &&
      (!task.scheduledStart || String(task.scheduledStart).startsWith(date) || ['Doing', 'Active', 'Scheduled'].includes(String(task.status)))
    )
    const energy = this.getEnergyState(date)
    const outputValues = Object.fromEntries((this.list('observations') as MetricObservation[])
      .filter((observation) => observation.date === date && observation.numericValue !== null && observation.numericValue !== undefined)
      .map((observation) => [observation.metricId, Number(observation.numericValue)]))
    return {
      active,
      pendingCompletionReview,
      tasks,
      metrics: this.exportPreset().metrics.filter((metric) => metric.active && metric.valueType !== 'text' && !/focused work|deep work/i.test(`${metric.id} ${metric.name}`)),
      outputValues,
      todayMinutes: Math.round(workSessions.reduce((sum, session) => sum + this.focusElapsedSeconds(session) / 60, 0)),
      ...energy
    }
  }

  startFocusSession(options?: FocusStartOptions): FocusSessionState
  startFocusSession(taskId?: string, targetMinutes?: number, mode?: 'focus' | 'production'): FocusSessionState
  startFocusSession(input?: string | FocusStartOptions, legacyTargetMinutes?: number, legacyMode: 'focus' | 'production' = 'focus'): FocusSessionState {
    const options: FocusStartOptions = typeof input === 'object' && input !== null
      ? input
      : { taskId: input, targetMinutes: legacyTargetMinutes, mode: legacyMode }
    const date = localDateKey()
    const current = this.activeFocusSession()
    if (options.godMode === true && this.getUniversalGodMode().active) {
      throw new Error('Universal GOD MODE is already active. Use a normal focus timer inside it.')
    }
    if (current?.status === 'running' && current.godMode === true) {
      throw new Error('GOD MODE is already running. Stop or complete it before starting another session.')
    }
    const initialTrackingSettings = this.getTimeTrackingSettings()
    if (options.godMode === true && !initialTrackingSettings.watcherEnabled) throw new Error('GOD MODE requires Activity Tracking to be enabled.')
    if (options.godMode === true && !initialTrackingSettings.nonFocusLabelIds.length) throw new Error('GOD MODE requires at least one Non-Focus Category.')
    if (current) this.stopFocusSession(false)
    if (initialTrackingSettings.trackingPaused) this.setTimeTrackingSettings({ trackingPaused: false })
    const trackingSettings = this.getTimeTrackingSettings()
    this.automaticCandidate = undefined
    this.automaticNonFocusSince = undefined
    this.resetDistractionCandidate(true)
    this.godModeBlockedLabelId = undefined
    this.pendingGodModeBlock = undefined
    const plan = options.plannedSessionId ? this.getWorkspaceRecord('db_time_sessions', options.plannedSessionId) : undefined
    if (options.plannedSessionId && !plan) throw new Error('Planned session not found.')
    const taskId = options.taskId ?? (plan?.taskId ? String(plan.taskId) : undefined)
    const task = taskId ? this.getWorkspaceRecord('db_tasks', taskId) : undefined
    if (taskId && !task) throw new Error('Task not found.')
    if (task) this.saveWorkspaceRecord('db_tasks', { ...task, status: 'Doing' })
    const mode = options.mode ?? legacyMode
    const taskAreaId = task ? this.resolveAssignedAreaId('db_tasks', task.id) : undefined
    const requestedAreaId = taskAreaId ?? options.areaId ?? task?.areaId
    if (typeof requestedAreaId === 'string' && requestedAreaId && !this.isAreaAvailable(requestedAreaId)) {
      throw new Error('This Area is no longer available. Choose another Area for the timer.')
    }
    const area = this.areaRecord(requestedAreaId)
    const areaId = area.id
    const isWorkArea = areaId === DEFAULT_AREA_ID
    const explicitLabel = isWorkArea && typeof options.labelId === 'string' && options.labelId.length > 0
    const plannedLabelId = plan?.labelId ? String(plan.labelId) : undefined
    const taskLabelId = task?.timeLabelId ? String(task.timeLabelId) : task?.labelId ? String(task.labelId) : undefined
    const defaultLabelId = mode === 'production' ? 'time_label_deep_work' : undefined
    // Labels classify Work. Fitness, Hobby, and custom Areas are already
    // classified by their Area and must not inherit Work labels.
    const labelId = isWorkArea ? (explicitLabel ? options.labelId : plannedLabelId ?? taskLabelId ?? defaultLabelId) : undefined
    if (labelId && !this.getWorkspaceRecord('db_time_labels', labelId)) throw new Error('Time label not found.')
    const labelSource: TimeLabelSource = isWorkArea
      ? explicitLabel ? 'manual' : plannedLabelId ? 'plan' : taskLabelId ? 'task' : 'default'
      : 'default'
    const completionMetricIds = [...new Set([
      ...(Array.isArray(options.completionMetricIds) ? options.completionMetricIds : []),
      options.completionMetricId
    ].map((value) => String(value ?? '').trim()).filter(Boolean))]
    for (const completionMetricId of completionMetricIds) {
      if (!this.getWorkspaceRecord('db_metrics', completionMetricId)) throw new Error('Completion metric not found.')
    }
    const timestamp = new Date()
    const workFallbackTitle = mode === 'production' ? 'Production session' : 'Unassigned focus session'
    const sessionTitle = isWorkArea
      ? options.title?.trim() || (plan?.title ? String(plan.title) : task ? String(task.title) : workFallbackTitle)
      : String(area.title ?? area.name ?? 'Area')
    const session = this.upsert('focusSessions', {
      id: randomUUID(),
      date,
      taskId: task?.id ?? null,
      priorityTaskKey: String(options.priorityTaskKey ?? '').trim() || null,
      priorityTaskTitle: String(options.priorityTaskTitle ?? '').trim() || null,
      taskTitle: isWorkArea ? (task ? String(task.title) : workFallbackTitle) : sessionTitle,
      title: sessionTitle,
      description: options.description ?? (plan?.description ? String(plan.description) : ''),
      labelId: labelId ?? null,
      labelSource,
      labelLocked: isWorkArea ? explicitLabel : true,
      plannedSessionId: plan?.id ?? null,
      mode,
      areaId,
      completionMetricIds,
      completionMetricId: completionMetricIds[0] ?? null,
      completionMetricValue: null,
      completionReviewPending: false,
      timerStyle: options.timerStyle ?? null,
      status: 'running',
      automatic: false,
      godMode: options.godMode === true,
      godModeNonFocusLabelIds: options.godMode === true ? [...trackingSettings.nonFocusLabelIds] : [],
      accountingSuspended: false,
      sessionStartedAt: timestamp.toISOString(),
      startedAt: timestamp.toISOString(),
      elapsedSeconds: 0,
      checkpointAt: timestamp.toISOString(),
      targetMinutes: options.targetMinutes ?? Number(plan?.targetMinutes ?? task?.estimateMinutes ?? 0),
      metricIds: Array.isArray(task?.metricIds) ? task.metricIds : task?.metricId ? [task.metricId] : []
    })
    this.openFocusSegment(session.id, timestamp)
    return this.getFocusState(date)
  }

  pauseFocusSession(reason = 'manual', excludedSeconds = 0): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (active?.status === 'running' && active.godMode === true) {
      throw new Error('GOD MODE cannot be paused. Stop or complete the session instead.')
    }
    if (active?.status === 'running') {
      const safeExcluded = Number.isFinite(excludedSeconds) ? Math.max(0, excludedSeconds) : 0
      const closedAt = new Date(Date.now() - safeExcluded * 1000)
      this.closeFocusSegment(active.id, closedAt)
      this.closeActivityTracking(reason === 'idle' ? 'idle' : 'paused', closedAt)
      this.automaticCandidate = undefined
      this.automaticNonFocusSince = undefined
      this.resetDistractionCandidate(true)
      this.godModeBlockedLabelId = undefined
      this.pendingGodModeBlock = undefined
      const elapsedSeconds = safeExcluded > 0
        ? this.physicalFocusElapsedSeconds(active.id, closedAt.getTime())
        : this.focusElapsedSeconds(active, closedAt.getTime())
      this.upsert('focusSessions', { ...active, status: 'paused', elapsedSeconds, startedAt: null, pauseReason: reason, checkpointAt: closedAt.toISOString(), accountingSuspended: false })
      this.syncFocusedWorkForSession(active, closedAt.getTime())
    }
    return this.getFocusState(date)
  }

  resumeFocusSession(): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (active?.status === 'paused') {
      const timestamp = new Date()
      this.upsert('focusSessions', { ...active, status: 'running', startedAt: timestamp.toISOString(), pauseReason: null, checkpointAt: timestamp.toISOString(), accountingSuspended: false })
      this.openFocusSegment(active.id, timestamp)
    }
    return this.getFocusState(date)
  }

  extendFocusSession(minutes: number): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (!active) throw new Error('No active focus session.')
    if (active.timerStyle !== 'countdown' || Number(active.targetMinutes ?? 0) <= 0) {
      throw new Error('Only an active countdown can be extended.')
    }
    const extension = Math.round(Number(minutes))
    if (!Number.isFinite(extension) || extension < 1 || extension > 240) {
      throw new Error('Extend a countdown by 1 to 240 minutes.')
    }
    const targetMinutes = Math.min(24 * 60, Number(active.targetMinutes) + extension)
    this.upsert('focusSessions', { ...active, targetMinutes })
    return this.getFocusState(date)
  }

  assignFocusSessionTask(taskId?: string): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (!active) throw new Error('No active focus session.')
    const task = taskId ? this.getWorkspaceRecord('db_tasks', taskId) : undefined
    if (taskId && !task) throw new Error('Task not found.')
    const assignedAreaId = task ? this.resolveAssignedAreaId('db_tasks', task.id) : undefined
    if (assignedAreaId && assignedAreaId !== active.areaId) throw new Error('This task belongs to another Area. Start a new timer in that Area to track it.')
    if (task) this.saveWorkspaceRecord('db_tasks', { ...task, status: 'Doing' })
    const area = this.areaRecord(active.areaId)
    const isWorkArea = area.id === DEFAULT_AREA_ID
    const taskLabelId = task?.timeLabelId ? String(task.timeLabelId) : task?.labelId ? String(task.labelId) : undefined
    this.upsert('focusSessions', {
      ...active,
      taskId: task?.id ?? null,
      taskTitle: isWorkArea
        ? task ? String(task.title) : active.mode === 'production' ? 'Production session' : 'Unassigned focus session'
        : String(area.title ?? area.name ?? 'Area'),
      ...(isWorkArea && !active.labelLocked && taskLabelId
        ? { labelId: taskLabelId, labelSource: 'task' }
        : !isWorkArea ? { labelId: null, labelSource: 'default', labelLocked: true } : {}),
      metricIds: Array.isArray(task?.metricIds) ? task.metricIds : task?.metricId ? [task.metricId] : []
    })
    return this.getFocusState(date)
  }

  assignFocusSessionPriorityTask(priorityTaskKey?: string, priorityTaskTitle?: string): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (!active) throw new Error('No active focus session.')
    const key = String(priorityTaskKey ?? '').trim()
    const title = String(priorityTaskTitle ?? '').trim()
    if (key.length > 500 || title.length > 500) throw new Error('Priority task is too long.')
    if (Boolean(key) !== Boolean(title)) throw new Error('Choose a complete priority task.')
    this.upsert('focusSessions', {
      ...active,
      priorityTaskKey: key || null,
      priorityTaskTitle: title || null
    })
    return this.getFocusState(date)
  }

  assignFocusSessionLabel(labelId?: string): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (!active) throw new Error('No active focus session.')
    const area = this.areaRecord(active.areaId)
    if (area.id !== DEFAULT_AREA_ID) throw new Error(`${String(area.title ?? 'Area')} timers do not use Work labels.`)
    if (labelId && !this.getWorkspaceRecord('db_time_labels', labelId)) throw new Error('Time label not found.')
    this.upsert('focusSessions', {
      ...active,
      labelId: labelId ?? null,
      labelSource: 'manual',
      labelLocked: true
    })
    return this.getFocusState(date)
  }

  stopFocusSession(complete = false, at = new Date()): FocusSessionState {
    const active = this.activeFocusSession()
    const date = String(active?.date ?? localDateKey())
    if (active) {
      const timestamp = at
      this.closeFocusSegment(active.id, timestamp)
      this.closeActivityTracking('stopped', timestamp)
      const automaticLabelId = this.areaRecord(active.areaId).id === DEFAULT_AREA_ID && !active.labelLocked
        ? this.dominantActivityLabel(active.id)
        : undefined
      const endedAt = timestamp.toISOString()
      const completionMetricIds = this.focusCompletionMetricIds(active)
      this.upsert('focusSessions', {
        ...active,
        ...(automaticLabelId ? { labelId: automaticLabelId, labelSource: 'rule' } : {}),
        status: complete ? 'completed' : 'stopped',
        elapsedSeconds: this.focusElapsedSeconds(active, timestamp.getTime()),
        startedAt: null,
        endedAt,
        checkpointAt: endedAt,
        accountingSuspended: false,
        accountingSuspendReason: null,
        accountingSuspendedAt: null,
        completionReviewPending: complete && completionMetricIds.length > 0,
        completionReviewedAt: complete && completionMetricIds.length === 0 ? endedAt : null
      })
      const task = active.taskId ? this.getWorkspaceRecord('db_tasks', String(active.taskId)) : undefined
      if (task && complete && !(task.companyScope === 'company' && task.completionMode === 'everyone'))
        this.saveWorkspaceRecord('db_tasks', { ...task, status: 'Done', completedAt: now() })
      const plan = active.plannedSessionId ? this.getWorkspaceRecord('db_time_sessions', String(active.plannedSessionId)) : undefined
      if (plan && complete) this.saveWorkspaceRecord('db_time_sessions', { ...plan, status: 'Completed' })
      this.syncFocusedWorkForSession(active, timestamp.getTime())
      this.reconcileFocusRewards(date)
      this.reconcileResistanceRewards(date, timestamp)
      if (complete && active.godMode === true) {
        this.awardProgressionSource('god_mode', `god_mode:${date}`, date, `Completed ${String(active.taskTitle ?? active.title ?? 'assigned target')}`, undefined, { areaWeights: { [this.areaRecord(active.areaId).id]: 1 } })
      }
      this.automaticCandidate = undefined
      this.automaticNonFocusSince = undefined
      this.resetDistractionCandidate(true)
      this.godModeBlockedLabelId = undefined
      this.pendingGodModeBlock = undefined
    }
    return this.getFocusState(date)
  }

  completeFocusReview(sessionId: string, results: FocusCompletionResult[]): FocusSessionState {
    const session = this.list('focusSessions').find((candidate) => candidate.id === sessionId)
    if (!session) throw new Error('Completed session not found.')
    if (session.completionReviewPending !== true) return this.getFocusState(String(session.date ?? localDateKey()))
    const date = String(session.date ?? localDateKey())
    const allowedMetricIds = new Set(this.focusCompletionMetricIds(session))
    for (const result of results) {
      if (!allowedMetricIds.has(String(result.metricId ?? '').trim())) throw new Error('That metric was not selected for this session.')
      this.logFocusCompletionResult(result, date)
    }
    this.upsert('focusSessions', {
      ...session,
      completionReviewPending: false,
      completionReviewedAt: now()
    })
    return this.getFocusState(date)
  }

  private focusCompletionMetricIds(session: EntityRecord): string[] {
    return [...new Set([
      ...(Array.isArray(session.completionMetricIds) ? session.completionMetricIds : []),
      session.completionMetricId
    ].map((value) => String(value ?? '').trim()).filter(Boolean))]
  }

  private logFocusCompletionResult(result: FocusCompletionResult, date: string): void {
    const metricId = String(result.metricId ?? '').trim()
    if (!metricId) return
    const metricRecord = this.getWorkspaceRecord('db_metrics', metricId)
    if (!metricRecord) return
    const metric = this.exportPreset().metrics.find((candidate) => candidate.id === metricId)
    const valueType = String(metricRecord.valueType ?? metric?.valueType ?? 'number')
    const existing = (this.list('observations') as MetricObservation[])
      .filter((observation) => observation.metricId === metricId && observation.date === date)
      .sort((left, right) => String(right.updatedAt ?? right.createdAt ?? '').localeCompare(String(left.updatedAt ?? left.createdAt ?? '')))[0]
    const id = existing?.id ?? `area_timer_${date}_${metricId}`
    if (valueType === 'boolean') {
      if (result.booleanValue !== true) return
      this.logObservation({ id, metricId, date, numericValue: null, booleanValue: true, source: 'area_timer' })
      return
    }
    const increment = Number(result.numericValue)
    if (!Number.isFinite(increment) || increment === 0) return
    this.logObservation({
      id,
      metricId,
      date,
      numericValue: Number(existing?.numericValue ?? 0) + increment,
      booleanValue: null,
      source: 'area_timer'
    })
  }

  logFocusOutput(metricId: string, value: number): FocusSessionState {
    const date = localDateKey()
    const existing = (this.list('observations') as MetricObservation[]).find((item) => item.metricId === metricId && item.date === date)
    this.logObservation({
      id: existing?.id ?? `focus_output_${date}_${metricId}`,
      metricId,
      date,
      numericValue: value,
      booleanValue: null,
      source: 'focus_hud'
    })
    return this.getFocusState(date)
  }

  getTimeTrackingSettings(): TimeTrackingSettings {
    const defaults: TimeTrackingSettings = {
      watcherEnabled: true,
      trackingPaused: false,
      automaticTrackingEnabled: true,
      autoStartThresholdSeconds: 180,
      automaticCountdownEnabled: false,
      automaticCountdownMinutes: 60,
      autoStopGraceSeconds: 300,
      nonFocusLabelIds: ['time_label_entertainment', 'time_label_gaming', 'time_label_shopping', 'time_label_social_media'],
      distractionBlockerMode: 'off',
      distractionLabelIds: [],
      distractionThresholdSeconds: 30,
      idleThresholdSeconds: 300,
      persistWindowTitles: true,
      persistFullUrls: true,
      godModeExitDifficulty: 1
    }
    try {
      const raw = this.getSetting('time_tracking_settings_v1')
      const stored = JSON.parse(raw ?? '{}') as Partial<TimeTrackingSettings>
      return {
        watcherEnabled: typeof stored.watcherEnabled === 'boolean' ? stored.watcherEnabled : defaults.watcherEnabled,
        trackingPaused: typeof stored.trackingPaused === 'boolean' ? stored.trackingPaused : defaults.trackingPaused,
        automaticTrackingEnabled: typeof stored.automaticTrackingEnabled === 'boolean' ? stored.automaticTrackingEnabled : defaults.automaticTrackingEnabled,
        autoStartThresholdSeconds: Number.isFinite(stored.autoStartThresholdSeconds)
          ? Math.max(1, Math.min(3600, Math.round(Number(stored.autoStartThresholdSeconds))))
          : defaults.autoStartThresholdSeconds,
        automaticCountdownEnabled: typeof stored.automaticCountdownEnabled === 'boolean' ? stored.automaticCountdownEnabled : defaults.automaticCountdownEnabled,
        automaticCountdownMinutes: Number.isFinite(stored.automaticCountdownMinutes)
          ? Math.max(1, Math.min(1440, Math.round(Number(stored.automaticCountdownMinutes))))
          : defaults.automaticCountdownMinutes,
        autoStopGraceSeconds: Number.isFinite(stored.autoStopGraceSeconds)
          ? Math.max(10, Math.min(3600, Math.round(Number(stored.autoStopGraceSeconds))))
          : defaults.autoStopGraceSeconds,
        nonFocusLabelIds: Array.isArray(stored.nonFocusLabelIds) ? stored.nonFocusLabelIds.filter((id): id is string => typeof id === 'string') : raw ? [] : defaults.nonFocusLabelIds,
        distractionBlockerMode: ['off', 'popup', 'notification'].includes(String(stored.distractionBlockerMode))
          ? stored.distractionBlockerMode as TimeTrackingSettings['distractionBlockerMode']
          : defaults.distractionBlockerMode,
        distractionLabelIds: Array.isArray(stored.distractionLabelIds) ? stored.distractionLabelIds.filter((id): id is string => typeof id === 'string') : defaults.distractionLabelIds,
        distractionThresholdSeconds: Number.isFinite(stored.distractionThresholdSeconds)
          ? Math.max(5, Math.min(3600, Math.round(Number(stored.distractionThresholdSeconds))))
          : defaults.distractionThresholdSeconds,
        idleThresholdSeconds: Number.isFinite(stored.idleThresholdSeconds)
          ? Math.max(30, Math.min(3600, Math.round(Number(stored.idleThresholdSeconds))))
          : defaults.idleThresholdSeconds,
        persistWindowTitles: typeof stored.persistWindowTitles === 'boolean' ? stored.persistWindowTitles : defaults.persistWindowTitles,
        persistFullUrls: typeof stored.persistFullUrls === 'boolean' ? stored.persistFullUrls : defaults.persistFullUrls,
        godModeExitDifficulty: [1, 2, 3].includes(Number(stored.godModeExitDifficulty)) ? Number(stored.godModeExitDifficulty) as 1 | 2 | 3 : defaults.godModeExitDifficulty
      }
    } catch {
      return defaults
    }
  }

  setTimeTrackingSettings(patch: Partial<TimeTrackingSettings>): TimeTrackingSettings {
    const current = this.getTimeTrackingSettings()
    const activeFocus = this.activeFocusSession()
    const sessionGodMode = activeFocus?.status === 'running' && activeFocus.godMode === true
    const universalGodMode = this.getUniversalGodMode().active
    if (sessionGodMode && patch.trackingPaused === true) throw new Error('GOD MODE cannot enable Pause Tracking. Stop or complete the session first.')
    if (sessionGodMode || universalGodMode) {
      if (patch.watcherEnabled === false) throw new Error('GOD MODE cannot disable Activity Tracking. Stop or complete the session first.')
      if (patch.godModeExitDifficulty !== undefined && patch.godModeExitDifficulty !== current.godModeExitDifficulty) throw new Error('GOD MODE cannot change its exit difficulty after activation.')
      if (patch.nonFocusLabelIds !== undefined) {
        const before = [...current.nonFocusLabelIds].sort()
        const after = [...new Set(patch.nonFocusLabelIds)].sort()
        if (JSON.stringify(before) !== JSON.stringify(after)) throw new Error('GOD MODE cannot change Non-Focus Categories. Stop or complete the session first.')
      }
    }
    const settings: TimeTrackingSettings = {
      watcherEnabled: patch.watcherEnabled === undefined ? current.watcherEnabled : patch.watcherEnabled === true,
      trackingPaused: patch.trackingPaused === undefined ? current.trackingPaused : patch.trackingPaused === true,
      automaticTrackingEnabled: patch.automaticTrackingEnabled === undefined ? current.automaticTrackingEnabled : patch.automaticTrackingEnabled === true,
      autoStartThresholdSeconds: patch.autoStartThresholdSeconds === undefined ? current.autoStartThresholdSeconds : Math.max(1, Math.min(3600, Math.round(Number(patch.autoStartThresholdSeconds)))),
      automaticCountdownEnabled: patch.automaticCountdownEnabled === undefined ? current.automaticCountdownEnabled : patch.automaticCountdownEnabled === true,
      automaticCountdownMinutes: patch.automaticCountdownMinutes === undefined ? current.automaticCountdownMinutes : Math.max(1, Math.min(1440, Math.round(Number(patch.automaticCountdownMinutes)))),
      autoStopGraceSeconds: patch.autoStopGraceSeconds === undefined ? current.autoStopGraceSeconds : Math.max(10, Math.min(3600, Math.round(Number(patch.autoStopGraceSeconds)))),
      nonFocusLabelIds: patch.nonFocusLabelIds === undefined ? current.nonFocusLabelIds : [...new Set(patch.nonFocusLabelIds.filter((id) => typeof id === 'string'))],
      distractionBlockerMode: patch.distractionBlockerMode === undefined ? current.distractionBlockerMode : patch.distractionBlockerMode,
      distractionLabelIds: patch.distractionLabelIds === undefined ? current.distractionLabelIds : [...new Set(patch.distractionLabelIds.filter((id) => typeof id === 'string'))],
      distractionThresholdSeconds: patch.distractionThresholdSeconds === undefined ? current.distractionThresholdSeconds : Math.max(5, Math.min(3600, Math.round(Number(patch.distractionThresholdSeconds)))),
      idleThresholdSeconds: patch.idleThresholdSeconds === undefined
        ? current.idleThresholdSeconds
        : Math.max(30, Math.min(3600, Math.round(Number(patch.idleThresholdSeconds)))),
      persistWindowTitles: patch.persistWindowTitles === undefined ? current.persistWindowTitles : patch.persistWindowTitles === true,
      persistFullUrls: patch.persistFullUrls === undefined ? current.persistFullUrls : patch.persistFullUrls === true,
      godModeExitDifficulty: patch.godModeExitDifficulty === undefined ? current.godModeExitDifficulty : Math.max(1, Math.min(3, Math.round(Number(patch.godModeExitDifficulty)))) as 1 | 2 | 3
    }
    if (![settings.idleThresholdSeconds, settings.autoStartThresholdSeconds, settings.automaticCountdownMinutes, settings.autoStopGraceSeconds, settings.distractionThresholdSeconds].every(Number.isFinite)) throw new Error('Tracking thresholds and duration must be valid numbers.')
    if (!['off', 'popup', 'notification'].includes(settings.distractionBlockerMode)) throw new Error('Invalid distraction blocker mode.')
    this.setSetting('time_tracking_settings_v1', JSON.stringify(settings))
    const active = this.activeFocusSession()
    if (settings.trackingPaused && active?.status === 'running') {
      if (active.automatic === true) this.stopFocusSession(false)
      else this.pauseFocusSession('tracking_paused')
    } else if (active?.status === 'running' && active.automatic === true && (!settings.watcherEnabled || !settings.automaticTrackingEnabled)) {
      this.stopFocusSession(false)
    }
    if (!settings.watcherEnabled || settings.trackingPaused) {
      this.closeActivityTracking(settings.trackingPaused ? 'tracking_paused' : 'watcher_disabled')
      if (!universalGodMode) this.lastActivitySampleAt = undefined
    }
    if (!settings.automaticTrackingEnabled) this.automaticCandidate = undefined
    this.resetDistractionCandidate(true)
    return settings
  }

  private normalizeTimeLabel(record: EntityRecord): TimeLabel {
    const focusClass = ['focus', 'neutral', 'distracting'].includes(String(record.focusClass))
      ? String(record.focusClass) as TimeFocusClass
      : 'neutral'
    return {
      id: record.id,
      title: String(record.title ?? 'Untitled'),
      description: String(record.description ?? ''),
      color: String(record.color ?? '#72788a'),
      focusClass,
      active: record.status !== 'Archived' && record.active !== false
    }
  }

  saveTimeLabel(input: TimeLabelInput): TimeLabel {
    const title = input.title.trim()
    if (!title) throw new Error('A label name is required.')
    const focusClass = input.focusClass ?? 'neutral'
    if (!['focus', 'neutral', 'distracting'].includes(focusClass)) throw new Error('Invalid focus class.')
    const saved = this.saveWorkspaceRecord('db_time_labels', {
      id: input.id ?? randomUUID(),
      title,
      description: input.description?.trim() ?? '',
      color: input.color?.trim() || '#72788a',
      focusClass,
      status: 'Active'
    })
    return this.normalizeTimeLabel(saved)
  }

  archiveTimeLabel(id: string): void {
    if (!this.getWorkspaceRecord('db_time_labels', id)) return
    this.archiveWorkspaceRecord('db_time_labels', id)
  }

  private normalizeTimePlan(record: EntityRecord): TimePlan {
    const start = String(record.scheduledStart ?? '')
    const end = String(record.scheduledEnd ?? '')
    const derivedMinutes = Math.max(0, Math.round((Date.parse(end) - Date.parse(start)) / 60_000))
    const status = ['Planned', 'Completed', 'Cancelled'].includes(String(record.status))
      ? String(record.status) as TimePlan['status']
      : 'Planned'
    return {
      id: record.id,
      title: String(record.title ?? 'Planned session'),
      description: record.description ? String(record.description) : undefined,
      labelId: record.labelId ? String(record.labelId) : undefined,
      taskId: record.taskId ? String(record.taskId) : undefined,
      scheduledStart: new Date(start).toISOString(),
      scheduledEnd: new Date(end).toISOString(),
      status,
      targetMinutes: Math.max(0, Number(record.targetMinutes ?? derivedMinutes))
    }
  }

  saveTimePlan(input: TimePlanInput): TimePlan {
    const title = input.title.trim()
    const start = new Date(input.scheduledStart)
    const end = new Date(input.scheduledEnd)
    if (!title) throw new Error('A planned session title is required.')
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start) {
      throw new Error('A planned session must end after it starts.')
    }
    if (input.labelId && !this.getWorkspaceRecord('db_time_labels', input.labelId)) throw new Error('Time label not found.')
    if (input.taskId && !this.getWorkspaceRecord('db_tasks', input.taskId)) throw new Error('Task not found.')
    const saved = this.saveWorkspaceRecord('db_time_sessions', {
      id: input.id ?? randomUUID(),
      title,
      description: input.description?.trim() ?? '',
      labelId: input.labelId ?? null,
      taskId: input.taskId ?? null,
      scheduledStart: start.toISOString(),
      scheduledEnd: end.toISOString(),
      targetMinutes: input.targetMinutes ?? Math.max(1, Math.round((end.getTime() - start.getTime()) / 60_000)),
      status: input.status ?? 'Planned'
    })
    return this.normalizeTimePlan(saved)
  }

  archiveTimePlan(id: string): void {
    if (!this.getWorkspaceRecord('db_time_sessions', id)) return
    this.archiveWorkspaceRecord('db_time_sessions', id)
  }

  private normalizeActivityRule(record: EntityRecord): ActivityRule {
    return {
      id: record.id,
      title: String(record.title ?? 'Activity rule'),
      target: ['app', 'site', 'title'].includes(String(record.target)) ? record.target as ActivityRule['target'] : 'app',
      match: ['exact', 'contains', 'regex'].includes(String(record.match)) ? record.match as ActivityRule['match'] : 'contains',
      pattern: String(record.pattern ?? ''),
      titlePattern: record.titlePattern ? String(record.titlePattern) : undefined,
      titleMatch: record.titlePattern && ['exact', 'contains', 'regex'].includes(String(record.titleMatch)) ? record.titleMatch as ActivityRule['titleMatch'] : record.titlePattern ? 'contains' : undefined,
      labelId: record.labelId ? String(record.labelId) : undefined,
      focusClass: ['focus', 'neutral', 'distracting'].includes(String(record.focusClass)) ? record.focusClass as TimeFocusClass : 'neutral',
      priority: Number(record.priority ?? 0),
      active: record.active !== false
    }
  }

  saveActivityRule(input: ActivityRuleInput): ActivityRule {
    const pattern = input.pattern.trim()
    const title = input.title.trim()
    if (!title || !pattern) throw new Error('A rule name and pattern are required.')
    if (input.match === 'regex') {
      try { new RegExp(pattern, 'i') } catch { throw new Error('The activity rule regular expression is invalid.') }
    }
    const titlePattern = input.titlePattern?.trim() || undefined
    const titleMatch = titlePattern ? input.titleMatch ?? 'contains' : undefined
    if (titlePattern && titleMatch === 'regex') {
      try { new RegExp(titlePattern, 'i') } catch { throw new Error('The activity title regular expression is invalid.') }
    }
    if (input.labelId && !this.getWorkspaceRecord('db_time_labels', input.labelId)) throw new Error('Time label not found.')
    const saved = this.upsert('activityRules', {
      id: input.id ?? randomUUID(),
      title,
      target: input.target,
      match: input.match,
      pattern,
      titlePattern: titlePattern ?? null,
      titleMatch: titleMatch ?? null,
      labelId: input.labelId ?? null,
      focusClass: input.focusClass ?? 'neutral',
      priority: Math.round(input.priority ?? 0),
      active: true
    })
    this.activityRulesCache = undefined
    return this.normalizeActivityRule(saved)
  }

  archiveActivityRule(id: string): void {
    const rule = this.get('activityRules', id)
    if (rule) {
      this.upsert('activityRules', { ...rule, active: false })
      this.activityRulesCache = undefined
    }
  }

  private classifyActivity(sample: ActivitySample): { rule?: ActivityRule; labelId?: string; focusClass: TimeFocusClass | 'uncategorized' } {
    // Never let a broad user rule classify or close the local tracking
    // infrastructure (or TranscendenceOS itself) as a distraction.
    if (isProtectedActivityApp(sample.app)) return { focusClass: 'neutral' }
    let siteHost = sample.siteHost ?? ''
    if (!siteHost && sample.url) {
      try { siteHost = new URL(sample.url).hostname } catch { siteHost = '' }
    }
    const rules = this.activityRulesCache ??= this.list('activityRules')
      .map((record) => this.normalizeActivityRule(record))
      .filter((rule) => rule.active)
      .sort((left, right) => right.priority - left.priority || left.title.localeCompare(right.title))
    const matches = (value: string, pattern: string, match: ActivityRule['match']): boolean => match === 'exact'
      ? value.toLocaleLowerCase() === pattern.toLocaleLowerCase()
      : match === 'contains'
        ? value.toLocaleLowerCase().includes(pattern.toLocaleLowerCase())
        : (() => { try { return new RegExp(pattern, 'i').test(value) } catch { return false } })()
    for (const rule of rules) {
      const values = rule.target === 'app'
        ? [sample.app]
        : rule.target === 'site'
          ? [siteHost, sample.url ?? ''].filter(Boolean)
          : [sample.windowTitle ?? '']
      const primaryMatched = values.some((value) => matches(value, rule.pattern, rule.match))
      const titleMatched = !rule.titlePattern || matches(sample.windowTitle ?? '', rule.titlePattern, rule.titleMatch ?? 'contains')
      if (primaryMatched && titleMatched) return { rule, labelId: rule.labelId, focusClass: rule.focusClass }
    }
    return { focusClass: 'uncategorized' }
  }

  private normalizeRecentActivity(record: EntityRecord): RecentActivityItem {
    return {
      id: record.id,
      app: String(record.app ?? ''),
      siteHost: record.siteHost ? String(record.siteHost) : undefined,
      url: record.url ? String(record.url) : undefined,
      windowTitle: record.windowTitle ? String(record.windowTitle) : undefined,
      labelId: record.labelId ? String(record.labelId) : undefined,
      ruleId: record.ruleId ? String(record.ruleId) : undefined,
      focusClass: ['focus', 'neutral', 'distracting'].includes(String(record.focusClass)) ? record.focusClass as TimeFocusClass : 'uncategorized',
      firstSeenAt: String(record.firstSeenAt ?? record.createdAt),
      lastSeenAt: String(record.lastSeenAt ?? record.updatedAt)
    }
  }

  private recordRecentActivity(sample: ActivitySample, classified: { rule?: ActivityRule; labelId?: string; focusClass: TimeFocusClass | 'uncategorized' }, settings: TimeTrackingSettings, capturedAt: Date): void {
    let siteHost = sample.siteHost?.trim() || undefined
    if (!siteHost && sample.url) {
      try { siteHost = new URL(sample.url).hostname } catch { siteHost = undefined }
    }
    const url = settings.persistFullUrls && sample.url ? sample.url : undefined
    const windowTitle = settings.persistWindowTitles && sample.windowTitle ? sample.windowTitle : undefined
    const identity = [sample.app.trim().toLocaleLowerCase(), String(siteHost ?? '').toLocaleLowerCase(), String(url ?? ''), String(windowTitle ?? '')].join('\u0000')
    const id = `activity_review_${createHash('sha256').update(identity).digest('hex').slice(0, 24)}`
    const existing = this.get('activityReviewItems', id)
    const existingLastSeenAt = Date.parse(String(existing?.lastSeenAt ?? existing?.updatedAt ?? ''))
    if (existing && Number.isFinite(existingLastSeenAt) && capturedAt.getTime() - existingLastSeenAt < ACTIVITY_PERSIST_INTERVAL_MS) return
    const values = {
      app: sample.app.trim(),
      siteHost: siteHost ?? null,
      ...(url ? { url } : {}),
      ...(windowTitle ? { windowTitle } : {}),
      labelId: classified.labelId ?? null,
      ruleId: classified.rule?.id ?? null,
      focusClass: classified.focusClass,
      firstSeenAt: String(existing?.firstSeenAt ?? capturedAt.toISOString()),
      lastSeenAt: capturedAt.toISOString()
    }
    if (existing) this.quietUpdate('activityReviewItems', id, values, capturedAt.toISOString())
    else this.upsert('activityReviewItems', { id, ...values })
    if (!existing) for (const stale of this.list('activityReviewItems').slice(500)) this.remove('activityReviewItems', stale.id)
  }

  private automaticTrackingStatus(): AutomaticTrackingStatus {
    const settings = this.getTimeTrackingSettings()
    const active = this.activeFocusSession()
    if (active?.status === 'running') {
      return {
        state: active.automatic === true ? 'auto_tracking' : 'manual',
        detectionSeconds: 0,
        thresholdSeconds: settings.autoStartThresholdSeconds
      }
    }
    if (settings.trackingPaused || !settings.watcherEnabled || !settings.automaticTrackingEnabled) {
      return { state: 'paused', detectionSeconds: 0, thresholdSeconds: settings.autoStartThresholdSeconds }
    }
    if (this.automaticCandidate) {
      return {
        state: 'detecting',
        detectionSeconds: Math.max(0, Math.floor((this.automaticCandidate.lastSeenAt - this.automaticCandidate.startedAt) / 1000)),
        thresholdSeconds: settings.autoStartThresholdSeconds,
        candidateLabelId: this.automaticCandidate.labelId
      }
    }
    return { state: 'waiting', detectionSeconds: 0, thresholdSeconds: settings.autoStartThresholdSeconds }
  }

  private startAutomaticFocusSession(labelId: string, startedAt: Date, observedAt: Date): EntityRecord {
    const label = this.getWorkspaceRecord('db_time_labels', labelId)
    if (!label) throw new Error('Automatic tracking label not found.')
    const settings = this.getTimeTrackingSettings()
    const session = this.upsert('focusSessions', {
      id: randomUUID(),
      date: localDateKey(startedAt),
      taskId: null,
      taskTitle: String(label.title ?? 'Automatic work'),
      title: String(label.title ?? 'Automatic work'),
      description: 'Automatically detected focused work.',
      labelId,
      labelSource: 'rule',
      labelLocked: false,
      plannedSessionId: null,
      mode: 'focus',
      areaId: DEFAULT_AREA_ID,
      timerStyle: settings.automaticCountdownEnabled ? 'countdown' : null,
      status: 'running',
      automatic: true,
      godMode: false,
      accountingSuspended: false,
      sessionStartedAt: startedAt.toISOString(),
      startedAt: observedAt.toISOString(),
      elapsedSeconds: 0,
      checkpointAt: observedAt.toISOString(),
      targetMinutes: settings.automaticCountdownEnabled ? settings.automaticCountdownMinutes : 0,
      metricIds: []
    })
    this.openFocusSegment(session.id, startedAt)
    return session
  }

  private resetDistractionCandidate(clearPending = false): void {
    this.distractionCandidate = undefined
    if (clearPending) this.pendingDistractionAlert = undefined
  }

  private trackDistractionCandidate(session: EntityRecord, sample: ActivitySample, labelId: string | undefined, capturedAt: Date, settings: TimeTrackingSettings): void {
    if (settings.distractionBlockerMode === 'off' || !labelId || !settings.distractionLabelIds.includes(labelId)) {
      this.resetDistractionCandidate(true)
      return
    }
    if (!this.distractionCandidate || this.distractionCandidate.labelId !== labelId) {
      this.distractionCandidate = { labelId, startedAt: capturedAt.getTime(), alerted: false }
    }
    const durationSeconds = Math.max(0, Math.floor((capturedAt.getTime() - this.distractionCandidate.startedAt) / 1000))
    if (this.distractionCandidate.alerted || durationSeconds < settings.distractionThresholdSeconds) return
    const label = this.getWorkspaceRecord('db_time_labels', labelId)
    let siteHost = sample.siteHost?.trim() || undefined
    if (!siteHost && sample.url) {
      try { siteHost = new URL(sample.url).hostname } catch { siteHost = undefined }
    }
    this.pendingDistractionAlert = {
      sessionId: session.id,
      labelId,
      labelTitle: String(label?.title ?? 'Distracting activity'),
      app: sample.app,
      processId: sample.processId,
      siteHost,
      url: sample.url,
      durationSeconds,
      detectedAt: capturedAt.toISOString(),
      mode: settings.distractionBlockerMode
    }
    this.distractionCandidate.alerted = true
  }

  consumeDistractionAlert(): DistractionAlert | null {
    const alert = this.pendingDistractionAlert ?? null
    this.pendingDistractionAlert = undefined
    return alert
  }

  private trackGodModeBlock(session: EntityRecord | undefined, sample: ActivitySample, labelId: string | undefined, capturedAt: Date, settings: TimeTrackingSettings): void {
    const universal = this.getUniversalGodMode()
    const sessionMode = session?.godMode === true
    const snapshot = universal.active
      ? universal.nonFocusLabelIds
      : sessionMode && Array.isArray(session?.godModeNonFocusLabelIds)
        ? session.godModeNonFocusLabelIds.map(String)
        : settings.nonFocusLabelIds
    const shouldBlock = (universal.active || sessionMode) && Boolean(labelId && snapshot.includes(labelId))
    if (!shouldBlock || !labelId) {
      this.godModeBlockedLabelId = undefined
      this.pendingGodModeBlock = undefined
      return
    }
    if (this.godModeBlockedLabelId === labelId) return
    const label = this.getWorkspaceRecord('db_time_labels', labelId)
    let siteHost = sample.siteHost?.trim() || undefined
    if (!siteHost && sample.url) {
      try { siteHost = new URL(sample.url).hostname } catch { siteHost = undefined }
    }
    this.godModeBlockedLabelId = labelId
    this.pendingGodModeBlock = {
      sessionId: universal.active ? UNIVERSAL_GOD_MODE_SESSION_ID : String(session?.id ?? ''),
      scope: universal.active ? 'universal' : 'session',
      labelId,
      labelTitle: String(label?.title ?? 'Blocked category'),
      app: sample.app,
      processId: sample.processId,
      siteHost,
      url: sample.url,
      detectedAt: capturedAt.toISOString()
    }
  }

  consumeGodModeBlock(): GodModeBlockSignal | null {
    const signal = this.pendingGodModeBlock ?? null
    this.pendingGodModeBlock = undefined
    return signal
  }

  resetGodModeBlockLatch(): void {
    this.godModeBlockedLabelId = undefined
    this.pendingGodModeBlock = undefined
  }

  ingestActivitySample(sample: ActivitySample): ActivityEvidence | null {
    const capturedAt = new Date(sample.capturedAt)
    if (!Number.isFinite(capturedAt.getTime())) throw new Error('Activity samples require a valid capturedAt timestamp.')
    const settings = this.getTimeTrackingSettings()
    if (sample.idle || !sample.app.trim()) {
      this.lastActivitySampleAt = undefined
      this.automaticCandidate = undefined
      this.automaticNonFocusSince = undefined
      this.resetDistractionCandidate(true)
      this.godModeBlockedLabelId = undefined
      this.pendingGodModeBlock = undefined
      this.closeActivityTracking('idle', capturedAt)
      return null
    }
    const universalGodMode = this.getUniversalGodMode()
    const enforcementOnly = settings.trackingPaused && universalGodMode.active
    if (!settings.watcherEnabled || (settings.trackingPaused && !enforcementOnly)) {
      this.lastActivitySampleAt = undefined
      this.automaticCandidate = undefined
      this.resetDistractionCandidate(true)
      return null
    }
    const capturedAtMs = capturedAt.getTime()
    const previousSampleAt = this.lastActivitySampleAt
    if (previousSampleAt !== undefined && capturedAtMs < previousSampleAt) return null
    if (previousSampleAt !== undefined && capturedAtMs - previousSampleAt > ACTIVITY_SAMPLE_FRESHNESS_MS) {
      this.automaticCandidate = undefined
      this.automaticNonFocusSince = undefined
      this.resetDistractionCandidate(true)
      const staleSession = this.activeFocusSession()
      if (staleSession?.status === 'running' && staleSession.automatic === true) {
        this.stopFocusSession(false, new Date(previousSampleAt))
      } else if (staleSession?.status === 'running' && staleSession.godMode === true && staleSession.accountingSuspended !== true) {
        this.suspendFocusAccounting('activity_heartbeat_gap', 0, new Date(previousSampleAt))
      } else {
        this.closeActivityTracking('activity_heartbeat_gap', new Date(previousSampleAt))
      }
    }
    this.lastActivitySampleAt = capturedAtMs
    const classified = this.classifyActivity(sample)
    let session = this.activeFocusSession()
    this.trackGodModeBlock(session, sample, classified.labelId, capturedAt, settings)
    if (enforcementOnly) {
      this.automaticCandidate = undefined
      this.automaticNonFocusSince = undefined
      this.resetDistractionCandidate(true)
      this.closeActivityTracking('tracking_paused', capturedAt)
      return null
    }
    this.recordRecentActivity(sample, classified, settings, capturedAt)
    const label = classified.labelId ? this.getWorkspaceRecord('db_time_labels', classified.labelId) : undefined
    const labelIsNeutral = String(label?.focusClass ?? '') === 'neutral'
    const labelIsNonFocus = Boolean(classified.labelId && (settings.nonFocusLabelIds.includes(classified.labelId) || settings.distractionLabelIds.includes(classified.labelId)))
    const sampleQualifiesForWork = Boolean(classified.rule?.active && classified.labelId && label && !labelIsNeutral && !labelIsNonFocus)
    let automaticSegmentStart: number | undefined
    if (!session && !settings.trackingPaused && settings.automaticTrackingEnabled) {
      if (sampleQualifiesForWork && classified.labelId) {
        if (!this.automaticCandidate) {
          this.automaticCandidate = { labelId: classified.labelId, startedAt: capturedAt.getTime(), lastSeenAt: capturedAt.getTime(), sample }
        } else {
          // Automatic detection measures one continuous cluster of categorized
          // focus activity. Switching from Code to Docs, or between two work
          // tabs, must not restart the countdown just because the label changed.
          this.automaticCandidate.labelId = classified.labelId
          this.automaticCandidate.lastSeenAt = capturedAt.getTime()
          this.automaticCandidate.sample = sample
        }
        if (capturedAt.getTime() - this.automaticCandidate.startedAt >= settings.autoStartThresholdSeconds * 1000) {
          automaticSegmentStart = this.automaticCandidate.startedAt
          session = this.startAutomaticFocusSession(classified.labelId, new Date(automaticSegmentStart), capturedAt)
          this.automaticCandidate = undefined
        }
      } else if (
        !this.automaticCandidate
        || classified.labelId
        || capturedAt.getTime() - this.automaticCandidate.lastSeenAt > AUTOMATIC_CANDIDATE_TRANSITION_GRACE_MS
      ) {
        this.automaticCandidate = undefined
      }
    } else if (session?.status !== 'running') {
      this.automaticCandidate = undefined
    }
    if (!session || session.status !== 'running') {
      this.closeActivityTracking('not_focusing', capturedAt)
      return null
    }
    session = this.resumeSuspendedFocusAccounting(session, capturedAt)
    let siteHost = sample.siteHost?.trim() || undefined
    if (!siteHost && sample.url) {
      try { siteHost = new URL(sample.url).hostname } catch { siteHost = undefined }
    }
    const windowTitle = settings.persistWindowTitles && sample.windowTitle ? sample.windowTitle : undefined
    const url = settings.persistFullUrls && sample.url ? sample.url : undefined
    // This table can contain years of evidence. Query its single open row
    // instead of parsing the entire history on every foreground sample.
    const current = this.openActivitySegmentForSession(session.id)
    const stateMatches = current &&
      String(current.app ?? '').toLocaleLowerCase() === sample.app.toLocaleLowerCase() &&
      String(current.siteHost ?? '').toLocaleLowerCase() === String(siteHost ?? '').toLocaleLowerCase() &&
      String(current.url ?? '') === String(url ?? '') &&
      String(current.windowTitle ?? '') === String(windowTitle ?? '') &&
      String(current.labelId ?? '') === String(classified.labelId ?? '') &&
      String(current.ruleId ?? '') === String(classified.rule?.id ?? '') &&
      String(current.focusClass ?? '') === classified.focusClass
    let segment: EntityRecord
    if (stateMatches && current) {
      const persistedAt = Date.parse(String(current.lastSeenAt ?? current.updatedAt ?? ''))
      segment = !Number.isFinite(persistedAt) || capturedAt.getTime() - persistedAt >= ACTIVITY_PERSIST_INTERVAL_MS
        ? this.quietUpdate('activitySegments', current.id, { lastSeenAt: capturedAt.toISOString() }, capturedAt.toISOString()) ?? current
        : current
    } else {
      if (current) this.closeActivityTracking('changed', capturedAt)
      segment = this.upsert('activitySegments', {
        id: randomUUID(),
        sessionId: session.id,
        startedAt: new Date(automaticSegmentStart ?? capturedAt.getTime()).toISOString(),
        lastSeenAt: capturedAt.toISOString(),
        endedAt: null,
        app: sample.app.trim(),
        siteHost: siteHost ?? null,
        ...(url ? { url } : {}),
        ...(windowTitle ? { windowTitle } : {}),
        labelId: classified.labelId ?? null,
        ruleId: classified.rule?.id ?? null,
        focusClass: classified.focusClass
      })
    }
    this.trackDistractionCandidate(session, sample, classified.labelId, capturedAt, settings)
    const checkpointAt = Date.parse(String(session.checkpointAt ?? session.updatedAt ?? ''))
    if (!Number.isFinite(checkpointAt) || capturedAt.getTime() - checkpointAt >= ACTIVITY_PERSIST_INTERVAL_MS) {
      this.quietUpdate('focusSessions', session.id, {
        elapsedSeconds: this.focusElapsedSeconds(session, capturedAt.getTime()),
        checkpointAt: capturedAt.toISOString()
      }, capturedAt.toISOString())
    }
    if (session.automatic === true) {
      if (!sampleQualifiesForWork) {
        this.automaticNonFocusSince ??= capturedAt.getTime()
        if (capturedAt.getTime() - this.automaticNonFocusSince >= settings.autoStopGraceSeconds * 1000) {
          this.stopFocusSession(false, capturedAt)
        }
      } else {
        this.automaticNonFocusSince = undefined
      }
    } else {
      this.automaticNonFocusSince = undefined
    }
    return this.normalizeActivityEvidence(segment)
  }

  closeActivityTracking(reason = 'closed', at = new Date()): void {
    for (const segment of this.openActivitySegments()) {
      const start = Date.parse(String(segment.startedAt ?? at.toISOString()))
      const end = Math.max(start, at.getTime())
      this.upsert('activitySegments', {
        ...segment,
        endedAt: new Date(end).toISOString(),
        lastSeenAt: new Date(end).toISOString(),
        closeReason: reason,
        elapsedSeconds: Math.max(0, Math.floor((end - start) / 1000))
      })
    }
  }

  private normalizeActivityEvidence(record: EntityRecord, at = Date.now()): ActivityEvidence {
    const start = Date.parse(String(record.startedAt ?? ''))
    const explicitEnd = Date.parse(String(record.endedAt ?? record.lastSeenAt ?? ''))
    const end = Number.isFinite(explicitEnd) ? explicitEnd : at
    return {
      id: record.id,
      sessionId: String(record.sessionId ?? ''),
      startedAt: new Date(start).toISOString(),
      endedAt: record.endedAt ? new Date(end).toISOString() : undefined,
      app: String(record.app ?? ''),
      siteHost: record.siteHost ? String(record.siteHost) : undefined,
      url: record.url ? String(record.url) : undefined,
      windowTitle: record.windowTitle ? String(record.windowTitle) : undefined,
      labelId: record.labelId ? String(record.labelId) : undefined,
      ruleId: record.ruleId ? String(record.ruleId) : undefined,
      focusClass: ['focus', 'neutral', 'distracting'].includes(String(record.focusClass)) ? record.focusClass as TimeFocusClass : 'uncategorized',
      elapsedSeconds: Math.max(0, Math.floor((end - start) / 1000))
    }
  }

  private dominantActivityLabel(sessionId: string): string | undefined {
    const seconds = new Map<string, number>()
    for (const record of this.list('activitySegments').filter((segment) => segment.sessionId === sessionId && segment.labelId)) {
      const evidence = this.normalizeActivityEvidence(record)
      const labelId = String(record.labelId)
      seconds.set(labelId, (seconds.get(labelId) ?? 0) + evidence.elapsedSeconds)
    }
    return [...seconds.entries()].sort((left, right) => right[1] - left[1])[0]?.[0]
  }

  private normalizeTimeEntry(session: EntityRecord, range?: TimeTrackingRange): TimeEntry {
    const segments = this.focusSessionSegments(session)
    const checkpoint = Date.parse(String(session.checkpointAt ?? ''))
    const effectiveAt = Math.max(Date.now(), Number.isFinite(checkpoint) ? checkpoint : Date.now())
    const elapsedSeconds = range
      ? segments.reduce((sum, segment) => sum + this.overlapSeconds(segment.startedAt, segment.endedAt, range, effectiveAt), 0)
      : segments.reduce((sum, segment) => sum + segment.elapsedSeconds, 0)
    const first = segments[0]
    const last = segments[segments.length - 1]
    const area = this.areaRecord(session.areaId)
    const isWorkArea = area.id === DEFAULT_AREA_ID
    const rawKind = String(area.kind ?? 'custom')
    const areaKind: AreaKind = ['work', 'fitness', 'hobby', 'custom'].includes(rawKind) ? rawKind as AreaKind : 'custom'
    const source = isWorkArea && ['manual', 'plan', 'task', 'rule', 'default'].includes(String(session.labelSource))
      ? session.labelSource as TimeLabelSource
      : 'default'
    return {
      id: session.id,
      date: String(session.date ?? (first ? localDateKey(new Date(first.startedAt)) : localDateKey())),
      title: isWorkArea
        ? String(session.title ?? session.taskTitle ?? 'Focus session')
        : String(area.title ?? area.name ?? 'Area'),
      description: session.description ? String(session.description) : undefined,
      areaId: area.id,
      areaTitle: String(area.title ?? area.name ?? 'Area'),
      areaColor: String(area.color ?? '#8b7cf6'),
      areaKind,
      labelId: isWorkArea && session.labelId ? String(session.labelId) : undefined,
      labelSource: source,
      labelLocked: isWorkArea ? session.labelLocked === true : true,
      taskId: session.taskId ? String(session.taskId) : undefined,
      plannedSessionId: session.plannedSessionId ? String(session.plannedSessionId) : undefined,
      mode: session.mode === 'production' ? 'production' : 'focus',
      status: String(session.status ?? 'stopped'),
      startedAt: first?.startedAt ?? (session.sessionStartedAt ? String(session.sessionStartedAt) : undefined),
      endedAt: last?.endedAt ?? (session.endedAt ? String(session.endedAt) : undefined),
      elapsedSeconds,
      manual: session.manual === true,
      automatic: session.automatic === true,
      godMode: session.godMode === true
    }
  }

  saveManualTimeEntry(input: TimeEntryInput): TimeEntry {
    const start = new Date(input.startedAt)
    const end = new Date(input.endedAt)
    const title = input.title.trim()
    if (!title) throw new Error('A time entry title is required.')
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start) throw new Error('A time entry must end after it starts.')
    if (input.labelId && !this.getWorkspaceRecord('db_time_labels', input.labelId)) throw new Error('Time label not found.')
    if (input.taskId && !this.getWorkspaceRecord('db_tasks', input.taskId)) throw new Error('Task not found.')
    if (input.plannedSessionId && !this.getWorkspaceRecord('db_time_sessions', input.plannedSessionId)) throw new Error('Planned session not found.')
    const id = input.id ?? randomUUID()
    const existing = this.get('focusSessions', id)
    if (existing && existing.manual !== true) throw new Error('Only manual time entries can be edited here.')
    const oldDates = existing ? this.focusSessionDates(existing) : []
    for (const segment of this.list('focusSegments').filter((candidate) => candidate.sessionId === id)) this.remove('focusSegments', segment.id)
    const elapsedSeconds = Math.max(1, Math.floor((end.getTime() - start.getTime()) / 1000))
    const session = this.upsert('focusSessions', {
      ...(existing ?? {}),
      id,
      date: localDateKey(start),
      title,
      taskTitle: title,
      description: input.description?.trim() ?? '',
      labelId: input.labelId ?? null,
      labelSource: 'manual',
      labelLocked: true,
      taskId: input.taskId ?? null,
      plannedSessionId: input.plannedSessionId ?? null,
      mode: input.mode ?? 'focus',
      status: 'completed',
      manual: true,
      automatic: false,
      godMode: false,
      sessionStartedAt: start.toISOString(),
      startedAt: null,
      endedAt: end.toISOString(),
      elapsedSeconds,
      targetMinutes: Math.round(elapsedSeconds / 60)
    })
    this.upsert('focusSegments', {
      id: `manual:${id}`,
      sessionId: id,
      startedAt: start.toISOString(),
      endedAt: end.toISOString(),
      elapsedSeconds
    })
    for (const date of oldDates) this.syncFocusedWork(date)
    this.syncFocusedWorkForSession(session, end.getTime())
    return this.normalizeTimeEntry(session)
  }

  updateTimeEntry(input: TimeEntryUpdateInput): TimeEntry {
    const session = this.get('focusSessions', input.id)
    if (!session) throw new Error('Time entry not found.')
    if (['running', 'paused'].includes(String(session.status))) throw new Error('Stop the active focus session before correcting its time.')
    const area = this.areaRecord(session.areaId)
    const isWorkArea = area.id === DEFAULT_AREA_ID
    if (!isWorkArea && input.labelId) throw new Error(`${String(area.title ?? 'Area')} entries do not use Work labels.`)
    if (isWorkArea && input.labelId && !this.getWorkspaceRecord('db_time_labels', input.labelId)) throw new Error('Time label not found.')

    const oldDates = this.focusSessionDates(session)
    const current = this.normalizeTimeEntry(session)
    const start = new Date(input.startedAt ?? current.startedAt ?? '')
    const end = new Date(input.endedAt ?? current.endedAt ?? '')
    const changesTime = input.startedAt !== undefined || input.endedAt !== undefined
    if (changesTime && (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start)) {
      throw new Error('A corrected time entry must end after it starts.')
    }

    if (changesTime) {
      const physical = this.list('focusSegments')
        .filter((candidate) => candidate.sessionId === input.id)
        .sort((left, right) => String(left.startedAt ?? '').localeCompare(String(right.startedAt ?? '')))
      if (!physical.length) {
        this.upsert('focusSegments', {
          id: `corrected:${input.id}`,
          sessionId: input.id,
          startedAt: start.toISOString(),
          endedAt: end.toISOString(),
          elapsedSeconds: Math.max(1, Math.floor((end.getTime() - start.getTime()) / 1000))
        })
      } else {
        const firstStart = Date.parse(String(physical[0]?.startedAt ?? current.startedAt ?? ''))
        const delta = start.getTime() - firstStart
        const shifted = physical.map((segment) => {
          const segmentStart = Date.parse(String(segment.startedAt ?? '')) + delta
          const parsedEnd = Date.parse(String(segment.endedAt ?? ''))
          const segmentEnd = (Number.isFinite(parsedEnd) ? parsedEnd : Date.parse(String(current.endedAt ?? ''))) + delta
          return { segment, start: segmentStart, end: segmentEnd }
        })
        const lastIndex = shifted.length - 1
        if (shifted.some((segment, index) => segment.start >= end.getTime() || index < lastIndex && segment.end > end.getTime())) {
          throw new Error('This entry contains paused focus segments. Its end cannot move before those recorded segments.')
        }
        for (const [index, item] of shifted.entries()) {
          const segmentEnd = index === lastIndex ? end.getTime() : item.end
          if (segmentEnd <= item.start) throw new Error('A corrected focus segment must have a positive duration.')
          this.upsert('focusSegments', {
            ...item.segment,
            startedAt: new Date(item.start).toISOString(),
            endedAt: new Date(segmentEnd).toISOString(),
            elapsedSeconds: Math.max(1, Math.floor((segmentEnd - item.start) / 1000))
          })
        }
      }
    }

    const hasLabelPatch = Object.prototype.hasOwnProperty.call(input, 'labelId')
    const correctedElapsedSeconds = changesTime
      ? this.list('focusSegments')
        .filter((candidate) => candidate.sessionId === input.id)
        .reduce((sum, segment) => {
          const bounds = this.segmentBounds(segment)
          return sum + (bounds ? Math.max(0, Math.floor((bounds.end - bounds.start) / 1000)) : 0)
        }, 0)
      : Number(session.elapsedSeconds ?? 0)
    const updatedSession = this.upsert('focusSessions', {
      ...session,
      ...(hasLabelPatch
        ? isWorkArea
          ? { labelId: input.labelId ?? null, labelSource: 'manual', labelLocked: true }
          : { labelId: null, labelSource: 'default', labelLocked: true }
        : {}),
      ...(changesTime ? {
        date: localDateKey(start),
        sessionStartedAt: start.toISOString(),
        endedAt: end.toISOString(),
        checkpointAt: end.toISOString(),
        elapsedSeconds: correctedElapsedSeconds
      } : {})
    })
    for (const date of new Set([...oldDates, ...this.focusSessionDates(updatedSession)])) this.syncFocusedWork(date)
    return this.normalizeTimeEntry(updatedSession)
  }

  getTimeEntryActivity(id: string): ActivityEvidence[] {
    if (!this.get('focusSessions', id)) return []
    return this.list('activitySegments')
      .filter((candidate) => candidate.sessionId === id)
      .map((record) => this.normalizeActivityEvidence(record))
      .sort((left, right) => left.startedAt.localeCompare(right.startedAt))
  }

  deleteTimeEntry(id: string, manualOnly = false): void {
    const session = this.get('focusSessions', id)
    if (!session) return
    if (manualOnly && session.manual !== true) throw new Error('Only manual time entries can be deleted here.')
    if (['running', 'paused'].includes(String(session.status))) throw new Error('Stop the active focus session before deleting it.')
    const dates = this.focusSessionDates(session)
    for (const segment of this.list('focusSegments').filter((candidate) => candidate.sessionId === id)) this.remove('focusSegments', segment.id)
    for (const segment of this.list('activitySegments').filter((candidate) => candidate.sessionId === id)) this.remove('activitySegments', segment.id)
    this.remove('focusSessions', id)
    for (const date of dates) this.syncFocusedWork(date)
  }

  deleteManualTimeEntry(id: string): void {
    this.deleteTimeEntry(id, true)
  }

  private activityEvidenceForRange(range: TimeTrackingRange): ActivityEvidence[] {
    return this.list('activitySegments')
      .map((record) => {
        const evidence = this.normalizeActivityEvidence(record)
        const effectiveEnd = String(record.endedAt ?? record.lastSeenAt ?? evidence.startedAt)
        return { ...evidence, elapsedSeconds: this.overlapSeconds(evidence.startedAt, effectiveEnd, range) }
      })
      .filter((evidence) => evidence.elapsedSeconds > 0)
      .sort((left, right) => right.startedAt.localeCompare(left.startedAt))
  }

  private focusEvidenceForRange(range: TimeTrackingRange, includedSessionIds?: Set<string>): FocusEvidenceSummary {
    const settings = this.getTimeTrackingSettings()
    let focusSeconds = 0
    let neutralSeconds = 0
    let nonFocusSeconds = 0
    let distractingSeconds = 0
    let uncategorizedSeconds = 0
    const classify = (labelId: string | undefined, seconds: number): void => {
      if (!labelId) {
        uncategorizedSeconds += seconds
        return
      }
      const label = this.getWorkspaceRecord('db_time_labels', labelId)
      if (!label) {
        uncategorizedSeconds += seconds
      } else if (settings.distractionLabelIds.includes(labelId)) {
        distractingSeconds += seconds
      } else if (settings.nonFocusLabelIds.includes(labelId)) {
        nonFocusSeconds += seconds
      } else if (String(label.focusClass) === 'neutral') {
        neutralSeconds += seconds
      } else {
        focusSeconds += seconds
      }
    }
    // A manually created time entry is an explicit correction by the user for
    // time the watcher could not observe. Its chosen label is authoritative for
    // the whole entry. All other sessions remain grounded in foreground evidence.
    const manualSessions = this.list('focusSessions').filter((session) => session.manual === true && (!includedSessionIds || includedSessionIds.has(session.id)))
    const manualSessionIds = new Set(manualSessions.map((session) => session.id))
    for (const session of manualSessions) {
      const seconds = this.focusSessionOverlapSeconds(session, range)
      if (seconds > 0) classify(session.labelId ? String(session.labelId) : undefined, seconds)
    }
    for (const item of this.activityEvidenceForRange(range)) {
      if (includedSessionIds && !includedSessionIds.has(item.sessionId)) continue
      if (manualSessionIds.has(item.sessionId)) continue
      if (!item.labelId) {
        uncategorizedSeconds += item.elapsedSeconds
        continue
      }
      classify(item.labelId, item.elapsedSeconds)
    }
    const observedSeconds = focusSeconds + neutralSeconds + nonFocusSeconds + distractingSeconds + uncategorizedSeconds
    const scoredSeconds = focusSeconds + nonFocusSeconds + distractingSeconds
    return {
      observedSeconds,
      scoredSeconds,
      focusSeconds,
      neutralSeconds,
      nonFocusSeconds,
      distractingSeconds,
      uncategorizedSeconds,
      focusPercent: scoredSeconds ? Math.round(focusSeconds / scoredSeconds * 1000) / 10 : 0
    }
  }

  private resistanceRecords(): EntityRecord[] {
    const records = new Map<string, EntityRecord>()
    const workspaceRecordIds = new Set(
      this.listWorkspaceRecordWrappers('db_resistance').map((record) => String(record.recordId))
    )
    // The workspace database is authoritative. Legacy rows remain a fallback for
    // installs that have not completed the additive resistance migration yet.
    // An archived workspace wrapper still claims its ID; otherwise its mirrored
    // legacy row would silently resurrect the deleted encounter in analytics.
    for (const record of this.listWorkspaceRecords('db_resistance')) records.set(record.id, record)
    for (const record of this.list('resistanceLogs')) {
      if (!workspaceRecordIds.has(record.id) && record.archived !== true && record.active !== false) records.set(record.id, record)
    }
    return [...records.values()]
  }

  private resistanceTimestamp(record: EntityRecord): number | undefined {
    for (const candidate of [record.defeatedAt, record.resolvedAt, record.failedAt, record.createdAt, record.updatedAt]) {
      const raw = candidate && typeof candidate === 'object'
        ? (candidate as Record<string, unknown>).start ?? (candidate as Record<string, unknown>).startAt
        : candidate
      const timestamp = Date.parse(String(raw ?? ''))
      if (Number.isFinite(timestamp)) return timestamp
    }
    return undefined
  }

  private resistanceDate(record: EntityRecord, timeZone: string): string | undefined {
    const explicit = /^(\d{4}-\d{2}-\d{2})/.exec(String(record.date ?? ''))?.[1]
    if (explicit) return explicit
    const timestamp = this.resistanceTimestamp(record)
    if (timestamp === undefined) return undefined
    try {
      const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit'
      }).formatToParts(new Date(timestamp))
      const values = Object.fromEntries(parts.map((part) => [part.type, part.value]))
      return `${values.year}-${values.month}-${values.day}`
    } catch {
      return localDateKey(new Date(timestamp))
    }
  }

  private resistanceWasOvercome(record: EntityRecord): boolean {
    return record.defeated === true
      || record.resolved === true
      || String(record.defeated).toLowerCase() === 'true'
      || String(record.resolved).toLowerCase() === 'true'
      || ['resolved', 'defeated', 'overcame', 'overcome'].includes(String(record.status ?? '').toLowerCase())
  }

  private resistanceWasFailed(record: EntityRecord): boolean {
    return record.failed === true
      || String(record.failed).toLowerCase() === 'true'
      || String(record.status ?? '').toLowerCase() === 'failed'
  }

  getResistanceAnalytics(date = localDateKey(), at = new Date()): HudResistanceAnalytics {
    const timeZone = this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const records = this.resistanceRecords()
    const week = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const month = date.slice(0, 7)
    const isToday = (record: EntityRecord): boolean => this.resistanceDate(record, timeZone) === date
    const isThisWeek = (record: EntityRecord): boolean => {
      const recordDate = this.resistanceDate(record, timeZone)
      return Boolean(recordDate && recordDate >= week.startDate && recordDate <= week.endDate)
    }
    const isThisMonth = (record: EntityRecord): boolean => this.resistanceDate(record, timeZone)?.startsWith(month) === true
    const overcame = records.filter((record) => this.resistanceWasOvercome(record))
    const failed = records.filter((record) => this.resistanceWasFailed(record))
    const sessions = new Map(this.list('focusSessions').map((session) => [session.id, session]))
    const atMs = at.getTime()
    const continuationSamples: number[] = []
    for (const record of overcame) {
      const defeatedAt = this.resistanceTimestamp(record)
      const session = record.focusSessionId ? sessions.get(String(record.focusSessionId)) : undefined
      if (defeatedAt === undefined || defeatedAt > atMs || !session) continue
      const seconds = this.focusSessionSegments(session, atMs).reduce((total, segment) => {
        const segmentStart = Date.parse(segment.startedAt)
        const segmentEnd = segment.endedAt ? Date.parse(segment.endedAt) : atMs
        if (!Number.isFinite(segmentStart) || !Number.isFinite(segmentEnd)) return total
        return total + Math.max(0, Math.floor((Math.min(segmentEnd, atMs) - Math.max(segmentStart, defeatedAt)) / 1000))
      }, 0)
      continuationSamples.push(seconds)
    }
    const overcameTotal = overcame.length
    return {
      loggedToday: records.filter(isToday).length,
      loggedWeek: records.filter(isThisWeek).length,
      loggedMonth: records.filter(isThisMonth).length,
      loggedTotal: records.length,
      overcameToday: overcame.filter(isToday).length,
      overcameWeek: overcame.filter(isThisWeek).length,
      overcameMonth: overcame.filter(isThisMonth).length,
      overcameTotal,
      failedToday: failed.filter(isToday).length,
      failedWeek: failed.filter(isThisWeek).length,
      failedMonth: failed.filter(isThisMonth).length,
      failedTotal: failed.length,
      overcomeRate: records.length ? Math.round(overcameTotal / records.length * 1000) / 10 : 0,
      averageWorkAfterResistanceSeconds: continuationSamples.length
        ? Math.round(continuationSamples.reduce((sum, seconds) => sum + seconds, 0) / continuationSamples.length)
        : 0,
      workAfterResistanceSamples: continuationSamples.length
    }
  }

  getTimeTrackingReport(input: TimeTrackingRange): TimeTrackingReport {
    const range = this.normalizeTimeRange(input)
    // The Time Tracking report and every "Work today" consumer are strictly
    // Work Area totals. Fitness, Hobby, and custom timers remain visible as
    // entries, but never inflate Work hours or Work focus evidence.
    const sessions = this.list('focusSessions').filter((session) => this.areaRecord(session.areaId).id === DEFAULT_AREA_ID)
    const workSessionIds = new Set(sessions.map((session) => session.id))
    const totalSeconds = sessions.reduce((sum, session) => sum + this.focusSessionOverlapSeconds(session, range), 0)
    const labels = new Map(this.listWorkspaceRecords('db_time_labels').map((record) => {
      const label = this.normalizeTimeLabel(record)
      return [label.id, label]
    }))
    const labelSeconds = new Map<string, number>()
    for (const session of sessions) {
      const seconds = this.focusSessionOverlapSeconds(session, range)
      if (!seconds) continue
      const labelId = session.labelId ? String(session.labelId) : ''
      labelSeconds.set(labelId, (labelSeconds.get(labelId) ?? 0) + seconds)
    }
    const byLabel: TimeTrackingByLabel[] = [...labelSeconds.entries()]
      .map(([labelId, seconds]) => {
        const label = labels.get(labelId)
        return {
          labelId: labelId || undefined,
          labelTitle: label?.title ?? 'Unlabeled',
          color: label?.color ?? '#5e6675',
          totalSeconds: seconds,
          percent: totalSeconds ? Math.round(seconds / totalSeconds * 1000) / 10 : 0
        }
      })
      .sort((left, right) => right.totalSeconds - left.totalSeconds)
    const dailyTotals: TimeTrackingDailyTotal[] = []
    let cursor = new Date(range.start)
    cursor = new Date(`${localDateKey(cursor)}T00:00:00`)
    while (cursor.getTime() < Date.parse(range.end)) {
      const date = localDateKey(cursor)
      const day = this.timeRangeForDate(date)
      const clipped: TimeTrackingRange = {
        start: new Date(Math.max(Date.parse(day.start), Date.parse(range.start))).toISOString(),
        end: new Date(Math.min(Date.parse(day.end), Date.parse(range.end))).toISOString()
      }
      const dayTotal = sessions.reduce((sum, session) => sum + this.focusSessionOverlapSeconds(session, clipped), 0)
      const focusEvidence = this.focusEvidenceForRange(clipped, workSessionIds)
      dailyTotals.push({ date, totalSeconds: dayTotal, focusSeconds: focusEvidence.focusSeconds, scoredSeconds: focusEvidence.scoredSeconds, focusPercent: focusEvidence.focusPercent })
      cursor.setDate(cursor.getDate() + 1)
    }
    return { range, totalSeconds, dailyTotals, byLabel, focusEvidence: this.focusEvidenceForRange(range, workSessionIds) }
  }

  getTimeTrackingDashboard(input?: string | TimeTrackingRange): TimeTrackingDashboard {
    if (input === undefined) this.syncFocusedWork(localDateKey())
    else if (typeof input === 'string') {
      const date = dateValueKey(input)
      if (date) this.syncFocusedWork(date)
    }
    const range = this.normalizeTimeRange(input)
    const report = this.getTimeTrackingReport(range)
    const sessions = this.list('focusSessions').filter((session) => this.focusSessionOverlapSeconds(session, range) > 0)
    const entries = sessions.map((session) => this.normalizeTimeEntry(session, range)).sort((left, right) => String(right.startedAt ?? '').localeCompare(String(left.startedAt ?? '')))
    const segments = sessions.flatMap((session) => {
      const checkpoint = Date.parse(String(session.checkpointAt ?? ''))
      const effectiveAt = Math.max(Date.now(), Number.isFinite(checkpoint) ? checkpoint : Date.now())
      return this.focusSessionSegments(session, effectiveAt)
        .map((segment) => ({ ...segment, elapsedSeconds: this.overlapSeconds(segment.startedAt, segment.endedAt, range, effectiveAt) }))
        .filter((segment) => segment.elapsedSeconds > 0)
    })
    const plans = this.listWorkspaceRecords('db_time_sessions')
      .map((record) => this.normalizeTimePlan(record))
      .filter((plan) => Date.parse(plan.scheduledStart) < Date.parse(range.end) && Date.parse(plan.scheduledEnd) > Date.parse(range.start))
      .sort((left, right) => left.scheduledStart.localeCompare(right.scheduledStart))
    const recentActivity = this.list('activityReviewItems').map((record) => this.normalizeRecentActivity(record)).slice(0, 100)
    return {
      ...report,
      date: typeof input === 'string' ? input : localDateKey(new Date(range.start)),
      labels: this.listWorkspaceRecords('db_time_labels').map((record) => this.normalizeTimeLabel(record)).sort((left, right) => left.title.localeCompare(right.title)),
      entries,
      segments,
      plans,
      rules: this.list('activityRules').map((record) => this.normalizeActivityRule(record)).filter((rule) => rule.active).sort((left, right) => right.priority - left.priority),
      recentActivity,
      recentUnclassified: recentActivity.filter((item) => !item.labelId).slice(0, 20),
      trackingStatus: this.automaticTrackingStatus()
    }
  }

  workspaceBundle(): {
    workspace: EntityRecord
    databases: WorkspaceDatabase[]
    views: SavedView[]
    dashboards: Dashboard[]
    pages: WorkspacePage[]
  } {
    const workspaceId = this.getSetting('active_workspace_id') ?? 'workspace_primary'
    const workspace = this.get('workspaces', workspaceId) ?? this.list('workspaces')[0]
    if (!workspace) throw new Error('No workspace is installed.')
    return {
      workspace,
      databases: (this.list('workspaceDatabases') as unknown as WorkspaceDatabase[])
        .filter((item) => item.workspaceId === workspace.id && !item.archived)
        .sort((a, b) => a.sortOrder - b.sortOrder),
      views: (this.list('savedViews') as unknown as SavedView[])
        .filter((item) => item.workspaceId === workspace.id && (item as unknown as EntityRecord).archived !== true && !LEGACY_WORKSPACE_DATABASE_IDS.has(item.databaseId))
        .sort((a, b) => a.sortOrder - b.sortOrder),
      dashboards: (this.list('dashboards') as unknown as Dashboard[])
        .filter((item) => item.workspaceId === workspace.id)
        .map((dashboard) => ({
          ...dashboard,
          widgets: dashboard.widgets.filter((widget) => {
            const databaseId = String(widget.config.databaseId ?? '')
            return !RETIRED_DASHBOARD_WIDGET_TYPES.has(widget.type) && !LEGACY_WORKSPACE_DATABASE_IDS.has(databaseId)
          })
        })),
      pages: (this.list('workspacePages') as unknown as WorkspacePage[])
        .filter((item) => item.workspaceId === workspace.id && !item.archived)
        .sort((a, b) => a.sortOrder - b.sortOrder)
    }
  }

  saveWorkspaceDatabase(database: WorkspaceDatabase): WorkspaceDatabase {
    if (database.id === 'db_time_labels' && this.isGodModeEnforced()) {
      throw new Error('GOD MODE cannot change Time Labels. Stop or complete the session first.')
    }
    const parsed = workspaceDatabaseSchema.parse(database)
    const before = this.get('workspaceDatabases', parsed.id)
    const calculated = new Map(parsed.properties.filter((property) => property.type === 'formula').map((property) => [property.id, property]))
    const dependencies = (node: unknown): string[] => {
      if (!node || typeof node !== 'object') return []
      const value = node as Record<string, unknown>
      if (value.kind === 'field' && typeof value.field === 'string') return [value.field]
      return Object.values(value).flatMap(dependencies)
    }
    const visit = (propertyId: string, path: string[]): void => {
      if (path.includes(propertyId)) throw new Error(`Formula cycle detected: ${[...path, propertyId].join(' -> ')}`)
      const property = calculated.get(propertyId)
      if (!property) return
      const ast = property.config.ast
      for (const dependency of dependencies(ast).filter((id) => calculated.has(id))) visit(dependency, [...path, propertyId])
    }
    for (const propertyId of calculated.keys()) visit(propertyId, [])
    const saved = this.upsert('workspaceDatabases', parsed as unknown as EntityRecord) as unknown as WorkspaceDatabase
    this.recordRevision('databaseSchema', parsed.id, before, saved)
    for (const property of saved.properties.filter((item) => item.type === 'relation' && item.relationDatabaseId && item.config.reciprocal === true)) {
      const target = this.get('workspaceDatabases', property.relationDatabaseId!) as unknown as WorkspaceDatabase | undefined
      if (!target) continue
      const reciprocalId = String(property.config.reciprocalPropertyId ?? `${saved.id}_relation`)
      if (!target.properties.some((item) => item.id === reciprocalId)) {
        this.upsert('workspaceDatabases', {
          ...target,
          properties: [...target.properties, {
            id: reciprocalId,
            name: saved.name,
            type: 'relation',
            relationDatabaseId: saved.id,
            required: false,
            protected: false,
            options: [],
            config: { reciprocal: true, reciprocalPropertyId: property.id }
          }]
        } as unknown as EntityRecord)
      }
    }
    return saved
  }

  archiveWorkspaceDatabase(id: string): void {
    if (id === 'db_time_labels' && this.isGodModeEnforced()) {
      throw new Error('GOD MODE cannot change Time Labels. Stop or complete the session first.')
    }
    const database = this.get('workspaceDatabases', id)
    if (!database) return
    this.upsert('workspaceDatabases', { ...database, archived: true })
  }

  listWorkspaceRecords(databaseId: string): EntityRecord[] {
    const storedDatabase = this.get('workspaceDatabases', databaseId)
    // Retired databases are intentionally absent on clean installs. Their old
    // compatibility readers should see an empty collection, not recreate the
    // schema or make the canonical surfaces fail to load.
    if (!storedDatabase) return []
    const database = workspaceDatabaseSchema.parse(storedDatabase)
    const records = this.list('workspaceRecords')
      .filter((record) => record.databaseId === databaseId && record.archived !== true)
      .map((record) => ({
        ...(record.values as Record<string, unknown>),
        id: String(record.recordId)
      }))
    return records.map((record) => this.deriveWorkspaceRecord(database, record))
  }

  listWorkspaceRecordWrappers(databaseId: string): EntityRecord[] {
    return this.list('workspaceRecords').filter((record) => record.databaseId === databaseId)
  }

  private deriveWorkspaceRecord(database: WorkspaceDatabase, record: EntityRecord): EntityRecord {
    const derived = { ...record }
    for (const property of database.properties) {
      if (property.type === 'formula' && property.config.ast) {
        derived[property.id] = evaluateFormula(property.config.ast as FormulaNode, derived)
      }
      if (property.type === 'rollup') {
        const relationPropertyId = String(property.config.relationPropertyId ?? '')
        const relationProperty = database.properties.find((candidate) => candidate.id === relationPropertyId && candidate.type === 'relation')
        const targetPropertyId = String(property.rollupPropertyId ?? property.config.targetPropertyId ?? 'title')
        if (!relationProperty?.relationDatabaseId) continue
        const relationIds = Array.isArray(derived[relationPropertyId]) ? derived[relationPropertyId] as string[] : derived[relationPropertyId] ? [String(derived[relationPropertyId])] : []
        const values = relationIds.map((id) => this.getWorkspaceRecord(relationProperty.relationDatabaseId!, id)?.[targetPropertyId]).filter((value) => value !== undefined && value !== null)
        const aggregation = String(property.config.aggregation ?? 'show')
        const numbers = values.map(Number).filter(Number.isFinite)
        if (aggregation === 'count') derived[property.id] = values.length
        else if (aggregation === 'sum') derived[property.id] = numbers.reduce((sum, value) => sum + value, 0)
        else if (aggregation === 'average') derived[property.id] = numbers.length ? numbers.reduce((sum, value) => sum + value, 0) / numbers.length : null
        else if (aggregation === 'min') derived[property.id] = numbers.length ? Math.min(...numbers) : null
        else if (aggregation === 'max') derived[property.id] = numbers.length ? Math.max(...numbers) : null
        else derived[property.id] = values
      }
    }
    return derived
  }

  getWorkspaceRecord(databaseId: string, id: string): EntityRecord | undefined {
    const record = this.get('workspaceRecords', `${databaseId}:${id}`)
    return record ? { ...(record.values as Record<string, unknown>), id: String(record.recordId) } : undefined
  }

  private configuredResistanceIdentityVoteId(): string {
    try {
      const preferences = JSON.parse(this.getSetting(HUD_PREFERENCES_STORAGE_KEY) ?? '{}') as Record<string, unknown>
      if (Object.prototype.hasOwnProperty.call(preferences, 'resistanceIdentityVoteId')) {
        return typeof preferences.resistanceIdentityVoteId === 'string' ? preferences.resistanceIdentityVoteId.trim() : ''
      }
    } catch {
      // Preserve the existing default if a legacy preference cannot be parsed.
    }
    return this.getWorkspaceRecord('db_identity_votes', PRODUCTIVITY_IDENTITY_ID) ? PRODUCTIVITY_IDENTITY_ID : ''
  }

  saveWorkspaceRecord(databaseId: string, record: EntityRecord): EntityRecord {
    const database = workspaceDatabaseSchema.parse(this.get('workspaceDatabases', databaseId))
    const existing = this.get('workspaceRecords', `${databaseId}:${record.id}`)
    const candidate = { ...((existing?.values as Record<string, unknown> | undefined) ?? {}), ...record }
    if (databaseId === 'db_tasks' && Array.isArray(candidate.projectId)) candidate.projectId = candidate.projectId[0] ?? undefined
    if (databaseId === 'db_goals' && candidate.companyScope === 'company' && candidate.metricId) {
      const metricId = Array.isArray(candidate.metricId) ? String(candidate.metricId[0] ?? '') : String(candidate.metricId)
      if (this.getWorkspaceRecord('db_metrics', metricId)?.companyScope !== 'company') candidate.metricId = undefined
    }
    if (databaseId === 'db_projects' && Array.isArray(candidate.inputGoalIds) && candidate.inputGoalIds.length > 1) {
      throw new Error('A Project can belong to one Input Goal. Choose a single parent before editing this legacy Project.')
    }
    if (databaseId === 'db_identity_votes') {
      if (existing && dateValueKey((existing.values as Record<string, unknown>).trackFrom) !== dateValueKey(candidate.trackFrom)) {
        candidate.repCorrection = 0
      }
      const linkedKeys = new Set<string>()
      const identitySourceProperties = {
        metric: 'metricIds', floor: 'floorIds', project: 'projectIds', task: 'taskIds', habit: 'habitIds', recovery: 'recoveryMethodIds', workflow: 'workflowStepIds'
      }
      for (const [type, property] of Object.entries(identitySourceProperties)) {
        for (const sourceId of Array.isArray(candidate[property]) ? candidate[property] as unknown[] : []) linkedKeys.add(`${type}:${String(sourceId)}`)
      }
      const legacyType = String(candidate.evidenceType ?? '')
      const legacySourceId = String(candidate.evidenceSourceId ?? '')
      const legacyProperty = identitySourceProperties[legacyType as keyof typeof identitySourceProperties]
      if (legacyProperty && legacySourceId && !(Array.isArray(candidate[legacyProperty]) && (candidate[legacyProperty] as unknown[]).map(String).includes(legacySourceId))) {
        candidate.evidenceType = undefined
        candidate.evidenceSourceId = undefined
      }
      const rules = candidate.evidenceRules && typeof candidate.evidenceRules === 'object' && !Array.isArray(candidate.evidenceRules)
        ? candidate.evidenceRules as Record<string, unknown>
        : {}
      candidate.evidenceRules = Object.fromEntries(Object.entries(rules).filter(([key]) => linkedKeys.has(key)))
    }
    const resistanceResolved = databaseId === 'db_resistance'
      && (candidate.status === 'Resolved' || candidate.defeated === true || candidate.resolved === true)
    if (resistanceResolved && !Object.prototype.hasOwnProperty.call(candidate, 'identityVoteId')) {
      candidate.identityVoteId = this.configuredResistanceIdentityVoteId()
    }
    if (!this.companyApplying && COMPANY_DATABASE_IDS.includes(databaseId as typeof COMPANY_DATABASE_IDS[number]) && candidate.companyScope === 'company') {
      for (const property of database.properties) {
        if (property.type !== 'relation' || !COMPANY_DATABASE_IDS.includes(property.relationDatabaseId as typeof COMPANY_DATABASE_IDS[number])) continue
        const value = candidate[property.id]
        const shared = (id: unknown): boolean => typeof id === 'string'
          && this.getWorkspaceRecord(String(property.relationDatabaseId), id)?.companyScope === 'company'
        candidate[property.id] = Array.isArray(value) ? value.filter(shared) : shared(value) ? value : undefined
      }
    }
    for (const property of database.properties) {
      if (property.required && (candidate[property.id] === undefined || candidate[property.id] === '')) {
        throw new Error(`${database.name}.${property.name} is required.`)
      }
      // A Company event batch can contain reciprocal links (Goal -> Input Goal
      // -> Metric -> Input Goal). Validate the complete graph after transport;
      // each record cannot require its peers to exist before the batch begins.
      if (!this.companyApplying && property.type === 'relation' && candidate[property.id] && property.relationDatabaseId) {
        const ids: unknown[] = Array.isArray(candidate[property.id])
          ? candidate[property.id] as unknown[]
          : [candidate[property.id]]
        for (const relatedId of ids) {
          if (typeof relatedId === 'string' && !this.getWorkspaceRecord(property.relationDatabaseId, relatedId)) {
            throw new Error(`${database.name}.${property.name} references missing record "${relatedId}".`)
          }
        }
      }
    }
    const wrapper = this.upsert('workspaceRecords', {
      id: `${databaseId}:${record.id}`,
      recordId: record.id,
      databaseId,
      workspaceId: database.workspaceId,
      values: candidate,
      archived: false
    })
    const normalized: EntityRecord = { ...(wrapper.values as Record<string, unknown>), id: record.id }
    this.recordRevision('workspaceRecord', `${databaseId}:${record.id}`, existing?.values, normalized)
    this.syncReciprocalRelations(database, normalized, existing?.values as Record<string, unknown> | undefined)
    this.mirrorSystemRecord(database, normalized)
    if (databaseId === 'db_identity_votes') this.reconcileIdentityMetricEvidence(normalized.id, localDateKey())
    this.syncCalendarMetadata(database, normalized)
    const resistanceWasResolved = databaseId === 'db_resistance'
      && existing?.values != null
      && ((existing.values as Record<string, unknown>).status === 'Resolved'
        || (existing.values as Record<string, unknown>).defeated === true
        || (existing.values as Record<string, unknown>).resolved === true)
    if (resistanceResolved && !resistanceWasResolved && typeof normalized.identityVoteId === 'string' && normalized.identityVoteId) {
      this.castResistanceIdentityEvidence(normalized.id, dateValueKey(normalized.date) ?? localDateKey(), normalized.identityVoteId)
    }
    if (!this.companyApplying && databaseId === 'db_tasks' && existing && String((existing.values as Record<string, unknown>).status) !== 'Done' && normalized.status === 'Done') {
      this.castLinkedIdentityEvidence('task', record.id)
    }
    if (!this.companyApplying && databaseId === 'db_projects' && String(existing?.values && (existing.values as Record<string, unknown>).status) !== 'Done' && normalized.status === 'Done') {
      this.castLinkedIdentityEvidence('project', record.id)
    }
    if (databaseId === 'db_recovery' && String(existing?.values && (existing.values as Record<string, unknown>).status) !== 'Done' && normalized.status === 'Done' && normalized.methodId) {
      this.castLinkedIdentityEvidence('recovery', String(normalized.methodId), String(normalized.date ?? localDateKey()))
    }
    if (databaseId === 'db_fitness') {
      this.recalculateFitness(localDateKey())
    }
    if (!this.companyApplying && COMPANY_DATABASE_IDS.includes(databaseId as typeof COMPANY_DATABASE_IDS[number]) && !recordsEqual(existing?.values, normalized)) {
      if (isCompanyRecord(normalized)) {
        this.recordCompanyEvent('record', databaseId, normalized.id, normalized)
        if (databaseId === 'db_metrics' && !isCompanyRecord(existing?.values as EntityRecord | undefined)) {
          for (const observation of this.list('observations').filter((item) => item.metricId === normalized.id)) {
            const attributed = this.upsert('observations', { ...observation, contributorDeviceId: observation.contributorDeviceId ?? this.companyDeviceId() })
            if (recordsEqual(attributed, observation)) this.recordCompanyEvent('observation', 'observations', attributed.id, attributed)
          }
        }
      } else if (isCompanyRecord(existing?.values as EntityRecord | undefined)) this.recordCompanyEvent('unshare', databaseId, normalized.id, null)
    }
    if (!this.companyApplying && isCompanyRecord(normalized) && ['db_tasks', 'db_projects'].includes(databaseId)
      && String(existing?.values && (existing.values as EntityRecord).status) !== String(normalized.status)) this.reconcileCompanyGoalRewards()
    return normalized
  }

  private syncCalendarMetadata(database: WorkspaceDatabase, record: EntityRecord): void {
    const recurrenceProperty = database.properties.find((property) => property.config.semanticRole === 'recurrence') ?? database.properties.find((property) => property.id === 'recurrence')
    const reminderProperty = database.properties.find((property) => property.config.semanticRole === 'reminder') ?? database.properties.find((property) => property.id === 'reminderMinutes')
    const recurrenceId = `recurrence_${database.id}_${record.id}`
    const reminderId = `reminder_${database.id}_${record.id}`
    const recurrence = String(recurrenceProperty ? record[recurrenceProperty.id] ?? '' : '').toLowerCase()
    if (['daily', 'weekly', 'monthly'].includes(recurrence)) {
      this.upsert('recurrenceRules', {
        id: recurrenceId,
        workspaceId: database.workspaceId,
        databaseId: database.id,
        recordId: record.id,
        frequency: recurrence,
        interval: 1
      })
    } else if (this.get('recurrenceRules', recurrenceId)) {
      this.remove('recurrenceRules', recurrenceId)
    }
    const minutes = Number(reminderProperty ? record[reminderProperty.id] ?? 0 : 0)
    if (Number.isFinite(minutes) && minutes > 0) {
      this.upsert('reminders', {
        id: reminderId,
        workspaceId: database.workspaceId,
        databaseId: database.id,
        recordId: record.id,
        minutesBefore: minutes,
        enabled: true
      })
    } else if (this.get('reminders', reminderId)) {
      this.remove('reminders', reminderId)
    }
  }

  private syncReciprocalRelations(database: WorkspaceDatabase, record: EntityRecord, before?: Record<string, unknown>): void {
    for (const property of database.properties.filter((item) => item.type === 'relation' && item.relationDatabaseId && item.config.reciprocal === true)) {
      const reciprocalId = String(property.config.reciprocalPropertyId ?? `${database.id}_relation`)
      const oldIds = new Set((Array.isArray(before?.[property.id]) ? before?.[property.id] : before?.[property.id] ? [before[property.id]] : []) as string[])
      const newIds = new Set((Array.isArray(record[property.id]) ? record[property.id] : record[property.id] ? [record[property.id]] : []) as string[])
      for (const relatedId of new Set([...oldIds, ...newIds])) {
        const related = this.getWorkspaceRecord(property.relationDatabaseId!, relatedId)
        if (!related) continue
        const current = new Set((Array.isArray(related[reciprocalId]) ? related[reciprocalId] : related[reciprocalId] ? [related[reciprocalId]] : []) as string[])
        if (newIds.has(relatedId)) current.add(record.id)
        else current.delete(record.id)
        const targetWrapper = this.get('workspaceRecords', `${property.relationDatabaseId}:${relatedId}`)
        if (targetWrapper) this.upsert('workspaceRecords', { ...targetWrapper, values: { ...(targetWrapper.values as Record<string, unknown>), [reciprocalId]: [...current] } })
      }
    }
  }

  private mirrorSystemRecord(database: WorkspaceDatabase, record: EntityRecord): void {
    const target = database.systemType as AppEntity | undefined
    if (!target || !['goals', 'projects', 'tasks', 'habits', 'beliefExperiments', 'metrics', 'floors', 'levels', 'identityVotes', 'standards', 'missions', 'rewards', 'resistanceLogs', 'recoveryLogs', 'weeklyReviews'].includes(target)) return
    const mirrored =
      target === 'habits'
        ? habitDefinitionSchema.parse({
            id: record.id,
            workspaceId: database.workspaceId,
            title: record.title,
            valueType: record.valueType ?? 'boolean',
            scheduleType: record.scheduleType ?? 'daily',
            minimum: record.minimum,
            target: record.target,
            metricId: record.metricId || undefined,
            contributesToFloor: record.contributesToFloor ?? false,
            active: record.status !== 'Paused'
          })
        : target === 'metrics'
          ? {
              ...record,
              name: record.title,
              domainId: record.domainId ?? 'business',
              unit: record.unit ?? 'count',
              valueType: record.valueType ?? 'number',
              direction: record.direction ?? 'higher_better',
              aggregation: record.aggregation ?? 'sum',
              inputFrequency: record.inputFrequency ?? 'daily',
              requiredForDayClose: record.requiredForDayClose ?? false,
              active: record.status !== 'Paused'
            }
        : target === 'floors'
          ? (() => {
              const stages = Array.from({ length: 5 }, (_, index) => {
                const floor = record[`floor${index + 1}`]
                const roof = record[`roof${index + 1}`]
                return floor === undefined || roof === undefined ? undefined : { floor: Number(floor), roof: Number(roof) }
              }).filter(Boolean) as Array<{ floor: number; roof: number }>
              const activeStage = Math.max(0, Math.min(Math.max(0, stages.length - 1), Number(record.activeStage ?? 0)))
              const activeBand = stages[activeStage]
              return {
              ...record,
              name: record.title,
              metricId: record.metricId ?? (Array.isArray(record.metricIds) ? record.metricIds[0] : undefined) ?? this.list('metrics')[0]?.id,
              metricIds: Array.isArray(record.metricIds) ? record.metricIds : record.metricId ? [record.metricId] : undefined,
              habitIds: Array.isArray(record.habitIds) ? record.habitIds : undefined,
              combineMode: record.combineMode ?? 'average',
              cadence: record.cadence ?? 'daily',
              showOnDashboard: record.showOnDashboard !== false,
              trackFrom: record.trackFrom ? String(record.trackFrom).slice(0, 10) : undefined,
              trackUntil: record.trackUntil ? String(record.trackUntil).slice(0, 10) : undefined,
              previousConfirmedFloor: record.previousConfirmedFloor === undefined ? undefined : Number(record.previousConfirmedFloor),
              sourceTargets: typeof record.sourceTargets === 'object' && record.sourceTargets ? record.sourceTargets : undefined,
              currentFloorMethod: record.currentFloorMethod ?? (record.method === 'compliance_rate' ? 'compliance_rate' : record.method === 'sustained_minimum' ? 'min_sustained' : record.method === 'manual' ? 'manual' : record.method === 'rolling_average' ? 'rolling_average' : 'percentile'),
              percentile: Number(record.percentile ?? 25),
              desiredFloor: Number(activeBand?.roof ?? record.desiredFloor ?? 1),
              confirmedFloor: Number(activeBand?.floor ?? record.confirmedFloor ?? record.manualFloor ?? 0),
              promotionEvidenceReps: Number(record.promotionEvidenceReps ?? 5),
              promotionStep: this.positiveNumber(record.promotionStep, 0.5),
              activeStage,
              stages,
              complianceOperator: record.complianceOperator ?? '>=',
              ceilingMethod: record.ceilingMethod ?? 'percentile',
              ceilingPercentile: Number(record.ceilingPercentile ?? 90),
              flipRule: record.flipRule ?? 'consecutive_days',
              flipConsecutiveDays: this.positiveNumber(record.flipConsecutiveDays, 7),
              flipDaysRequired: this.positiveNumber(record.flipDaysRequired, 12),
              flipWindowDays: this.positiveNumber(record.flipWindowDays, 14),
              sampleWindowDays: this.positiveNumber(record.sampleWindowDays, 7),
              minimumCoverage: Number(record.minimumCoverage ?? 0.8),
              active: record.status !== 'Paused'
            }})()
        : target === 'levels'
          ? { ...record, levelNumber: Number(record.levelNumber ?? 1), title: record.title, description: record.description ?? '', requiredConditions: record.requiredConditions ?? [], unlocks: record.unlocks ?? [], active: record.status !== 'Paused' }
        : target === 'identityVotes'
          ? {
              ...record,
              domainId: ['business', 'discipline', 'body', 'money', 'lifestyle'].includes(String(record.domainId)) ? record.domainId : 'discipline',
              title: record.title,
              category: record.category ?? 'keystone',
              required: record.required ?? false,
              weight: Number(record.weight ?? 1),
              recoveryMethodIds: Array.isArray(record.recoveryMethodIds) ? record.recoveryMethodIds : [],
              trackFrom: dateValueKey(record.trackFrom),
              trackUntil: dateValueKey(record.trackUntil),
              active: record.status !== 'Paused'
            }
        : target === 'standards'
          ? { ...record, domainId: ['business', 'discipline', 'body', 'money', 'lifestyle'].includes(String(record.domainId)) ? record.domainId : 'discipline', title: record.title, minimumBehavior: record.minimumBehavior ?? '', breachCondition: record.breachCondition ?? '', breachPenalty: record.breachPenalty ?? '', active: record.status !== 'Paused' }
        : target === 'missions'
          ? { ...record, scheduled: Boolean(record.scheduledFor), active: !['Completed', 'Paused'].includes(String(record.status)) }
        : target === 'rewards'
          ? { ...record, note: record.title, date: record.date ?? localDateKey() }
        : target === 'resistanceLogs'
          ? {
              ...record,
              rawThought: record.rawThought ?? record.exactThought,
              resistanceType: record.resistanceType ?? record.title,
              defeated: record.defeated ?? (record.status === 'Resolved'),
              resolved: record.status === 'Resolved' || record.defeated === true,
              resolvedAt: record.resolvedAt ?? record.defeatedAt,
              failed: record.status === 'Failed' || record.failed === true,
              failedAt: record.failedAt
            }
        : target === 'recoveryLogs'
          ? { ...record, recoveryPrescription: record.recoveryPrescription ?? String(record.status ?? 'Normal').toLowerCase().replaceAll(' ', '_') }
        : target === 'weeklyReviews'
          ? { ...record, closed: record.status === 'Closed' }
        : record
    this.upsert(target, mirrored as EntityRecord)
  }

  archiveWorkspaceRecord(databaseId: string, id: string): void {
    const wrapper = this.get('workspaceRecords', `${databaseId}:${id}`)
    if (!wrapper) return
    if (databaseId === 'db_areas') this.assertAreaRemovable(id)
    this.upsert('workspaceRecords', { ...wrapper, archived: true })
    if (!this.companyApplying && COMPANY_DATABASE_IDS.includes(databaseId as typeof COMPANY_DATABASE_IDS[number]) && isCompanyRecord(wrapper.values as EntityRecord)) {
      this.recordCompanyEvent('archive', databaseId, id, null)
    }
    if (databaseId === 'db_metrics') this.repairDeletedMetricLinks(id)
    this.upsert('trashEntries', {
      id: `trash_record_${databaseId}_${id}`,
      entityType: 'workspaceRecord',
      entityId: id,
      databaseId,
      snapshot: { ...(wrapper.values as Record<string, unknown>), id },
      deletedAt: now()
    })
    const database = this.get('workspaceDatabases', databaseId) as WorkspaceDatabase | undefined
    const target = database?.systemType as AppEntity | undefined
    if (target && DEFINITION_ENTITIES.includes(target)) {
      const mirrored = this.get(target, id)
      if (mirrored) this.upsert(target, { ...mirrored, active: false })
    }
    if (databaseId === 'db_resistance') {
      const mirrored = this.get('resistanceLogs', id)
      if (mirrored) this.upsert('resistanceLogs', { ...mirrored, active: false, archived: true })
      for (const evidence of this.list('identityVoteLogs').filter((item) =>
        item.completed === true
        && (item.sourceId === id || item.note === `resistance:${id}`)
      )) {
        this.upsert('identityVoteLogs', { ...evidence, completed: false, archived: true })
      }
    }
  }

  saveWorkspaceView(view: SavedView): SavedView {
    const parsed = savedViewSchema.parse(view)
    return this.upsert('savedViews', parsed as unknown as EntityRecord) as unknown as SavedView
  }

  saveWorkspaceDashboard(dashboard: Dashboard): Dashboard {
    const parsed = dashboardSchema.parse(dashboard)
    const before = this.get('dashboards', parsed.id)
    const saved = this.upsert('dashboards', parsed as unknown as EntityRecord) as unknown as Dashboard
    this.recordRevision('dashboard', parsed.id, before, saved)
    return saved
  }

  listWorkspacePages(): WorkspacePage[] {
    const workspaceId = String(this.getSetting('active_workspace_id') ?? 'workspace_primary')
    return (this.list('workspacePages') as unknown as WorkspacePage[])
      .filter((page) => page.workspaceId === workspaceId && !page.archived)
      .sort((a, b) => a.sortOrder - b.sortOrder)
  }

  saveWorkspacePage(page: WorkspacePage): WorkspacePage {
    const parsed = workspacePageSchema.parse(page)
    if (parsed.parentId) {
      if (parsed.parentId === parsed.id) throw new Error('A page cannot be its own parent.')
      let ancestor = this.get('workspacePages', parsed.parentId) as unknown as WorkspacePage | undefined
      while (ancestor) {
        if (ancestor.id === parsed.id) throw new Error('Page nesting cannot contain a cycle.')
        ancestor = ancestor.parentId ? this.get('workspacePages', ancestor.parentId) as unknown as WorkspacePage | undefined : undefined
      }
    }
    const before = this.get('workspacePages', parsed.id)
    const saved = this.upsert('workspacePages', parsed as unknown as EntityRecord) as unknown as WorkspacePage
    this.recordRevision('page', parsed.id, before, saved)
    return saved
  }

  archiveWorkspacePage(id: string): void {
    const page = this.get('workspacePages', id)
    if (!page) return
    const allPages = this.list('workspacePages') as unknown as WorkspacePage[]
    const archivedPages: WorkspacePage[] = [page as unknown as WorkspacePage]
    for (let index = 0; index < archivedPages.length; index += 1) {
      const parent = archivedPages[index]!
      archivedPages.push(...allPages.filter((candidate) => candidate.parentId === parent.id && !candidate.archived))
    }
    this.db.exec('BEGIN IMMEDIATE')
    try {
      for (const archivedPage of archivedPages) {
        this.upsert('workspacePages', { ...archivedPage, archived: true })
        this.upsert('trashEntries', { id: `trash_page_${archivedPage.id}`, entityType: 'page', entityId: archivedPage.id, snapshot: archivedPage, deletedAt: now() })
        this.recordRevision('page', archivedPage.id, archivedPage, { ...archivedPage, archived: true }, 'archive')
      }
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  duplicateWorkspacePage(id: string): WorkspacePage {
    const page = workspacePageSchema.parse(this.get('workspacePages', id))
    const duplicateId = `page_${randomUUID()}`
    const duplicate = workspacePageSchema.parse({
      ...page,
      id: duplicateId,
      title: `${page.title} copy`,
      favorite: false,
      sortOrder: this.listWorkspacePages().length
    })
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.saveWorkspacePage(duplicate)
      for (const block of this.listPageBlocks(id)) {
        this.savePageBlock({
          ...block,
          id: `block_${randomUUID()}`,
          pageId: duplicateId,
          parentBlockId: undefined
        })
      }
      this.db.exec('COMMIT')
      return duplicate
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  listTrash(): EntityRecord[] {
    return this.list('trashEntries').sort((a, b) => String(b.deletedAt).localeCompare(String(a.deletedAt)))
  }

  restoreTrash(id: string): void {
    const entry = this.get('trashEntries', id)
    if (!entry || typeof entry.snapshot !== 'object' || !entry.snapshot) return
    this.db.exec('BEGIN IMMEDIATE')
    try {
      if (entry.entityType === 'page') {
        const page = workspacePageSchema.parse({ ...(entry.snapshot as Record<string, unknown>), archived: false })
        this.upsert('workspacePages', page as unknown as EntityRecord)
        this.recordRevision('page', page.id, entry.snapshot, page, 'restore')
      }
      if (entry.entityType === 'workspaceRecord' && entry.databaseId) {
        this.saveWorkspaceRecord(String(entry.databaseId), entry.snapshot as EntityRecord)
      }
      const table = ENTITY_TABLES.trashEntries
      this.db.prepare(`DELETE FROM ${table} WHERE id = ?`).run(id)
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  listPageBlocks(pageId: string): PageBlock[] {
    return (this.list('pageBlocks') as unknown as PageBlock[])
      .filter((block) => block.pageId === pageId && !block.archived)
      .sort((a, b) => a.sortOrder - b.sortOrder)
  }

  savePageBlock(block: PageBlock): PageBlock {
    const parsed = pageBlockSchema.parse(block)
    const before = this.get('pageBlocks', parsed.id)
    const saved = this.upsert('pageBlocks', parsed as unknown as EntityRecord) as unknown as PageBlock
    this.recordRevision('block', parsed.id, before, saved)
    return saved
  }

  archivePageBlock(id: string): void {
    const block = this.get('pageBlocks', id)
    if (!block) return
    this.upsert('pageBlocks', { ...block, archived: true })
    this.recordRevision('block', id, block, { ...block, archived: true }, 'archive')
  }

  private recordRevision(
    entityType: string,
    entityId: string,
    before: unknown,
    after: unknown,
    operation: Revision['operation'] = before ? 'update' : 'create'
  ): void {
    if (recordsEqual(before, after)) return
    const workspaceId = String(this.getSetting('active_workspace_id') ?? 'workspace_primary')
    const revision: Revision = {
      id: `revision_${Date.now()}_${randomUUID()}`,
      workspaceId,
      entityType,
      entityId,
      operation,
      before,
      after,
      createdAt: now()
    }
    const table = ENTITY_TABLES.revisions
    this.db.prepare(`INSERT INTO ${table}(id, data_json, created_at, updated_at) VALUES (?, ?, ?, ?)`)
      .run(revision.id, JSON.stringify(revision), revision.createdAt, revision.createdAt)
    this.db.prepare(
      `DELETE FROM ${table}
       WHERE rowid IN (
         SELECT rowid FROM ${table}
         WHERE json_extract(data_json, '$.entityType') = ?
           AND json_extract(data_json, '$.entityId') = ?
         ORDER BY created_at DESC
         LIMIT -1 OFFSET ${REVISION_RETENTION_PER_ENTITY}
       )`
    ).run(entityType, entityId)
  }

  listRevisions(entityType?: string, entityId?: string): Revision[] {
    return (this.list('revisions') as unknown as Revision[])
      .filter((revision) => (!entityType || revision.entityType === entityType) && (!entityId || revision.entityId === entityId))
  }

  restoreRevision(revisionId: string): void {
    const revision = this.get('revisions', revisionId) as unknown as Revision | undefined
    if (!revision?.before || typeof revision.before !== 'object') return
    if (
      revision.entityType === 'databaseSchema'
      && String((revision.before as Record<string, unknown>).id ?? revision.entityId) === 'db_time_labels'
      && this.activeFocusSession()?.status === 'running'
      && this.isGodModeEnforced()
    ) {
      throw new Error('GOD MODE cannot change Time Labels. Stop or complete the session first.')
    }
    if (revision.entityType === 'page') this.upsert('workspacePages', revision.before as EntityRecord)
    if (revision.entityType === 'block') this.upsert('pageBlocks', revision.before as EntityRecord)
    if (revision.entityType === 'databaseSchema') this.upsert('workspaceDatabases', revision.before as EntityRecord)
    if (revision.entityType === 'dashboard') this.upsert('dashboards', revision.before as EntityRecord)
    if (revision.entityType === 'workspaceRecord') {
      const [databaseId, recordId] = revision.entityId.split(':')
      if (databaseId && recordId) this.saveWorkspaceRecord(databaseId, { ...(revision.before as Record<string, unknown>), id: recordId })
    }
  }

  calendarItems(from: string, to: string): CalendarItem[] {
    const items: CalendarItem[] = []
    const fromDate = new Date(from)
    const toDate = new Date(to)
    const configuredSources = this.list('calendarSources').filter((source) => source.active !== false)
    const activeDatabaseIds = new Set(configuredSources.map((source) => String(source.databaseId)))
    for (const database of this.workspaceBundle().databases) {
      if (configuredSources.length && !activeDatabaseIds.has(database.id) && database.id !== 'db_time_sessions') continue
      const startProperty = database.properties.find((property) => property.config.semanticRole === 'scheduled_start')
        ?? database.properties.find((property) => property.id === 'scheduledStart')
      if (!startProperty) continue
      const endProperty = database.properties.find((property) => property.config.semanticRole === 'scheduled_end')
        ?? database.properties.find((property) => property.id === 'scheduledEnd')
      for (const record of this.listWorkspaceRecords(database.id)) {
        const start = String(record[startProperty.id] ?? '')
        if (!start) continue
        const baseStart = new Date(start)
        const baseEnd = endProperty && record[endProperty.id] ? new Date(String(record[endProperty.id])) : new Date(baseStart.getTime() + 30 * 60_000)
        const duration = Math.max(0, baseEnd.getTime() - baseStart.getTime())
        const rule = this.get('recurrenceRules', `recurrence_${database.id}_${record.id}`)
        const reminder = this.get('reminders', `reminder_${database.id}_${record.id}`)
        const addItem = (occurrenceStart: Date, occurrenceIndex?: number): void => {
          const occurrenceEnd = new Date(occurrenceStart.getTime() + duration)
          if (occurrenceStart > toDate || occurrenceEnd < fromDate) return
          items.push({
            id: `${database.id}:${record.id}:${occurrenceIndex ?? 0}`,
            databaseId: database.id,
            recordId: record.id,
            title: String(record.title ?? 'Untitled'),
            planningOrder: planningOrder(record, `day:${localDateKey(occurrenceStart)}`),
            start: occurrenceStart.toISOString(),
            end: occurrenceEnd.toISOString(),
            allDay: Boolean(record.allDay),
            color: configuredSources.find((source) => source.databaseId === database.id)?.color as string | undefined ?? database.color,
            status: record.status ? String(record.status) : undefined,
            recurring: Boolean(rule),
            recurrence: rule?.frequency ? String(rule.frequency) : undefined,
            reminderMinutes: reminder?.enabled === false ? undefined : Number(reminder?.minutesBefore ?? 0) || undefined
          })
        }
        if (!rule) {
          addItem(baseStart)
          continue
        }
        let occurrence = new Date(baseStart)
        let occurrenceIndex = 0
        while (occurrence <= toDate && occurrenceIndex < 500) {
          addItem(occurrence, occurrenceIndex)
          occurrence = new Date(occurrence)
          const interval = Math.max(1, Number(rule.interval ?? 1))
          if (rule.frequency === 'daily') occurrence.setUTCDate(occurrence.getUTCDate() + interval)
          else if (rule.frequency === 'weekly') occurrence.setUTCDate(occurrence.getUTCDate() + interval * 7)
          else occurrence.setUTCMonth(occurrence.getUTCMonth() + interval)
          occurrenceIndex += 1
          if (rule.count && occurrenceIndex >= Number(rule.count)) break
          if (rule.until && occurrence > new Date(String(rule.until))) break
        }
      }
    }
    for (let left = 0; left < items.length; left += 1) {
      for (let right = left + 1; right < items.length; right += 1) {
        const a = items[left]!
        const b = items[right]!
        if (a.allDay || b.allDay || a.recordId === b.recordId) continue
        if (new Date(a.start) < new Date(b.end ?? b.start) && new Date(b.start) < new Date(a.end ?? a.start)) {
          a.conflict = true
          b.conflict = true
        }
      }
    }
    return items.sort((a, b) => a.start.localeCompare(b.start))
  }

  rescheduleRecord(databaseId: string, recordId: string, start: string, end?: string): EntityRecord {
    const database = workspaceDatabaseSchema.parse(this.get('workspaceDatabases', databaseId))
    const record = this.getWorkspaceRecord(databaseId, recordId)
    if (!record) throw new Error('Calendar record not found.')
    const startProperty = database.properties.find((property) => property.config.semanticRole === 'scheduled_start')
      ?? database.properties.find((property) => property.id === 'scheduledStart')
    const endProperty = database.properties.find((property) => property.config.semanticRole === 'scheduled_end')
      ?? database.properties.find((property) => property.id === 'scheduledEnd')
    if (!startProperty) throw new Error(`${database.name} has no scheduled date property.`)
    return this.saveWorkspaceRecord(databaseId, {
      ...record,
      [startProperty.id]: start,
      ...(endProperty && end ? { [endProperty.id]: end } : {})
    })
  }

  getWorkflowRun(date = localDateKey()): WorkflowRun {
    const id = `workflow_run_${date}`
    const existing = this.get('workflowRuns', id)
    if (existing) return workflowRunSchema.parse(existing)
    const storedTemplate = this.get('workflowTemplates', 'workflow_robot_default')
    // Daily Workflow is retired. Existing runs remain readable, but a clean
    // install must not recreate the old template or write a replacement run.
    if (!storedTemplate || storedTemplate.active === false || storedTemplate.archived === true) {
      return workflowRunSchema.parse({
        id,
        workspaceId: String(this.getSetting('active_workspace_id') ?? 'workspace_primary'),
        templateId: 'workflow_retired',
        date,
        steps: [],
        closed: true
      })
    }
    const template = workflowTemplateSchema.parse(storedTemplate)
    return this.upsert('workflowRuns', {
      id,
      workspaceId: template.workspaceId,
      templateId: template.id,
      date,
      steps: template.steps.map((step) => ({ id: `${id}_${step.id}`, templateStepId: step.id, title: step.title, status: 'Not started', xpReward: step.xpReward, sortOrder: step.sortOrder })),
      closed: false
    }) as unknown as WorkflowRun
  }

  saveWorkflowTemplate(template: WorkflowTemplate): WorkflowTemplate {
    const parsed = workflowTemplateSchema.parse(template)
    const saved = this.upsert('workflowTemplates', parsed as unknown as EntityRecord) as unknown as WorkflowTemplate
    for (const record of this.list('workflowRuns').filter((run) => run.templateId === parsed.id && run.closed !== true)) {
      const run = workflowRunSchema.parse(record)
      const existingByTemplateId = new Map(run.steps.map((step) => [step.templateStepId, step]))
      const updated = workflowRunSchema.parse({
        ...run,
        steps: parsed.steps.map((step) => {
          const existing = existingByTemplateId.get(step.id)
          return {
            id: existing?.id ?? `${run.id}_${step.id}`,
            templateStepId: step.id,
            title: step.title,
            status: existing?.status ?? 'Not started',
            overrideReason: existing?.overrideReason,
            xpReward: step.xpReward,
            sortOrder: step.sortOrder
          }
        })
      })
      this.upsert('workflowRuns', updated as unknown as EntityRecord)
      this.recordRevision('workflowRun', run.id, run, updated)
    }
    return saved
  }

  updateWorkflowStep(runId: string, stepId: string, changes: Record<string, unknown>): WorkflowRun {
    const run = workflowRunSchema.parse(this.get('workflowRuns', runId))
    const updated = workflowRunSchema.parse({ ...run, steps: run.steps.map((step) => step.id === stepId ? { ...step, ...changes } : step) })
    this.upsert('workflowRuns', updated as unknown as EntityRecord)
    this.recordRevision('workflowRun', runId, run, updated)
    const before = run.steps.find((step) => step.id === stepId)
    const after = updated.steps.find((step) => step.id === stepId)
    if (before?.status !== 'Done' && after?.status === 'Done') {
      this.castLinkedIdentityEvidence('workflow', stepId, run.date)
    }
    return updated
  }

  saveHabit(habit: HabitDefinition): EntityRecord {
    return this.upsert('habits', habitDefinitionSchema.parse(habit) as unknown as EntityRecord)
  }

  logHabit(habitId: string, date: string, value: number | boolean, skipped = false): EntityRecord {
    const habit = habitDefinitionSchema.parse(this.get('habits', habitId))
    const log = this.upsert('habitLogs', {
      id: `habit_log_${habitId}_${date}`,
      habitId,
      date,
      value,
      skipped,
      eligible: true
    })
    if (habit.metricId && habit.contributesToFloor && !skipped) {
      this.logObservation({
        id: `observation_habit_${habitId}_${date}`,
        metricId: habit.metricId,
        date,
        numericValue: typeof value === 'number' ? value : null,
        booleanValue: typeof value === 'boolean' ? value : null,
        textValue: null,
        source: `habit:${habitId}`
      })
    }
    if (!skipped && value !== false && Number(value) > 0) {
      this.castLinkedIdentityEvidence('habit', habitId, date)
      this.applyDailyCompletionRewards(date)
    }
    return log
  }

  private identityEvidenceRule(identity: EntityRecord, type: string, sourceId: string): IdentityEvidenceRule {
    const rules = identity.evidenceRules && typeof identity.evidenceRules === 'object' && !Array.isArray(identity.evidenceRules)
      ? identity.evidenceRules as Record<string, unknown>
      : {}
    const explicit = identityEvidenceRuleSchema.safeParse(rules[`${type}:${sourceId}`])
    if (explicit.success) return explicit.data
    if (type === 'metric' && sourceId === this.configuredWorkMetricId()) {
      return { mode: 'threshold', threshold: DEFAULT_WORK_REP_MINUTES, dailyCap: DEFAULT_WORK_REP_DAILY_CAP, thresholdUnit: 'minutes' }
    }
    return { mode: 'once_daily', threshold: 1, dailyCap: 1, thresholdUnit: 'source' }
  }

  private metricEvidenceAmount(metricId: string, date: string, rule: IdentityEvidenceRule): number {
    const observation = this.observationFor(metricId, date)
    const raw = Number(observation?.numericValue ?? 0)
    if (!Number.isFinite(raw) || raw <= 0) return 0
    if (rule.thresholdUnit !== 'minutes') return raw
    const metric = this.exportPreset().metrics.find((item) => item.id === metricId)
    const unit = String(metric?.unit ?? '').toLowerCase()
    if (/seconds?|secs?\b/.test(unit)) return raw / 60
    if (metric?.valueType === 'duration_minutes' || /minutes?|mins?\b/.test(unit)) return raw
    if (/hours?|hrs?\b/.test(unit)) return raw * 60
    return raw
  }

  private metricHasEvidence(metricId: string, date: string): boolean {
    const observation = this.observationFor(metricId, date)
    return observation?.booleanValue === true
      || Number(observation?.numericValue ?? 0) > 0
      || (observation?.textValue !== null && observation?.textValue !== undefined && String(observation.textValue).trim().length > 0)
  }

  private linkedIdentities(type: string, sourceId: string, date: string): EntityRecord[] {
    const propertyByType: Record<string, string> = {
      metric: 'metricIds',
      floor: 'floorIds',
      project: 'projectIds',
      task: 'taskIds',
      habit: 'habitIds',
      recovery: 'recoveryMethodIds',
      workflow: 'workflowStepIds'
    }
    return this.list('identityVotes').filter((item) => {
      if (item.active === false) return false
      if (!this.identityTracksEvidenceOn(item, date)) return false
      const values = propertyByType[type] ? item[propertyByType[type]] : undefined
      const linked = Array.isArray(values) && values.map(String).includes(sourceId)
      return linked || (item.evidenceType === type && item.evidenceSourceId === sourceId)
    })
  }

  private reconcileIdentityEvidenceCount(definition: EntityRecord, type: string, sourceId: string, date: string, targetCount: number): void {
    const completed = this.list('identityVoteLogs').filter((log) =>
      log.completed === true
      && String(log.definitionId) === definition.id
      && dateValueKey(log.date) === date
      && (String(log.note ?? '') === `${type}:${sourceId}` || (String(log.sourceType ?? '') === type && String(log.sourceId ?? '') === sourceId))
    )
    const cappedTarget = Math.max(0, Math.floor(targetCount))
    if (completed.length > cappedTarget) {
      const excess = [...completed]
        .sort((left, right) => Number(right.repIndex ?? 1) - Number(left.repIndex ?? 1))
        .slice(0, completed.length - cappedTarget)
      for (const log of excess) this.reverseIdentityEvidenceLog(log, 'Evidence correction removed this identity Rep.')
      return
    }
    if (completed.length >= cappedTarget) return
    for (let repIndex = completed.length + 1; repIndex <= cappedTarget; repIndex += 1) {
      const id = repIndex === 1
        ? `identity_evidence_${definition.id}_${date}_${sourceId}`
        : `identity_evidence_${definition.id}_${date}_${sourceId}_rep_${repIndex}`
      const repaysDebt = this.getIdentityRepDebtBalance(definition.id, date) < 0
      this.upsert('identityVoteLogs', {
        id,
        definitionId: definition.id,
        date,
        completed: true,
        note: `${type}:${sourceId}`,
        sourceType: type,
        sourceId,
        repIndex,
        ...(repaysDebt ? { debtRepaid: true } : {}),
        createdAt: new Date().toISOString()
      })
      if (repaysDebt) {
        const weekStart = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)).startDate
        const repaymentCount = (this.list('identityRepDebt') as unknown as IdentityRepDebt[])
          .filter((item) => item.repaymentForLogId === id && item.kind === 'repayment').length
        this.upsert('identityRepDebt', {
          id: `identity_debt_repayment_${stableKey(id)}${repaymentCount ? `_r${repaymentCount + 1}` : ''}`,
          identityId: definition.id,
          weekStart,
          adjustment: 1,
          reason: 'Identity evidence repaid outstanding Rep Debt before adding a positive Rep.',
          metricIds: type === 'metric' ? [sourceId] : [],
          kind: 'repayment',
          repaymentForLogId: id,
          occurredAt: now()
        } as unknown as EntityRecord)
      }
    }
  }

  private reverseIdentityEvidenceLog(log: EntityRecord, reason: string): void {
    if (log.completed !== true) return
    this.quietUpdate('identityVoteLogs', log.id, { completed: false, correctedAt: now(), correctionReason: reason })
    if (log.debtRepaid !== true) return
    const existingReversals = (this.list('identityRepDebt') as unknown as IdentityRepDebt[])
      .filter((item) => item.repaymentForLogId === log.id && item.kind === 'correction' && item.adjustment < 0)
    this.upsert('identityRepDebt', {
      id: `identity_debt_repayment_reversal_${stableKey(log.id)}_r${existingReversals.length + 1}`,
      identityId: String(log.definitionId),
      weekStart: executionWeekBounds(String(log.date), this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)).startDate,
      adjustment: -1,
      reason,
      metricIds: String(log.sourceType ?? '') === 'metric' ? [String(log.sourceId ?? '')].filter(Boolean) : [],
      kind: 'correction',
      repaymentForLogId: log.id,
      occurredAt: now()
    } as unknown as EntityRecord)
  }

  private reconcileMetricIdentityEvidence(metricId: string, date = localDateKey(), onlyIdentityId?: string): void {
    for (const definition of this.linkedIdentities('metric', metricId, date).filter((identity) => !onlyIdentityId || identity.id === onlyIdentityId)) {
      const rule = this.identityEvidenceRule(definition, 'metric', metricId)
      const targetCount = rule.mode === 'threshold'
        ? Math.min(rule.dailyCap, Math.floor(this.metricEvidenceAmount(metricId, date, rule) / rule.threshold))
        : this.metricHasEvidence(metricId, date) ? 1 : 0
      this.reconcileIdentityEvidenceCount(definition, 'metric', metricId, date, targetCount)
    }
  }

  private reconcileIdentityMetricEvidence(identityId: string, date = localDateKey()): void {
    const identity = this.get('identityVotes', identityId)
    if (!identity || identity.active === false || !this.identityTracksEvidenceOn(identity, date)) return
    for (const metricId of Array.isArray(identity.metricIds) ? identity.metricIds.map(String) : []) {
      this.reconcileMetricIdentityEvidence(metricId, date, identityId)
    }
  }

  getIdentityRepDebtBalance(identityId: string, throughDate = localDateKey()): number {
    const balance = (this.list('identityRepDebt') as unknown as IdentityRepDebt[])
      .filter((item) => item.identityId === identityId && item.weekStart <= throughDate)
      .reduce((sum, item) => sum + Number(item.adjustment ?? 0), 0)
    return Math.max(-IDENTITY_OUTSTANDING_DEBT_CAP, Math.min(0, Math.trunc(balance)))
  }

  getEffectiveIdentityRepCount(identityId: string, throughDate = localDateKey()): number {
    const identity = this.get('identityVotes', identityId)
    if (!identity) return 0
    const trackFrom = dateValueKey(identity.trackFrom)
    const trackUntil = dateValueKey(identity.trackUntil)
    const completed = this.list('identityVoteLogs').filter((log) => {
      const evidenceDate = dateValueKey(log.date)
      return log.completed === true
        && log.debtRepaid !== true
        && String(log.definitionId) === identityId
        && Boolean(evidenceDate && evidenceDate <= throughDate)
        && (!trackFrom || String(evidenceDate) >= trackFrom)
        && (!trackUntil || String(evidenceDate) <= trackUntil)
    }).length
    const configuredCorrection = Number(identity.repCorrection ?? 0)
    const correction = Number.isFinite(configuredCorrection) ? Math.trunc(configuredCorrection) : 0
    return Math.max(0, completed + correction + this.getIdentityRepDebtBalance(identityId, throughDate))
  }

  getIdentityHudInputs(identityId: string, date = localDateKey()): NonNullable<HudIdentityAdoption['inputs']> {
    const identity = this.get('identityVotes', identityId)
    if (!identity) return []
    const liveMetrics = new Map(this.listWorkspaceRecords('db_metrics').map((metric) => [metric.id, metric]))
    const logs = identityEvidenceLogsInWindow(this.list('identityVoteLogs'), identity, date)
    const week = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const ids = [...new Set([...this.relationIds(identity.metricIds), ...this.relationIds(identity.linkedMetricId),
      ...(identity.evidenceType === 'metric' ? this.relationIds(identity.evidenceSourceId) : [])])]
    return ids.flatMap((id) => {
      const metric = liveMetrics.get(id)
      if (!metric) return []
      const rule = this.identityEvidenceRule(identity, 'metric', id)
      const unit = rule.thresholdUnit === 'minutes' ? 'min' : String(metric.unit ?? 'units')
      const sourceLogs = logs.filter((log) => (log.sourceType === 'metric' && log.sourceId === id) || log.note === 'metric:' + id)
      return [{
        id, title: String(metric.title ?? metric.name ?? 'Metric'),
        rule: rule.mode === 'threshold' ? 'Repeat · 1 rep / ' + rule.threshold + ' ' + unit : 'Once daily · 1 rep when tracked',
        current: rule.mode === 'threshold' ? Math.round(this.metricEvidenceAmount(id, date, rule) * 10) / 10 : this.metricHasEvidence(id, date) ? 1 : 0,
        unit: rule.mode === 'threshold' ? unit : 'tracked',
        dailyCap: rule.mode === 'threshold' ? rule.dailyCap : 1,
        todayReps: sourceLogs.filter((log) => dateValueKey(log.date) === date).length,
        weekReps: sourceLogs.filter((log) => String(dateValueKey(log.date) ?? '') >= week.startDate && String(dateValueKey(log.date) ?? '') <= date).length
      }]
    })
  }

  getIdentityRepProgress(identityId: string, date = localDateKey()): {
    current: number
    threshold: number
    remaining: number
    progress: number
    todayReps: number
    dailyCap: number
    unit: string
  } | undefined {
    const identity = this.get('identityVotes', identityId)
    if (!identity) return undefined
    const metricIds = Array.isArray(identity.metricIds) ? identity.metricIds.map(String) : []
    const thresholdSources = metricIds.map((metricId) => ({ metricId, rule: this.identityEvidenceRule(identity, 'metric', metricId) }))
      .filter(({ rule }) => rule.mode === 'threshold')
      .sort((left, right) => Number(right.metricId === this.configuredWorkMetricId()) - Number(left.metricId === this.configuredWorkMetricId()))
    const source = thresholdSources[0]
    if (!source) return undefined
    const amount = this.metricEvidenceAmount(source.metricId, date, source.rule)
    const todayReps = Math.min(source.rule.dailyCap, Math.floor(amount / source.rule.threshold))
    const atCap = todayReps >= source.rule.dailyCap
    const current = atCap ? source.rule.threshold : amount % source.rule.threshold
    const remaining = atCap ? 0 : Math.max(0, source.rule.threshold - current)
    return {
      current: Math.round(current * 10) / 10,
      threshold: source.rule.threshold,
      remaining: Math.round(remaining * 10) / 10,
      progress: atCap ? 100 : Math.min(100, Math.max(0, Math.round(current / source.rule.threshold * 1000) / 10)),
      todayReps,
      dailyCap: source.rule.dailyCap,
      unit: source.rule.thresholdUnit === 'minutes' ? 'min' : String(this.exportPreset().metrics.find((metric) => metric.id === source.metricId)?.unit ?? 'units')
    }
  }

  private castLinkedIdentityEvidence(type: string, sourceId: string, date = localDateKey()): void {
    if (type === 'metric') return this.reconcileMetricIdentityEvidence(sourceId, date)
    for (const definition of this.linkedIdentities(type, sourceId, date)) {
      this.reconcileIdentityEvidenceCount(definition, type, sourceId, date, 1)
    }
  }

  private identityTracksEvidenceOn(identity: EntityRecord, date: string): boolean {
    const evidenceDate = dateValueKey(date)
    const trackFrom = dateValueKey(identity.trackFrom)
    const trackUntil = dateValueKey(identity.trackUntil)
    if (!evidenceDate) return false
    return (!trackFrom || evidenceDate >= trackFrom) && (!trackUntil || evidenceDate <= trackUntil)
  }

  castResistanceIdentityEvidence(resistanceId: string, date = localDateKey(), identityVoteId = PRODUCTIVITY_IDENTITY_ID): EntityRecord | undefined {
    const sourceId = resistanceId.trim()
    if (!sourceId) throw new Error('Resistance evidence requires an encounter ID.')
    const definitionId = identityVoteId.trim()
    if (!definitionId) return undefined
    const identity = this.get('identityVotes', definitionId) ?? this.getWorkspaceRecord('db_identity_votes', definitionId)
    if (!identity || identity.active === false || String(identity.status ?? 'Active') === 'Paused' || !this.identityTracksEvidenceOn(identity, date)) return undefined
    this.reconcileIdentityEvidenceCount(identity, 'resistance', sourceId, date, 1)
    return this.list('identityVoteLogs').find((log) =>
      log.completed === true
      && String(log.definitionId) === definitionId
      && dateValueKey(log.date) === date
      && String(log.sourceType ?? '') === 'resistance'
      && String(log.sourceId ?? '') === sourceId
    )
  }

  analyzeMetricOscillation(
    metricId: string,
    rangeDays = 90,
    date = localDateKey()
  ): OscillationAnalysis {
    const preset = this.exportPreset()
    const metric = preset.metrics.find((item) => item.id === metricId)
    const floor = preset.floors.find((item) => item.metricId === metricId && item.active)
    if (!metric || !floor) throw new Error('The selected metric requires an active floor.')
    return analyzeOscillation(
      metric,
      floor,
      this.list('observations') as MetricObservation[],
      this.list('driftEvents').map((item) => ({
        date: String(item.date),
        type: String(item.type),
        severity: item.severity ? String(item.severity) : undefined,
        note: item.note ? String(item.note) : undefined
      })),
      this.list('recoveryLogs').map((item) => ({
        date: String(item.date),
        prescription: item.prescription ? String(item.prescription) : undefined,
        recoveryPrescription: item.recoveryPrescription ? String(item.recoveryPrescription) : undefined
      })),
      date,
      rangeDays
    )
  }

  evaluateWorkspaceFormula(ast: FormulaNode, context: Record<string, unknown>): unknown {
    return evaluateFormula(ast, context)
  }

  runAutomations(
    triggerType: string,
    payload: Record<string, unknown>,
    dryRun = false
  ): EntityRecord[] {
    const definitions = this.list('automations')
      .map((item) => automationDefinitionSchema.parse(item))
      .filter((item) => item.active && item.trigger.type === triggerType)
      .sort((a, b) => b.priority - a.priority)
    const results: EntityRecord[] = []
    for (const definition of definitions) {
      const conditionPassed = definition.conditions.every((condition) => {
        const field = String(condition.field ?? '')
        const operator = String(condition.operator ?? 'equals')
        const expected = condition.value
        const actual = payload[field]
        if (operator === 'equals') return actual === expected
        if (operator === 'not_equals') return actual !== expected
        if (operator === 'truthy') return Boolean(actual)
        if (operator === 'greater_than') return Number(actual) > Number(expected)
        if (operator === 'less_than') return Number(actual) < Number(expected)
        return false
      })
      if (!conditionPassed) continue
      const idempotencyKey = `${definition.id}:${triggerType}:${String(payload.id ?? payload.date ?? JSON.stringify(payload))}`
      if (!dryRun && this.get('automationRuns', idempotencyKey)) continue
      const planned = definition.actions.map((action) => ({ type: action.type, config: action.config }))
      if (!dryRun) {
        try {
          for (const action of definition.actions) {
            if (action.type === 'create_record') {
              this.saveWorkspaceRecord(String(action.config.databaseId), {
                id: String(action.config.id ?? `auto_${crypto.randomUUID()}`),
                ...(action.config.values as Record<string, unknown> ?? {}),
                ...(action.config.copyPayload === true ? payload : {})
              })
            } else if (action.type === 'update_record') {
              const databaseId = String(action.config.databaseId)
              const recordId = String(action.config.recordId ?? payload.id)
              const current = this.getWorkspaceRecord(databaseId, recordId)
              if (!current) throw new Error(`Automation target ${databaseId}:${recordId} was not found.`)
              this.saveWorkspaceRecord(databaseId, {
                ...current,
                ...(action.config.values as Record<string, unknown> ?? {})
              })
            } else if (action.type === 'log_drift') {
              this.upsert('driftEvents', {
                id: `automation_drift_${definition.id}_${Date.now()}`,
                date: String(payload.date ?? localDateKey()),
                type: String(action.config.driftType ?? 'automation'),
                severity: String(action.config.severity ?? 'medium'),
                note: String(action.config.note ?? definition.name)
              })
            } else if (action.type === 'award_reward') {
              // Retained as a readable legacy automation action, but no longer
              // mints currency outside the canonical progression sources.
            }
          }
          results.push(this.upsert('automationRuns', {
            id: idempotencyKey,
            automationId: definition.id,
            triggerType,
            payload,
            planned,
            status: 'completed'
          }))
        } catch (error) {
          if (definition.disableOnError) this.upsert('automations', { ...definition, active: false })
          results.push(this.upsert('automationRuns', {
            id: idempotencyKey,
            automationId: definition.id,
            triggerType,
            payload,
            planned,
            status: 'failed',
            error: error instanceof Error ? error.message : String(error)
          }))
        }
      } else {
        results.push({ id: idempotencyKey, automationId: definition.id, triggerType, planned, status: 'dry_run' })
      }
    }
    return results
  }

  private validateDefinitionReferences(entity: AppEntity, record: EntityRecord): void {
    const requireRecord = (targetEntity: AppEntity, id: unknown, field: string): void => {
      if (typeof id === 'string' && id && !this.get(targetEntity, id)) {
        throw new Error(`${entity}.${field} references missing ${targetEntity} record "${id}".`)
      }
    }

    if (['metrics', 'identityVotes', 'standards', 'missionTemplates'].includes(entity)) {
      requireRecord('domains', record.domainId, 'domainId')
    }
    if (entity === 'floors') requireRecord('metrics', record.metricId, 'metricId')
    if (entity === 'identityVotes' && record.linkedMetricId) {
      requireRecord('metrics', record.linkedMetricId, 'linkedMetricId')
    }
    if (entity === 'missionTemplates' && record.triggerMetricId) {
      requireRecord('metrics', record.triggerMetricId, 'triggerMetricId')
    }
    if (entity === 'levels') {
      for (const condition of (record.requiredConditions ?? []) as Array<Record<string, unknown>>) {
        requireRecord('metrics', condition.metricId, 'requiredConditions.metricId')
      }
    }
    if (entity === 'dashboardWidgets') {
      if (record.metricId) requireRecord('metrics', record.metricId, 'metricId')
      if (record.floorId) requireRecord('floors', record.floorId, 'floorId')
    }
    if (entity === 'rules') {
      for (const metricId of ruleMetricIds(record.condition)) {
        requireRecord('metrics', metricId, 'condition.metricId')
      }
    }
  }

  remove(entity: AppEntity, id: string): void {
    if (['rewardEvents', 'levelEpochs', 'weekGameResults', 'identityRepDebt'].includes(entity)) {
      throw new Error('Progression history is immutable; use a correction instead.')
    }
    const godModeRunning = (entity === 'activityRules' || entity === 'workspaceRecords') && this.isGodModeEnforced()
    if (godModeRunning && entity === 'activityRules') throw new Error('GOD MODE cannot change Activity Rules. Stop or complete the session first.')
    if (godModeRunning && entity === 'workspaceRecords' && this.get('workspaceRecords', id)?.databaseId === 'db_time_labels') {
      throw new Error('GOD MODE cannot change Time Labels. Stop or complete the session first.')
    }
    this.validateDefinitionRemoval(entity, id)
    if (entity === 'metrics') this.archiveWorkspaceRecord('db_metrics', id)
    if (entity === 'workspaceRecords') {
      const wrapper = this.get('workspaceRecords', id)
      if (wrapper?.databaseId === 'db_metrics') this.archiveWorkspaceRecord('db_metrics', id.slice('db_metrics:'.length))
    }
    if (entity === 'observations') {
      const observation = this.get('observations', id)
      if (observation) {
        const date = String(observation.date)
        const metricId = String(observation.metricId)
        const linkedLogs = this.list('identityVoteLogs').filter((log) =>
          log.date === date && log.note === `metric:${metricId}`
        )
        for (const log of linkedLogs) {
          this.reverseIdentityEvidenceLog(log, 'The linked metric observation was removed.')
        }
      }
    }
    const table = ENTITY_TABLES[entity]
    const removedCompanyObservation = entity === 'observations' && !this.companyApplying ? this.get('observations', id) : undefined
    this.db.prepare(`DELETE FROM ${table} WHERE id = ?`).run(id)
    if (removedCompanyObservation && isCompanyRecord(this.getWorkspaceRecord('db_metrics', String(removedCompanyObservation.metricId)))) this.recordCompanyEvent('observation_delete', 'observations', id, null)
    if (!NON_AUDITED_ENTITIES.has(entity)) this.audit('entity_remove', { entity, id })
  }

  resetTrackedStats(): void {
    this.db.exec('BEGIN IMMEDIATE')
    try {
      for (const entity of ['observations', 'floorSnapshots', 'identityVoteLogs', 'habitLogs', 'rewards', 'dailySessions', 'dailyReviews', 'weeklyReviews', 'recoveryLogs', 'resistanceLogs', 'driftEvents'] as AppEntity[]) {
        this.db.exec(`DELETE FROM ${ENTITY_TABLES[entity]}`)
      }
      this.db.exec('DELETE FROM rule_evaluations')
      this.setSetting('current_level', '0')
      this.db.exec('COMMIT')
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
    this.audit('tracked_stats_reset', {})
  }

  private validateDefinitionRemoval(entity: AppEntity, id: string): void {
    const references: string[] = []
    const findReferences = (source: AppEntity, predicate: (record: EntityRecord) => boolean): void => {
      for (const record of this.list(source).filter(predicate)) references.push(`${source}:${record.id}`)
    }

    if (entity === 'domains') {
      findReferences('metrics', (record) => record.domainId === id)
      findReferences('identityVotes', (record) => record.domainId === id)
      findReferences('standards', (record) => record.domainId === id)
      findReferences('missionTemplates', (record) => record.domainId === id)
    }
    if (entity === 'metrics') {
      findReferences('floors', (record) => record.metricId === id)
      findReferences('identityVotes', (record) => record.linkedMetricId === id)
      findReferences('missionTemplates', (record) => record.triggerMetricId === id)
      findReferences('levels', (record) =>
        ((record.requiredConditions ?? []) as Array<Record<string, unknown>>).some(
          (condition) => condition.metricId === id
        )
      )
      findReferences('dashboardWidgets', (record) => record.metricId === id)
      findReferences('rules', (record) => ruleMetricIds(record.condition).includes(id))
    }
    if (entity === 'floors') {
      findReferences('dashboardWidgets', (record) => record.floorId === id)
    }
    if (references.length) {
      throw new Error(`Cannot remove ${entity} record "${id}"; referenced by ${references.join(', ')}.`)
    }
  }

  getSetting(key: string): string | undefined {
    const row = this.db.prepare('SELECT value FROM app_settings WHERE key = ?').get(key) as { value: string } | undefined
    return row?.value
  }

  getSettings(): Record<string, string> {
    const rows = this.db.prepare('SELECT key, value FROM app_settings').all() as Array<{ key: string; value: string }>
    return Object.fromEntries(rows.map((row) => [row.key, row.value]))
  }

  setSetting(key: string, value: string): void {
    if (key === 'time_tracking_settings_v1' && this.isGodModeEnforced()) {
      const activeFocus = this.activeFocusSession()
      const sessionGodMode = activeFocus?.status === 'running' && activeFocus.godMode === true
      let before: Partial<TimeTrackingSettings>
      let after: Partial<TimeTrackingSettings>
      try {
        before = JSON.parse(this.getSetting(key) ?? '{}') as Partial<TimeTrackingSettings>
        after = JSON.parse(value) as Partial<TimeTrackingSettings>
      } catch {
        throw new Error('GOD MODE cannot replace Time Tracking settings. Stop or complete the session first.')
      }
      const beforeNonFocus = Array.isArray(before.nonFocusLabelIds) ? [...before.nonFocusLabelIds].sort() : []
      const afterNonFocus = Array.isArray(after.nonFocusLabelIds) ? [...after.nonFocusLabelIds].sort() : []
      const beforeDifficulty = [1, 2, 3].includes(Number(before.godModeExitDifficulty)) ? Number(before.godModeExitDifficulty) : 1
      const afterDifficulty = [1, 2, 3].includes(Number(after.godModeExitDifficulty)) ? Number(after.godModeExitDifficulty) : 1
      if (after.watcherEnabled === false || (sessionGodMode && after.trackingPaused === true) || afterDifficulty !== beforeDifficulty || JSON.stringify(beforeNonFocus) !== JSON.stringify(afterNonFocus)) {
        throw new Error('GOD MODE cannot weaken Time Tracking settings. Stop or complete the session first.')
      }
    }
    this.db
      .prepare('INSERT INTO app_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value')
      .run(key, value)
  }

  deleteSetting(key: string): void {
    this.db.prepare('DELETE FROM app_settings WHERE key = ?').run(key)
  }

  saveSecret(key: string, encrypted: Buffer): void {
    this.db
      .prepare(
        'INSERT INTO integration_secrets(key, encrypted_value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET encrypted_value = excluded.encrypted_value, updated_at = excluded.updated_at'
      )
      .run(key, encrypted, now())
  }

  getSecret(key: string): Buffer | undefined {
    const row = this.db.prepare('SELECT encrypted_value FROM integration_secrets WHERE key = ?').get(key) as
      | { encrypted_value: Uint8Array }
      | undefined
    return row ? Buffer.from(row.encrypted_value) : undefined
  }

  deleteSecret(key: string): void {
    this.db.prepare('DELETE FROM integration_secrets WHERE key = ?').run(key)
  }

  private canonicalizePreset(input: PresetPack): PresetPack {
    const parsed = presetPackSchema.parse(input)
    return presetPackSchema.parse({
      ...parsed,
      levels: [],
      missions: [],
      identityVotes: parsed.identityVotes
        .filter((identity) => (identity.metricIds?.length ?? 0) > 0 || Boolean(identity.linkedMetricId))
        .map((identity) => ({
          ...identity,
          evidenceType: identity.linkedMetricId ? 'metric' : identity.evidenceType === 'metric' ? 'metric' : undefined,
          evidenceSourceId: identity.linkedMetricId ?? (identity.evidenceType === 'metric' ? identity.evidenceSourceId : undefined),
          projectIds: [],
          taskIds: [],
          habitIds: [],
          recoveryMethodIds: [],
          workflowStepIds: []
        })),
      rules: parsed.rules.filter((rule) => !RETIRED_RULE_ACTION_TYPES.has(rule.actionType)),
      dashboardWidgets: parsed.dashboardWidgets.filter((widget) => !RETIRED_DASHBOARD_WIDGET_TYPES.has(widget.type))
    })
  }

  importPreset(input: PresetPack): PresetPack {
    const pack = this.canonicalizePreset(input)
    this.db.exec('BEGIN IMMEDIATE')
    try {
      for (const entity of DEFINITION_ENTITIES) {
        this.db.exec(`DELETE FROM ${ENTITY_TABLES[entity]}`)
      }
      const groups: Array<[AppEntity, EntityRecord[]]> = [
        ['domains', pack.domains],
        ['metrics', pack.metrics],
        ['floors', pack.floors],
        ['levels', pack.levels],
        ['identityVotes', pack.identityVotes],
        ['standards', pack.standards],
        ['missionTemplates', pack.missions],
        ['dashboardWidgets', pack.dashboardWidgets],
        ['protocols', pack.protocols],
        ['rules', pack.rules],
        ['browserRules', pack.browserRules]
      ]
      for (const [entity, records] of groups) {
        for (const record of records) this.upsert(entity, record as EntityRecord)
      }
      const timestamp = now()
      this.db.prepare('UPDATE preset_packs SET active = 0').run()
      this.db
        .prepare(
          `INSERT INTO preset_packs(id, name, data_json, active, created_at, updated_at)
           VALUES (?, ?, ?, 1, ?, ?)
           ON CONFLICT(id) DO UPDATE SET name = excluded.name, data_json = excluded.data_json, active = 1, updated_at = excluded.updated_at`
        )
        .run(pack.id, pack.name, JSON.stringify(pack), timestamp, timestamp)
      this.setSetting('active_preset_id', pack.id)
      this.db.exec('COMMIT')
      return pack
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  exportPreset(): PresetPack {
    const activeId = this.getSetting('active_preset_id') ?? defaultPreset.id
    const row = this.db.prepare('SELECT data_json FROM preset_packs WHERE id = ?').get(activeId) as
      | { data_json: string }
      | undefined
    const metadata = row ? (JSON.parse(row.data_json) as PresetPack) : defaultPreset
    return presetPackSchema.parse({
      ...metadata,
      domains: this.list('domains'),
      metrics: this.list('metrics'),
      floors: this.list('floors'),
      levels: this.list('levels'),
      identityVotes: this.list('identityVotes'),
      standards: this.list('standards'),
      missions: this.list('missionTemplates'),
      dashboardWidgets: this.list('dashboardWidgets'),
      protocols: this.list('protocols'),
      rules: this.list('rules'),
      browserRules: this.list('browserRules')
    })
  }

  private liveMetricDefinitions(
    preset = this.exportPreset(),
    workspaceMetricRecords = this.listWorkspaceRecords('db_metrics')
  ): MetricDefinition[] {
    const byId = new Map<string, MetricDefinition>(preset.metrics.map((metric) => [metric.id, metric]))
    for (const record of workspaceMetricRecords) {
      const id = String(record.id)
      const fallback = byId.get(id)
      byId.set(id, {
        id,
        domainId: String(record.domainId ?? fallback?.domainId ?? 'custom'),
        name: String(record.title ?? record.name ?? fallback?.name ?? id),
        description: String(record.description ?? fallback?.description ?? ''),
        unit: String(record.unit ?? fallback?.unit ?? ''),
        valueType: (record.valueType ?? fallback?.valueType ?? 'number') as MetricDefinition['valueType'],
        direction: (record.direction ?? fallback?.direction ?? 'higher_better') as MetricDefinition['direction'],
        aggregation: (record.aggregation ?? fallback?.aggregation ?? 'sum') as MetricDefinition['aggregation'],
        inputFrequency: (record.inputFrequency ?? fallback?.inputFrequency ?? 'daily') as MetricDefinition['inputFrequency'],
        requiredForDayClose: Boolean(record.requiredForDayClose ?? fallback?.requiredForDayClose ?? false),
        showInTodayOutput: typeof record.showInTodayOutput === 'boolean' ? record.showInTodayOutput : fallback?.showInTodayOutput,
        showInDailyScorecard: typeof record.showInDailyScorecard === 'boolean' ? record.showInDailyScorecard : fallback?.showInDailyScorecard,
        targetMin: typeof record.targetMin === 'number' ? record.targetMin : fallback?.targetMin,
        targetMax: typeof record.targetMax === 'number' ? record.targetMax : fallback?.targetMax,
        energyMode: (record.energyMode ?? fallback?.energyMode) as MetricDefinition['energyMode'],
        energyCostPerUnit: typeof record.energyCostPerUnit === 'number' ? record.energyCostPerUnit : fallback?.energyCostPerUnit,
        intensityZone: typeof record.intensityZone === 'number' ? record.intensityZone : fallback?.intensityZone,
        active: String(record.status ?? 'Active') !== 'Paused' && record.active !== false
      })
    }
    return [...byId.values()]
  }

  getOutputSummary(date = localDateKey(), excludeAutomaticFocusEvidence = false): DashboardOutputSummary {
    const preset = this.exportPreset()
    const workspaceMetricRecords = this.listWorkspaceRecords('db_metrics')
    const liveMetrics = this.liveMetricDefinitions(preset, workspaceMetricRecords)
    const observations = (this.list('observations') as MetricObservation[])
      .filter((observation) => !excludeAutomaticFocusEvidence || !(
        observation.source === 'focus_hud'
        || (observation.source === 'time_tracking' && observation.id === `focus_sessions_${observation.date}`)
      ))
    const habitLogs = this.list('habitLogs')
    const dateRange = (endDate: string, days: number): string[] => Array.from({ length: days }, (_, index) => {
      const cursor = new Date(`${endDate}T00:00:00Z`)
      cursor.setUTCDate(cursor.getUTCDate() - (days - 1 - index))
      return localDateKey(cursor)
    })
    const liveMetricValue = (metricId: string, targetDate: string): number => {
      const metric = liveMetrics.find((item) => item.id === metricId)
      if (!metric) return 0
      const windowDays = metric.inputFrequency === 'weekly' ? 7 : metric.inputFrequency === 'monthly' ? 30 : 1
      const valueDates = metric.inputFrequency === 'weekly'
        ? Array.from({ length: 7 }, (_, index) => this.addDays(this.floorPeriodStart(targetDate, 'weekly'), index)).filter((day) => day <= targetDate)
        : dateRange(targetDate, windowDays)
      const values = valueDates
        .map((day) => this.dailyMetricValue(metricId, day, liveMetrics, observations))
        .filter((value): value is number => value !== null)
      if (metric.inputFrequency === 'on_demand') return values.at(-1) ?? 0
      if (metric.aggregation === 'sum') return values.reduce((sum, value) => sum + value, 0)
      if (metric.aggregation === 'average') return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0
      if (metric.aggregation === 'count_true') return values.filter(Boolean).length
      if (metric.aggregation === 'percent_true') return values.length ? values.filter(Boolean).length / values.length * 100 : 0
      if (metric.aggregation === 'min') return values.length < valueDates.length ? 0 : Math.min(...values)
      if (metric.aggregation === 'max') return Math.max(0, ...values)
      return values.at(-1) ?? 0
    }
    const outputFloorLiveValue = (definition: FloorDefinition, targetDate: string): number => {
      const sourceValue = this.floorSourceValue(definition, targetDate, preset, observations, habitLogs, false)
      if (sourceValue !== null) return sourceValue
      if (definition.complianceOperator === '<=') {
        const confirmed = Number(definition.confirmedFloor ?? definition.manualFloor ?? definition.desiredFloor)
        return Math.max(confirmed, definition.desiredFloor) + Math.max(1, Math.abs(definition.desiredFloor - confirmed))
      }
      return 0
    }
    return calculateDashboardOutput({ preset, liveMetrics, workspaceMetricRecords, date, floorLiveValue: outputFloorLiveValue, liveMetricValue })
  }

  logObservation(input: Omit<MetricObservation, 'createdAt' | 'updatedAt'>): MetricObservation {
    const observationDate = input.date || localDateKey()
    const numericValue = input.metricId === 'body_fat_percent' && typeof input.numericValue === 'number'
      ? Math.min(100, Math.max(0, input.numericValue))
      : FITNESS_INPUT_METRICS.has(input.metricId) && typeof input.numericValue === 'number'
        ? Math.max(0, input.numericValue)
      : input.numericValue
    const observation: MetricObservation = {
      ...input,
      date: observationDate,
      numericValue,
      createdAt: now(),
      updatedAt: now()
    }
    const saved = this.upsert('observations', observation as EntityRecord) as MetricObservation
    if (FITNESS_INPUT_METRICS.has(input.metricId)) this.recalculateFitness(observationDate)
    const metricHasProof = saved.booleanValue === true || Number(saved.numericValue ?? 0) > 0 || (saved.textValue !== null && saved.textValue !== undefined && String(saved.textValue).trim().length > 0)
    if (metricHasProof) this.castLinkedIdentityEvidence('metric', input.metricId, observationDate)
    this.applyFloorEvidenceRewards(input.metricId, observationDate)
    this.applyConfiguredRules(observationDate)
    this.applyDailyCompletionRewards(observationDate, [input.metricId, ...(FITNESS_INPUT_METRICS.has(input.metricId) ? ['calorie_deficit'] : [])])
    return saved
  }

  private sleepLogFromRow(row: Record<string, unknown>): SleepLog {
    return {
      id: String(row.id),
      date: String(row.date),
      bedtime: String(row.bedtime),
      wakeTime: String(row.wake_time),
      timeInBedMinutes: Number(row.time_in_bed_minutes),
      sleepMinutes: Number(row.sleep_minutes),
      awakeMinutes: Number(row.awake_minutes),
      sleepScore: row.sleep_score === null ? null : Number(row.sleep_score),
      remMinutes: row.rem_minutes === null ? null : Number(row.rem_minutes),
      deepMinutes: row.deep_minutes === null ? null : Number(row.deep_minutes),
      awakenings: row.awakenings === null ? null : Number(row.awakenings),
      notes: String(row.notes ?? ''),
      createdAt: String(row.created_at),
      updatedAt: String(row.updated_at)
    }
  }

  getSleepOverview(date = localDateKey()): SleepOverview {
    const selectedDate = dateValueKey(date) ?? localDateKey()
    const rows = this.db.prepare('SELECT * FROM sleep_logs WHERE date <= ? ORDER BY date DESC LIMIT 14').all(selectedDate) as Record<string, unknown>[]
    const recent = rows.map((row) => this.sleepLogFromRow(row))
    const current = recent.find((entry) => entry.date === selectedDate) ?? null
    const weekStart = addDateKeyDays(selectedDate, -6)
    const week = recent.filter((entry) => entry.date >= weekStart)
    const average = (values: Array<number | null>): number | null => {
      const present = values.filter((value): value is number => value !== null && Number.isFinite(value))
      return present.length ? Math.round(present.reduce((sum, value) => sum + value, 0) / present.length) : null
    }
    return {
      date: selectedDate,
      today: localDateKey(),
      current,
      recent,
      averages7d: {
        sleepMinutes: average(week.map((entry) => entry.sleepMinutes)),
        sleepScore: average(week.map((entry) => entry.sleepScore)),
        remMinutes: average(week.map((entry) => entry.remMinutes)),
        deepMinutes: average(week.map((entry) => entry.deepMinutes))
      }
    }
  }

  saveSleepLog(input: SleepLogInput): SleepOverview {
    const date = dateValueKey(input.date)
    if (!date) throw new Error('Choose a valid wake date.')
    const bedtime = new Date(input.bedtime)
    const wakeTime = new Date(input.wakeTime)
    if (!Number.isFinite(bedtime.getTime()) || !Number.isFinite(wakeTime.getTime())) throw new Error('Enter a valid bedtime and wake time.')
    const timeInBedMinutes = Math.round((wakeTime.getTime() - bedtime.getTime()) / 60_000)
    if (timeInBedMinutes <= 0 || timeInBedMinutes > 24 * 60) throw new Error('Wake time must be after bedtime and within 24 hours.')

    const boundedInteger = (value: number | null | undefined, name: string, max?: number): number | null => {
      if (value === null || value === undefined || Number.isNaN(value)) return null
      if (!Number.isFinite(value) || value < 0 || (max !== undefined && value > max)) throw new Error(`${name} is outside its valid range.`)
      return Math.round(value)
    }
    const awakeMinutes = boundedInteger(input.awakeMinutes, 'Awake time', timeInBedMinutes - 1) ?? 0
    const sleepMinutes = timeInBedMinutes - awakeMinutes
    const sleepScore = boundedInteger(input.sleepScore, 'Sleep score', 100)
    const remMinutes = boundedInteger(input.remMinutes, 'REM sleep', sleepMinutes)
    const deepMinutes = boundedInteger(input.deepMinutes, 'Deep sleep', sleepMinutes)
    const awakenings = boundedInteger(input.awakenings, 'Awakenings')
    if ((remMinutes ?? 0) + (deepMinutes ?? 0) > sleepMinutes) throw new Error('REM and deep sleep cannot exceed total sleep.')

    const existing = this.db.prepare('SELECT id, observation_id, created_at FROM sleep_logs WHERE date = ?').get(date) as { id: string; observation_id: string; created_at: string } | undefined
    const existingObservation = this.observationFor('sleep_hours', date)
    const id = existing?.id ?? input.id?.trim() ?? `sleep_${date}`
    const observationId = existing?.observation_id ?? existingObservation?.id ?? `sleep_tracker_${date}_sleep_hours`
    const timestamp = now()
    this.db.prepare(`
      INSERT INTO sleep_logs(
        id, date, bedtime, wake_time, time_in_bed_minutes, sleep_minutes, awake_minutes,
        sleep_score, rem_minutes, deep_minutes, awakenings, notes, observation_id, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(date) DO UPDATE SET
        bedtime = excluded.bedtime,
        wake_time = excluded.wake_time,
        time_in_bed_minutes = excluded.time_in_bed_minutes,
        sleep_minutes = excluded.sleep_minutes,
        awake_minutes = excluded.awake_minutes,
        sleep_score = excluded.sleep_score,
        rem_minutes = excluded.rem_minutes,
        deep_minutes = excluded.deep_minutes,
        awakenings = excluded.awakenings,
        notes = excluded.notes,
        observation_id = excluded.observation_id,
        updated_at = excluded.updated_at
    `).run(
      id, date, bedtime.toISOString(), wakeTime.toISOString(), timeInBedMinutes, sleepMinutes, awakeMinutes,
      sleepScore, remMinutes, deepMinutes, awakenings, String(input.notes ?? '').trim(), observationId,
      existing?.created_at ?? timestamp, timestamp
    )
    // Use the existing reward-aware metric path so Sleep floors, identities,
    // goals, and leveling all see the same canonical nightly value.
    this.logObservation({
      id: observationId,
      metricId: 'sleep_hours',
      date,
      numericValue: Number((sleepMinutes / 60).toFixed(2)),
      booleanValue: null,
      textValue: null,
      source: 'sleep_tracker'
    })
    return this.getSleepOverview(date)
  }

  removeSleepLog(id: string): SleepOverview {
    const existing = this.db.prepare('SELECT date, observation_id FROM sleep_logs WHERE id = ?').get(id) as { date: string; observation_id: string } | undefined
    if (!existing) return this.getSleepOverview()
    this.db.prepare('DELETE FROM sleep_logs WHERE id = ?').run(id)
    const observation = this.get('observations', existing.observation_id)
    if (observation?.source === 'sleep_tracker') this.remove('observations', existing.observation_id)
    return this.getSleepOverview(existing.date)
  }

  private fitnessProfile(): EntityRecord {
    return this.listWorkspaceRecords('db_fitness').find((record) => record.status !== 'Paused') ?? {
      id: 'fitness_profile_default',
      title: 'Default fitness profile',
      heightCm: 170,
      age: 21,
      sex: 'male',
      neatStepMultiplier: 0.05,
      baseNeat: 200,
      thermicFoodRatio: 0.1,
      targetDeficit: 700
    }
  }

  private observationFor(metricId: string, date: string): MetricObservation | undefined {
    return (this.list('observations') as MetricObservation[])
      .filter((item) => item.metricId === metricId && item.date === date)
      .sort((a, b) => String(b.updatedAt ?? b.createdAt ?? '').localeCompare(String(a.updatedAt ?? a.createdAt ?? '')))[0]
  }

  private numericObservation(metricId: string, date: string): number | null {
    const observation = this.observationFor(metricId, date)
    return typeof observation?.numericValue === 'number' ? observation.numericValue : null
  }

  private metricObservationNumber(observation: MetricObservation): number | null {
    if (typeof observation.numericValue === 'number') return observation.numericValue
    if (typeof observation.booleanValue === 'boolean') return observation.booleanValue ? 1 : 0
    return null
  }

  private positiveNumber(value: unknown, fallback: number): number {
    const parsed = Number(value)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback
  }

  private dailyMetricValue(
    metricId: string,
    date: string,
    metrics = this.exportPreset().metrics,
    observations = this.list('observations') as MetricObservation[]
  ): number | null {
    const metric = metrics.find((item) => item.id === metricId)
    if (isCompanyRecord(this.getWorkspaceRecord('db_metrics', metricId))) {
      const byContributor = new Map<string, { value: number; updatedAt: string }>()
      for (const item of observations.filter((entry) => entry.metricId === metricId && entry.date === date)) {
        const value = this.metricObservationNumber(item)
        if (value === null) continue
        const contributor = String((item as EntityRecord).contributorDeviceId ?? 'legacy')
        const updatedAt = String(item.updatedAt ?? item.createdAt ?? '')
        if (!byContributor.has(contributor) || updatedAt >= byContributor.get(contributor)!.updatedAt) byContributor.set(contributor, { value, updatedAt })
      }
      const values = [...byContributor.values()].map((item) => item.value)
      if (!values.length) return null
      if (metric?.aggregation === 'average') return values.reduce((sum, value) => sum + value, 0) / values.length
      if (metric?.aggregation === 'min') return Math.min(...values)
      if (metric?.aggregation === 'max') return Math.max(...values)
      if (metric?.aggregation === 'percent_true') return values.filter((value) => value >= 1).length / values.length * 100
      if (metric?.aggregation === 'count_true' || metric?.valueType === 'boolean') return values.filter((value) => value >= 1).length
      if (metric?.aggregation === 'last') return [...byContributor.values()].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))[0]!.value
      return values.reduce((sum, value) => sum + value, 0)
    }
    const values = observations
      .filter((item) => item.metricId === metricId && item.date === date)
      .map((item) => ({
        value: this.metricObservationNumber(item),
        updatedAt: String(item.updatedAt ?? item.createdAt ?? '')
      }))
      .filter((item): item is { value: number; updatedAt: string } => item.value !== null)
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    if (!values.length) return null

    // Trackables are edited as daily fields. When several sources wrote the same
    // metric/date, the newest field value is the canonical day value.
    if (!metric || ['sum', 'last', 'count_true', 'percent_true'].includes(metric.aggregation) || metric.valueType === 'boolean') {
      return values[0]!.value
    }
    if (metric.aggregation === 'average') {
      return values.reduce((sum, item) => sum + item.value, 0) / values.length
    }
    if (metric.aggregation === 'min') return Math.min(...values.map((item) => item.value))
    if (metric.aggregation === 'max') return Math.max(...values.map((item) => item.value))
    return values[0]!.value
  }

  private canonicalMetricObservations(
    metricIds: string[],
    dates: string[],
    metrics: MetricDefinition[],
    observations: MetricObservation[]
  ): MetricObservation[] {
    const result: MetricObservation[] = []
    for (const metricId of metricIds) {
      for (const date of dates) {
        const value = this.dailyMetricValue(metricId, date, metrics, observations)
        if (value === null) continue
        result.push({
          id: `canonical_${metricId}_${date}`,
          metricId,
          date,
          numericValue: value,
          booleanValue: null,
          textValue: null,
          source: 'canonical_daily',
          createdAt: `${date}T00:00:00.000Z`,
          updatedAt: `${date}T00:00:00.000Z`
        })
      }
    }
    return result
  }

  private addDays(date: string, days: number): string {
    const current = new Date(`${date}T00:00:00Z`)
    current.setUTCDate(current.getUTCDate() + days)
    return current.toISOString().slice(0, 10)
  }

  private floorPeriodStart(date: string, cadence: FloorDefinition['cadence'] = 'daily'): string {
    if (cadence === 'weekly') {
      return executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)).startDate
    }
    const current = new Date(`${date}T00:00:00Z`)
    if (cadence === 'monthly') {
      current.setUTCDate(1)
    }
    return current.toISOString().slice(0, 10)
  }

  private floorPeriodDays(cadence: FloorDefinition['cadence'] = 'daily'): number {
    if (cadence === 'weekly') return 7
    if (cadence === 'monthly') return 30
    return 1
  }

  private aggregatePeriodMetric(metric: MetricDefinition | undefined, values: Array<{ date: string; value: number }>): number | null {
    if (!values.length) return null
    const numbers = values.map((item) => item.value)
    if (metric?.valueType === 'boolean' || metric?.aggregation === 'count_true') return numbers.filter((value) => value >= 1).length
    if (metric?.aggregation === 'percent_true') return numbers.filter((value) => value >= 1).length / numbers.length * 100
    if (metric?.aggregation === 'average') return numbers.reduce((sum, value) => sum + value, 0) / numbers.length
    if (metric?.aggregation === 'min') return Math.min(...numbers)
    if (metric?.aggregation === 'max') return Math.max(...numbers)
    if (metric?.aggregation === 'last') return values.sort((a, b) => b.date.localeCompare(a.date))[0]?.value ?? null
    return numbers.reduce((sum, value) => sum + value, 0)
  }

  private periodizedFloorObservations(
    definition: FloorDefinition,
    canonicalObservations: MetricObservation[],
    metricDefinitions: MetricDefinition[],
    evaluationDate: string
  ): { definition: FloorDefinition; observations: MetricObservation[] } {
    const cadence = definition.cadence ?? 'daily'
    if (cadence === 'daily') return { definition, observations: canonicalObservations }

    const metricIds = definition.metricIds?.length ? definition.metricIds : [definition.metricId]
    const periodDays = this.floorPeriodDays(cadence)
    const periods = [...new Set(canonicalObservations.map((observation) => this.floorPeriodStart(observation.date, cadence)))]
      .filter((period) => period <= this.floorPeriodStart(evaluationDate, cadence))
      .sort((a, b) => a.localeCompare(b))
    const syntheticDateByPeriod = new Map(periods.map((period, index) => [period, this.addDays(evaluationDate, index - periods.length + 1)]))
    const observations: MetricObservation[] = []
    for (const metricId of metricIds) {
      const metric = metricDefinitions.find((item) => item.id === metricId)
      for (const period of periods) {
        const values = canonicalObservations
          .filter((observation) => observation.metricId === metricId && this.floorPeriodStart(observation.date, cadence) === period)
          .map((observation) => ({ date: observation.date, value: this.metricObservationNumber(observation) }))
          .filter((item): item is { date: string; value: number } => item.value !== null)
        const value = this.aggregatePeriodMetric(metric, values)
        const syntheticDate = syntheticDateByPeriod.get(period)
        if (value === null || !syntheticDate) continue
        observations.push({
          id: `period_${cadence}_${metricId}_${period}`,
          metricId,
          date: syntheticDate,
          numericValue: value,
          booleanValue: null,
          textValue: null,
          source: `canonical_${cadence}`,
          createdAt: `${syntheticDate}T00:00:00.000Z`,
          updatedAt: `${syntheticDate}T00:00:00.000Z`
        })
      }
    }

    return {
      definition: {
        ...definition,
        sampleWindowDays: Math.max(1, Math.ceil(definition.sampleWindowDays / periodDays)),
        flipWindowDays: Math.max(1, Math.ceil(definition.flipWindowDays / periodDays))
      },
      observations
    }
  }

  private floorSourceValue(
    definition: FloorDefinition,
    targetDate: string,
    preset = this.exportPreset(),
    observations = this.list('observations') as MetricObservation[],
    habitLogs = this.list('habitLogs'),
    respectTrackingWindow = true
  ): number | null {
    const inFloorWindow = (date: string): boolean =>
      date <= targetDate && (!respectTrackingWindow || ((!definition.trackFrom || date >= definition.trackFrom.slice(0, 10)) && (!definition.trackUntil || date <= definition.trackUntil.slice(0, 10))))
    const metricIds = definition.metricIds?.length ? definition.metricIds : [definition.metricId]
    const habitIds = definition.habitIds ?? []
    const cadence = definition.cadence ?? 'daily'
    const periodStart = this.floorPeriodStart(targetDate, cadence)
    const periodMatches = (date: string): boolean => cadence === 'daily' ? date === targetDate : this.floorPeriodStart(date, cadence) === periodStart
    const normalize = (value: number, target: number, lowerBetter = false): number =>
      Math.max(0, Math.min(100, lowerBetter ? target / Math.max(value, 0.0001) * 100 : value / Math.max(target, 0.0001) * 100))

    if (metricIds.length === 1 && habitIds.length === 0) {
      const metric = preset.metrics.find((item) => item.id === metricIds[0])
      if (cadence === 'daily') return this.dailyMetricValue(metricIds[0]!, targetDate, preset.metrics, observations)
      const dates = [...new Set(observations.filter((item) => item.metricId === metricIds[0] && inFloorWindow(item.date) && periodMatches(item.date)).map((item) => item.date))]
      const values = dates
        .map((date) => ({ date, value: this.dailyMetricValue(metricIds[0]!, date, preset.metrics, observations) }))
        .filter((item): item is { date: string; value: number } => item.value !== null)
      return this.aggregatePeriodMetric(metric, values)
    }

    const scores: number[] = []
    for (const metricId of metricIds) {
      const metric = preset.metrics.find((item) => item.id === metricId)
      const dates = cadence === 'daily'
        ? [targetDate]
        : [...new Set(observations.filter((item) => item.metricId === metricId && inFloorWindow(item.date) && periodMatches(item.date)).map((item) => item.date))]
      const values = dates
        .map((date) => ({ date, value: this.dailyMetricValue(metricId, date, preset.metrics, observations) }))
        .filter((item): item is { date: string; value: number } => item.value !== null)
      const value = cadence === 'daily' ? values[0]?.value ?? null : this.aggregatePeriodMetric(metric, values)
      if (value === null) continue
      const target = Number(definition.sourceTargets?.[metricId] ?? metric?.targetMax ?? metric?.targetMin ?? definition.desiredFloor ?? 1)
      scores.push(metric?.valueType === 'boolean' && cadence === 'daily' ? value * 100 : normalize(value, target, metric?.direction === 'lower_better'))
    }
    for (const habitId of habitIds) {
      const habit = this.get('habits', habitId) as HabitDefinition | undefined
      const logs = habitLogs.filter((item) => String(item.habitId) === habitId && inFloorWindow(String(item.date)) && periodMatches(String(item.date)) && item.eligible !== false && item.skipped !== true)
      if (!logs.length) continue
      const booleanValues: number[] = logs.filter((item) => typeof item.value === 'boolean').map((item) => item.value === true ? 1 : 0)
      const numericValues = logs.filter((item) => typeof item.value === 'number').map((item) => Number(item.value))
      if (booleanValues.length) scores.push(cadence === 'daily' ? booleanValues[0]! * 100 : normalize(booleanValues.reduce((sum, value) => sum + value, 0), Number(definition.sourceTargets?.[habitId] ?? habit?.target ?? habit?.minimum ?? 1)))
      else if (numericValues.length) scores.push(normalize(numericValues.reduce((sum, value) => sum + value, 0), Number(definition.sourceTargets?.[habitId] ?? habit?.target ?? habit?.minimum ?? 1)))
    }
    if (!scores.length) return null
    return definition.combineMode === 'minimum' ? Math.min(...scores) : scores.reduce((sum, score) => sum + score, 0) / scores.length
  }

  private floorEvaluationDate(definition: FloorDefinition, date: string): string {
    const trackUntil = definition.trackUntil?.slice(0, 10)
    return trackUntil && trackUntil < date ? trackUntil : date
  }

  private upsertFitnessDerived(metricId: string, date: string, value: number | null, precision = 1): void {
    const id = `fitness_${metricId}_${date}`
    if (value === null || !Number.isFinite(value)) {
      if (this.get('observations', id)) this.remove('observations', id)
      return
    }
    this.upsert('observations', {
      id,
      metricId,
      date,
      numericValue: Math.round(value * (10 ** precision)) / (10 ** precision),
      booleanValue: null,
      textValue: null,
      source: 'fitness_formula',
      createdAt: now(),
      updatedAt: now()
    })
  }

  private recalculateFitness(date: string): FitnessSummary {
    const summary = this.getFitnessSummary(date)
    this.upsertFitnessDerived('fitness_bmr', date, summary.bmr)
    this.upsertFitnessDerived('fitness_neat', date, summary.neat)
    this.upsertFitnessDerived('calorie_deficit', date, summary.deficit)
    this.upsertFitnessDerived('shoulder_width_to_waist_ratio', date, summary.shoulderWidthToWaistRatio, 3)
    return summary
  }

  getFitnessSummary(date = localDateKey()): FitnessSummary {
    const profile = this.fitnessProfile()
    const heightCm = Number(profile.heightCm ?? 170)
    const age = Number(profile.age ?? 21)
    const sex = String(profile.sex ?? 'male') === 'female' ? 'female' : 'male'
    const neatStepMultiplier = Number(profile.neatStepMultiplier ?? 0.05)
    const baseNeat = Number(profile.baseNeat ?? 200)
    const thermicFoodRatio = Number(profile.thermicFoodRatio ?? 0.1)
    const weightKg = this.numericObservation('body_weight_kg', date)
    const bodyFatPercent = this.numericObservation('body_fat_percent', date)
    const shoulderWidthCm = this.numericObservation('shoulder_width_cm', date)
    const waistCm = this.numericObservation('waist_circumference_cm', date)
    const shoulderWidthToWaistRatio = shoulderWidthCm === null || waistCm === null || waistCm <= 0
      ? null
      : shoulderWidthCm / waistCm
    const steps = this.numericObservation('fitness_steps', date)
    const calories = this.numericObservation('calories_intake', date)
    const burned = this.numericObservation('calories_burned', date)
    const protein = this.numericObservation('protein_grams', date)
    const bmr = weightKg === null ? null : (10 * weightKg) + (6.25 * heightCm) - (5 * age) + (sex === 'male' ? 5 : -161)
    const neat = steps === null ? null : steps * neatStepMultiplier + baseNeat
    const deficit = bmr === null || neat === null || calories === null || burned === null
      ? null
      : bmr + neat + burned + (calories * thermicFoodRatio) - calories
    const missingInputs = [
      ['weightKg', weightKg],
      ['steps', steps],
      ['calories', calories],
      ['burned', burned]
    ].filter(([, value]) => value === null).map(([name]) => String(name))
    return {
      date,
      heightCm,
      age,
      sex,
      weightKg,
      bodyFatPercent,
      shoulderWidthCm,
      waistCm,
      shoulderWidthToWaistRatio: shoulderWidthToWaistRatio === null ? null : Math.round(shoulderWidthToWaistRatio * 1000) / 1000,
      steps,
      calories,
      burned,
      protein,
      bmr: bmr === null ? null : Math.round(bmr * 10) / 10,
      neat: neat === null ? null : Math.round(neat * 10) / 10,
      deficit: deficit === null ? null : Math.round(deficit * 10) / 10,
      formula: `BMR (${sex}): 10*kg + 6.25*cm - 5*age ${sex === 'male' ? '+ 5' : '- 161'}; deficit = BMR + NEAT + Burned + Calories*${thermicFoodRatio} - Calories`,
      missingInputs
    }
  }

  applyMealEstimate(date: string, estimate: MealEstimateResponse, description?: string): MealEstimateResponse {
    const addMetric = (metricId: string, amount: number): void => {
      if (!Number.isFinite(amount) || amount <= 0) return
      const current = this.numericObservation(metricId, date) ?? 0
      this.logObservation({
        id: `fitness_ai_${metricId}_${date}`,
        metricId,
        date,
        numericValue: Math.round((current + amount) * 10) / 10,
        booleanValue: null,
        textValue: null,
        source: 'fitness_ai'
      })
    }
    const meals = estimate.meals?.length
      ? estimate.meals
      : [{
        name: estimate.items[0]?.name ? `Meal: ${estimate.items[0].name}` : 'AI meal estimate',
        description: description ?? estimate.notes,
        calories: estimate.calories,
        proteinGrams: estimate.proteinGrams,
        carbsGrams: estimate.carbsGrams,
        fatGrams: estimate.fatGrams,
        confidence: estimate.confidence,
        items: estimate.items,
        notes: estimate.notes
      }]
    meals.forEach((meal, index) => {
      this.saveWorkspaceRecord('db_meals', {
        id: `meal_${date}_${Date.now()}_${index}_${randomUUID().slice(0, 8)}`,
        title: meal.name.startsWith('Meal:') ? meal.name : `Meal: ${meal.name}`,
        status: 'Estimated',
        date,
        description: [meal.description, meal.notes, description].filter(Boolean).join('\n\n'),
        calories: meal.calories,
        proteinGrams: meal.proteinGrams,
        carbsGrams: meal.carbsGrams,
        fatGrams: meal.fatGrams,
        confidence: Math.round(meal.confidence * 100),
        source: estimate.source
      })
    })
    addMetric('calories_intake', estimate.calories)
    addMetric('protein_grams', estimate.proteinGrams)
    return estimate
  }

  private applyFloorEvidenceRewards(metricId: string, date: string): void {
    // Evidence remains available to promotion and identity calculations. It is
    // not a separate XP source in the simplified progression model.
    void metricId
    void date
  }

  private applyConfiguredRules(date: string): void {
    const rules = this.list('rules') as ConfigurableRule[]
    const observations = this.list('observations') as MetricObservation[]
    const matches = evaluateRules(rules, observations, date)
    for (const rule of matches) {
      // Retired rule actions remain readable in imported/history records, but
      // must never recreate the old Drift, Mission, or parallel reward ledgers.
      if (RETIRED_RULE_ACTION_TYPES.has(rule.actionType)) continue
      const previous = this.db
        .prepare(
          'SELECT evaluated_at FROM rule_evaluations WHERE rule_id = ? AND matched = 1 ORDER BY evaluated_at DESC LIMIT 1'
        )
        .get(rule.id) as { evaluated_at: string } | undefined
      const cooldownMs = rule.cooldownMinutes * 60_000
      if (previous && Date.now() - Date.parse(previous.evaluated_at) < cooldownMs) continue

      const evaluationId = randomUUID()
      this.db
        .prepare(
          'INSERT INTO rule_evaluations(id, rule_id, date, matched, action_json, evaluated_at) VALUES (?, ?, ?, 1, ?, ?)'
        )
        .run(evaluationId, rule.id, date, JSON.stringify(rule.actionConfig), now())

      if (rule.actionType === 'recovery_mode') {
        this.upsert('recoveryLogs', {
          id: `recovery_rule_${rule.id}_${date}`,
          date,
          source: 'rule',
          ruleId: rule.id,
          recoveryPrescription: String(rule.actionConfig.prescription ?? 'light_day'),
          prescription: String(rule.actionConfig.prescription ?? 'light_day'),
          checkComplete: false,
          reasons: [`Triggered by rule: ${rule.name}`]
        })
      }
    }
  }

  calculateFloors(date = localDateKey()): FloorCalculation[] {
    const definitions = this.exportPreset().floors.filter((floor) => floor.active)
    const observations = this.list('observations') as MetricObservation[]
    const habitLogs = this.list('habitLogs')
    const habits = new Map(this.list('habits').map((habit) => [habit.id, habit]))
    const metrics = new Map(this.exportPreset().metrics.map((metric) => [metric.id, metric]))
    const metricDefinitions = this.exportPreset().metrics
    const inFloorWindow = (definition: FloorDefinition, targetDate: string): boolean =>
      targetDate <= date && (!definition.trackFrom || targetDate >= definition.trackFrom.slice(0, 10)) && (!definition.trackUntil || targetDate <= definition.trackUntil.slice(0, 10))
    const results = definitions.map((definition) => {
      const evaluationDate = this.floorEvaluationDate(definition, date)
      const metricIds = definition.metricIds?.length ? definition.metricIds : [definition.metricId]
      const habitIds = definition.habitIds ?? []
      const scopedObservations = observations.filter((item) => inFloorWindow(definition, item.date))
      const scopedDates = Array.from(new Set(scopedObservations.filter((item) => metricIds.includes(item.metricId)).map((item) => item.date)))
      const canonicalObservations = this.canonicalMetricObservations(metricIds, scopedDates, metricDefinitions, scopedObservations)
      const periodized = this.periodizedFloorObservations(definition, canonicalObservations, metricDefinitions, evaluationDate)
      if (metricIds.length === 1 && habitIds.length === 0) return calculateFloor(periodized.definition, periodized.observations, evaluationDate)

      const dates = new Set<string>()
      periodized.observations.filter((item) => metricIds.includes(item.metricId)).forEach((item) => dates.add(item.date))
      habitLogs
        .filter((item) => habitIds.includes(String(item.habitId)) && inFloorWindow(definition, String(item.date)) && item.eligible !== false && item.skipped !== true)
        .forEach((item) => dates.add(String(item.date)))
      const normalize = (value: number, target: number, lowerBetter = false): number =>
        Math.max(0, Math.min(100, lowerBetter ? target / Math.max(value, 0.0001) * 100 : value / Math.max(target, 0.0001) * 100))
      const composite = [...dates].map((targetDate): MetricObservation => {
        const scores: number[] = []
        for (const metricId of metricIds) {
          const metric = metrics.get(metricId)
          const item = periodized.observations.find((candidate) => candidate.metricId === metricId && candidate.date === targetDate)
          if (!item) continue
          if (typeof item.booleanValue === 'boolean') scores.push(item.booleanValue ? 100 : 0)
          else if (typeof item.numericValue === 'number') {
            const target = Number(definition.sourceTargets?.[metricId] ?? metric?.targetMax ?? metric?.targetMin ?? 1)
            scores.push(normalize(item.numericValue, target, metric?.direction === 'lower_better'))
          }
        }
        for (const habitId of habitIds) {
          const habit = habits.get(habitId)
          const item = habitLogs.find((candidate) => candidate.habitId === habitId && candidate.date === targetDate && candidate.eligible !== false && candidate.skipped !== true)
          if (!item) continue
          if (typeof item.value === 'boolean') scores.push(item.value ? 100 : 0)
          else if (typeof item.value === 'number') {
            const target = Number(definition.sourceTargets?.[habitId] ?? habit?.target ?? habit?.minimum ?? 1)
            scores.push(normalize(item.value, target))
          }
        }
        const numericValue = scores.length
          ? definition.combineMode === 'minimum'
            ? Math.min(...scores)
            : scores.reduce((sum, score) => sum + score, 0) / scores.length
          : null
        return {
          id: `composite_${definition.id}_${targetDate}`,
          metricId: definition.metricId,
          date: targetDate,
          numericValue,
          booleanValue: null,
          textValue: null,
          source: 'composite_floor',
          createdAt: `${targetDate}T00:00:00.000Z`,
          updatedAt: `${targetDate}T00:00:00.000Z`
        }
      })
      return calculateFloor({ ...periodized.definition, currentFloorMethod: 'rolling_average' }, composite, evaluationDate)
    })
    return results
  }

  floorPromotionCandidates(date = localDateKey()) {
    const preset = this.exportPreset()
    const observations = this.list('observations') as MetricObservation[]
    const habitLogs = this.list('habitLogs')
    const evaluationDateByFloor = (floor: FloorDefinition): string => this.floorEvaluationDate(floor, date)
    const inFloorWindow = (floor: FloorDefinition, targetDate: string): boolean =>
      targetDate <= date && (!floor.trackFrom || targetDate >= floor.trackFrom.slice(0, 10)) && (!floor.trackUntil || targetDate <= floor.trackUntil.slice(0, 10))
    const dayDistance = (from: string, to: string): number =>
      Math.floor((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000)
    const floorValue = (floor: FloorDefinition, targetDate: string): number | null => {
      if (!inFloorWindow(floor, targetDate)) return null
      return this.floorSourceValue(floor, targetDate, preset, observations, habitLogs)
    }
    const meets = (floor: FloorDefinition, value: number, target: number): boolean =>
      floor.complianceOperator === '<=' ? value <= target : value >= target
    const countsAsPromotionRep = (floor: FloorDefinition, value: number, target: number): boolean => {
      const metricId = floor.metricIds?.[0] ?? floor.metricId
      const currentFloor = Number(floor.confirmedFloor ?? floor.manualFloor ?? 0)
      if (metricId === 'calorie_deficit' && currentFloor <= 0 && target > 0) return value > 0
      return meets(floor, value, target)
    }
    return preset.floors.filter((floor) => floor.active).flatMap((floor) => {
      const evaluationDate = evaluationDateByFloor(floor)
      const requiredReps = floor.promotionEvidenceReps ?? 5
      const values = Array.from(new Set([
        ...observations.filter((observation) => inFloorWindow(floor, observation.date)).map((observation) => observation.date),
        ...habitLogs.filter((log) => inFloorWindow(floor, String(log.date))).map((log) => String(log.date))
      ]))
        .map((targetDate) => floor.cadence === 'daily' ? targetDate : this.floorPeriodStart(targetDate, floor.cadence))
        .filter((targetDate, index, dates) => dates.indexOf(targetDate) === index)
        .filter((targetDate) => targetDate <= evaluationDate)
        .sort((a, b) => b.localeCompare(a))
        .map((targetDate) => floorValue(floor, targetDate))
        .filter((value): value is number => value !== null)
        .slice(0, requiredReps)
      const currentFloor = floor.confirmedFloor ?? floor.manualFloor ?? 0
      const step = floor.promotionStep ?? 0.5
      const activeStage = floor.activeStage ?? 0
      const configuredStage = floor.stages?.[activeStage]
      const stageAligned = configuredStage !== undefined && Math.abs(configuredStage.floor - currentFloor) < 0.0001
      const nextStage = stageAligned ? floor.stages?.[activeStage + 1] : undefined
      const activeRoof = stageAligned ? configuredStage.roof : currentFloor
      const average = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : currentFloor
      const suggestedFloor = nextStage?.floor ?? (floor.complianceOperator === '<='
        ? Math.max(0, (Math.ceil(average / step) - 1) * step)
        : (Math.floor(average / step) + 1) * step)
      const improves = floor.complianceOperator === '<=' ? suggestedFloor < currentFloor : suggestedFloor > currentFloor
      const consistent = values.every((value) => countsAsPromotionRep(floor, value, activeRoof))
      const metric = preset.metrics.find((item) => item.id === floor.metricId)
      const candidates: FloorPromotionCandidate[] = []
      const rejectedRaise = this.getSetting(`floor_promotion_rejected_${floor.id}`)
      if (values.length >= requiredReps && improves && consistent && rejectedRaise !== `${suggestedFloor}`) candidates.push({
        id: `promotion_${floor.id}_${suggestedFloor}`,
        kind: 'raise',
        floorId: floor.id,
        floorName: floor.name,
        metricName: metric?.name ?? floor.name,
        unit: metric?.unit ?? '',
        currentFloor,
        suggestedFloor,
        average,
        reps: values.length,
        requiredReps,
        reason: `${values.length}/${requiredReps} reps held the next-floor roof.`
      })
      const recentDays = Array.from({ length: 10 }, (_, index) => {
        const cursor = new Date(`${evaluationDate}T00:00:00Z`)
        cursor.setUTCDate(cursor.getUTCDate() - index)
        return localDateKey(cursor)
      })
      let misses = 0
      const missedValues: number[] = []
      for (const targetDate of recentDays) {
        const value = floorValue(floor, targetDate)
        const pending = value === null && dayDistance(targetDate, date) >= 0 && dayDistance(targetDate, date) < 3
        if (pending) continue
        if (value !== null && meets(floor, value, currentFloor)) break
        misses += 1
        if (value !== null) missedValues.push(value)
        if (misses >= 3) break
      }
      const previousStage = floor.stages?.[Math.max(0, activeStage - 1)]
      const suggestedDeload = previousStage?.floor ?? (floor.complianceOperator === '<=' ? currentFloor + step : Math.max(0, currentFloor - step))
      const deloads = floor.complianceOperator === '<=' ? suggestedDeload > currentFloor : suggestedDeload < currentFloor
      const rejectedDeload = this.getSetting(`floor_demotion_rejected_${floor.id}`)
      if (deloads && misses >= 3 && rejectedDeload !== `${suggestedDeload}`) candidates.push({
        id: `deload_${floor.id}_${suggestedDeload}`,
        kind: 'deload',
        floorId: floor.id,
        floorName: floor.name,
        metricName: metric?.name ?? floor.name,
        unit: metric?.unit ?? '',
        currentFloor,
        suggestedFloor: suggestedDeload,
        average: missedValues.length ? missedValues.reduce((sum, value) => sum + value, 0) / missedValues.length : 0,
        reps: misses,
        requiredReps: 3,
        reason: `${misses} scored misses in a row. Deload protects the floor instead of pretending.`
      })
      return candidates
    })
  }

  decideFloorPromotion(floorId: string, suggestedFloor: number, accept: boolean): void {
    const floor = this.get('floors', floorId)
    if (!floor) throw new Error('Floor not found.')
    const currentFloor = Number(floor.confirmedFloor ?? floor.manualFloor ?? 0)
    const isRaise = floor.complianceOperator === '<=' ? suggestedFloor < currentFloor : suggestedFloor > currentFloor
    if (accept) {
      const activeStage = Number(floor.activeStage ?? 0)
      const stages = Array.isArray(floor.stages) ? floor.stages as Array<{ floor: number; roof: number }> : []
      const stageIndex = Math.max(0, Math.min(stages.length - 1, activeStage + (isRaise ? 1 : -1)))
      const nextStage = stages[stageIndex]
      const updated = {
        ...floor,
        previousConfirmedFloor: currentFloor,
        confirmedFloor: suggestedFloor,
        activeStage: nextStage ? stageIndex : activeStage,
        desiredFloor: nextStage?.roof ?? floor.desiredFloor
      }
      this.upsert('floors', updated)
      const workspaceFloor = this.getWorkspaceRecord('db_floors', floorId)
      if (workspaceFloor) this.saveWorkspaceRecord('db_floors', {
        ...workspaceFloor,
        previousConfirmedFloor: currentFloor,
        confirmedFloor: suggestedFloor,
        activeStage: updated.activeStage,
        desiredFloor: updated.desiredFloor
      })
      this.setSetting(`${isRaise ? 'floor_promotion' : 'floor_demotion'}_rejected_${floorId}`, '')
      if (isRaise) {
        this.ensureProgressionMigration()
        this.awardProgressionSource(
          'floor_promotion',
          `floor_promotion:${floorId}:${suggestedFloor}`,
          localDateKey(),
          `Raised floor: ${String(floor.name ?? floorId)} to ${suggestedFloor}`,
          undefined,
          { areaWeights: { [this.resolveAreaId('db_floors', floorId)]: 1 } }
        )
        this.castLinkedIdentityEvidence('floor', floorId)
      }
    } else {
      this.setSetting(`${isRaise ? 'floor_promotion' : 'floor_demotion'}_rejected_${floorId}`, `${suggestedFloor}`)
    }
    this.upsert('auditEvents', {
      id: `floor_promotion_${floorId}_${Date.now()}`,
      date: localDateKey(),
      type: accept ? isRaise ? 'floor_promotion_confirmed' : 'floor_deload_confirmed' : isRaise ? 'floor_promotion_rejected' : 'floor_deload_rejected',
      floorId,
      suggestedFloor
    })
  }

  evaluateLevel(date = localDateKey()) {
    void date
    this.ensureProgressionMigration()
    const totalXp = this.progressionTotals().xp
    const state = this.getXpLevelState(totalXp)
    const progress = state.nextRankXp > state.currentRankXp
      ? (totalXp - state.currentRankXp) / Math.max(1, state.nextRankXp - state.currentRankXp)
      : 1
    return {
      currentLevel: state.level,
      currentTitle: state.title,
      progress: Math.max(0, Math.min(1, progress)),
      conditions: []
    }
  }

  generateMissions(): EntityRecord[] {
    const preset = this.exportPreset()
    const floors = this.calculateFloors()
    const candidates = generateMissionCandidates(preset.missions, preset.metrics, preset.floors, floors)
    const existing = this.list('missions')
    for (const candidate of candidates) {
      const duplicate = existing.find(
        (mission) =>
          mission.floorId === candidate.floorId &&
          !['completed', 'cancelled'].includes(String(mission.status))
      )
      if (!duplicate) this.upsert('missions', candidate)
    }
    return this.list('missions')
  }

  private performanceDeletedWeekIds(): Set<string> {
    try {
      const value = JSON.parse(this.getSetting('performance_deleted_weeks_v1') ?? '[]') as unknown
      return new Set(Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string') : [])
    } catch {
      return new Set()
    }
  }

  private performanceGoals(date: string) {
    const metrics = this.liveMetricDefinitions()
    const timeZone = this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const canonicalInputGoals = this.listWorkspaceRecords('db_input_goals').map((goal) => ({
      ...goal,
      taskIds: [],
      habitIds: [],
      workflowStepIds: []
    }))
    const context = {
      observations: (this.list('observations') as MetricObservation[]).filter((observation) => observation.date <= date),
      floors: this.calculateFloors(date),
      metrics: metrics.map((metric) => ({ ...metric, title: metric.name })),
      projects: this.listWorkspaceRecords('db_projects'),
      tasks: this.listWorkspaceRecords('db_tasks'),
      habits: [],
      habitLogs: [],
      workflowSteps: [],
      timeZone,
      now: date
    }
    const canonicalById = new Map(canonicalInputGoals.map((goal) => [goal.id, goal]))
    return buildHudGoalProgress(canonicalInputGoals, context).map((goal) => ({
      ...goal,
      rawInputCompletion: calculateHudInputGoalCompletion(canonicalById.get(goal.id)!, context)
    }))
  }

  private buildPerformanceSnapshot(
    startDate: string,
    endDate: string,
    status: 'active' | 'closed',
    closeReason?: PerformanceWeekSnapshot['closeReason'],
    closedOn?: string,
    dataEndDate = endDate
  ): PerformanceWeekSnapshot {
    const effectiveEnd = dataEndDate < startDate ? startDate : dataEndDate
    const summary = this.getCommandCenterSummary(effectiveEnd)
    const report = this.getTimeTrackingReport({
      start: this.timeRangeForDate(startDate).start,
      end: this.timeRangeForDate(effectiveEnd).end
    })
    const startingGoals = new Map(this.performanceGoals(addDateKeyDays(startDate, -1)).map((goal) => [goal.id, Number(goal.inputCompletion ?? 0)]))
    const goals: PerformanceGoalSnapshot[] = this.performanceGoals(effectiveEnd).map((goal) => {
      const progress = Number(goal.inputCompletion ?? 0)
      const startingProgress = Number(startingGoals.get(goal.id) ?? 0)
      return {
        id: goal.id,
        title: goal.title,
        progress,
        startingProgress,
        progressDelta: Math.round((progress - startingProgress) * 10) / 10,
        metrics: goal.drivers
          .filter((driver) => driver.kind === 'metric' || driver.kind === 'floor')
          .map((driver) => ({ id: driver.id, name: driver.name, unit: driver.unit, current: driver.current, target: driver.target, completion: driver.completion }))
      }
    })
    const identityDefinitions = new Map<string, EntityRecord>()
    for (const definition of this.exportPreset().identityVotes) identityDefinitions.set(definition.id, definition as unknown as EntityRecord)
    for (const definition of this.listWorkspaceRecords('db_identity_votes')) identityDefinitions.set(definition.id, definition)
    const identityCounts = new Map<string, number>()
    for (const log of this.list('identityVoteLogs')) {
      const logDate = dateValueKey(log.date)
      if (log.completed !== true || !logDate || logDate < startDate || logDate > effectiveEnd) continue
      const id = String(log.definitionId ?? '')
      if (id) identityCounts.set(id, (identityCounts.get(id) ?? 0) + 1)
    }
    const resistanceByType = new Map<string, { logged: number; overcame: number; failed: number }>()
    const timeZone = this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    for (const record of this.resistanceRecords()) {
      const recordDate = this.resistanceDate(record, timeZone)
      if (!recordDate || recordDate < startDate || recordDate > effectiveEnd) continue
      const type = String(record.resistanceType ?? 'uncategorized')
      const counts = resistanceByType.get(type) ?? { logged: 0, overcame: 0, failed: 0 }
      counts.logged += 1
      if (this.resistanceWasOvercome(record)) counts.overcame += 1
      if (this.resistanceWasFailed(record)) counts.failed += 1
      resistanceByType.set(type, counts)
    }
    return {
      id: `performance_week_${startDate}`,
      kind: 'performance_week',
      status,
      startDate,
      endDate,
      closedOn,
      closedAt: status === 'closed' ? now() : undefined,
      closeReason,
      score: summary.scores.dailyScore,
      floorScore: summary.scores.floorCompletion,
      outputScore: summary.scores.weeklyOutputCompletion,
      workSeconds: report.totalSeconds,
      focusedSeconds: report.focusEvidence.focusSeconds,
      focusPercent: report.focusEvidence.focusPercent,
      kpis: summary.weeklyOutput.map((item) => ({ ...item })),
      goals,
      identities: [...identityCounts.entries()].map(([id, reps]) => ({
        id,
        title: String(identityDefinitions.get(id)?.title ?? id),
        reps
      })).sort((left, right) => right.reps - left.reps),
      resistance: [...resistanceByType.entries()].map(([type, counts]) => ({
        type,
        label: isResistanceType(type) ? resistanceTypeLabel(type) : type.replaceAll('_', ' '),
        ...counts
      })).sort((left, right) => right.logged - left.logged),
      floors: summary.floors
    }
  }

  private progressionWeekScore(startDate: string, endDate: string): { score: number; eligible: boolean } {
    const days: string[] = []
    for (let date = startDate; date <= endDate; date = addDateKeyDays(date, 1)) days.push(date)
    const daily = days.map((date) => this.getOutputSummary(date))
    const final = daily.at(-1) ?? this.getOutputSummary(endDate)
    const goals = this.performanceGoals(endDate)
    const goalScores = goals.map((goal) => {
      const driverIds = new Set(goal.drivers.filter((driver) => driver.kind === 'metric' || driver.kind === 'floor').map((driver) => driver.id))
      const eligibleDailyScores = daily.map((output) => {
        const items = output.todayOutput.filter((item) => driverIds.has(item.id))
        return items.length ? items.reduce((sum, item) => sum + item.completion, 0) / items.length : undefined
      }).filter((score): score is number => score !== undefined)
      const weeklyItems = final.weeklyOutput.filter((item) => driverIds.has(item.id))
      const components: number[] = []
      if (eligibleDailyScores.length) components.push(eligibleDailyScores.reduce((sum, score) => sum + score, 0) / eligibleDailyScores.length)
      if (weeklyItems.length) components.push(weeklyItems.reduce((sum, item) => sum + item.completion, 0) / weeklyItems.length)
      return components.length ? components.reduce((sum, score) => sum + score, 0) / components.length : undefined
    }).filter((score): score is number => score !== undefined)
    if (goalScores.length) return { score: Math.round(goalScores.reduce((sum, score) => sum + score, 0) / goalScores.length), eligible: true }
    const eligibleDaily = daily.filter((output) => output.todayOutput.length).map((output) => output.todayOutputCompletion)
    const fallback: number[] = []
    if (eligibleDaily.length) fallback.push(eligibleDaily.reduce((sum, score) => sum + score, 0) / eligibleDaily.length)
    if (final.weeklyOutput.length) fallback.push(final.weeklyOutputCompletion)
    return fallback.length
      ? { score: Math.round(fallback.reduce((sum, score) => sum + score, 0) / fallback.length), eligible: true }
      : { score: 0, eligible: false }
  }

  private favorableMetricProgress(metric: MetricDefinition, startDate: string, endDate: string): boolean | undefined {
    const tracking = metric as unknown as EntityRecord
    if (metric.active === false || String(tracking.status ?? 'Active') === 'Paused') return undefined
    if (typeof tracking.trackFrom === 'string' && tracking.trackFrom.slice(0, 10) > endDate) return undefined
    if (typeof tracking.trackUntil === 'string' && tracking.trackUntil.slice(0, 10) < startDate) return undefined
    const observations = this.list('observations') as MetricObservation[]
    const metricObservations = observations
      .filter((observation) => observation.metricId === metric.id)
      .sort((left, right) => left.date.localeCompare(right.date))
    const weekObservations = metricObservations.filter((observation) => observation.date >= startDate && observation.date <= endDate)
    // A linked metric inside its tracking window with no evidence is inactive.
    // Only metrics outside the configured window are ineligible.
    if (!weekObservations.length) return false
    const latestWeekDate = weekObservations.at(-1)!.date
    const baselineDate = metricObservations.filter((observation) => observation.date < startDate).at(-1)?.date
    const start = baselineDate ? this.dailyMetricValue(metric.id, baselineDate, [metric], observations) : null
    const end = this.dailyMetricValue(metric.id, latestWeekDate, [metric], observations)
    if (end === null) return false
    if (start === null) {
      if (metric.direction === 'lower_better') return true
      return end > 0
    }
    if (metric.direction === 'lower_better') return end < start
    if (metric.direction === 'target_range') {
      const targetMin = Number(metric.targetMin ?? metric.targetMax ?? 0)
      const targetMax = Number(metric.targetMax ?? metric.targetMin ?? targetMin)
      const distance = (value: number): number => value < targetMin ? targetMin - value : value > targetMax ? value - targetMax : 0
      return distance(end) < distance(start)
    }
    if (metric.direction === 'neutral') return weekObservations.length > 0
    return end > start
  }

  private desiredIdentityDebt(weekStart: string, weekEnd: string): Array<{ identityId: string; adjustment: number; metricIds: string[] }> {
    const metrics = new Map(this.liveMetricDefinitions()
      .filter((metric) => metric.active !== false)
      .map((metric) => [metric.id, metric]))
    const debtRows = this.list('identityRepDebt') as unknown as IdentityRepDebt[]
    const identities = new Map<string, EntityRecord>()
    for (const identity of this.exportPreset().identityVotes) identities.set(identity.id, identity as unknown as EntityRecord)
    for (const identity of this.listWorkspaceRecords('db_identity_votes')) identities.set(identity.id, identity)
    return [...identities.values()].filter((identity) => identity.active !== false && !['Paused', 'Archived'].includes(String(identity.status))).map((identity) => {
      const linkedIds = [...new Set([
        ...(Array.isArray(identity.metricIds) ? identity.metricIds.map(String) : []),
        ...(typeof identity.linkedMetricId === 'string' ? [identity.linkedMetricId] : [])
      ])]
      const eligible = linkedIds.map((id) => metrics.get(id)).filter((metric): metric is MetricDefinition => Boolean(metric))
        .map((metric) => ({ metric, favorable: this.favorableMetricProgress(metric, weekStart, weekEnd) }))
        .filter((item) => item.favorable !== undefined)
      const inactiveMetricIds = eligible.filter((item) => item.favorable === false).map((item) => item.metric.id)
      const rawPenalty = inactiveMetricIds.length
        ? Math.min(IDENTITY_WEEKLY_NEW_DEBT_CAP, 5 + inactiveMetricIds.length - 1)
        : 0
      // An old week cannot gain more debt because a later-week repayment freed
      // room under the cap. Its basis is limited to rows known by that week.
      const identityRows = debtRows.filter((item) => item.identityId === identity.id && item.weekStart <= weekStart)
      const currentWeekPenalty = identityRows
        .filter((item) => item.weekStart === weekStart && item.kind !== 'repayment')
        .reduce((sum, item) => sum + Number(item.adjustment ?? 0), 0)
      const totalBalance = identityRows.reduce((sum, item) => sum + Number(item.adjustment ?? 0), 0)
      const priorOutstanding = Math.max(0, -(totalBalance - currentWeekPenalty))
      const availableDebt = Math.max(0, IDENTITY_OUTSTANDING_DEBT_CAP - priorOutstanding)
      return {
        identityId: identity.id,
        adjustment: -Math.min(rawPenalty, availableDebt),
        metricIds: inactiveMetricIds
      }
    }).filter((item) => item.adjustment !== 0)
  }

  private reconcileIdentityDebt(weekStart: string, desired: Array<{ identityId: string; adjustment: number; metricIds: string[] }>): number {
    const existing = (this.list('identityRepDebt') as unknown as IdentityRepDebt[])
      .filter((item) => item.weekStart === weekStart && item.kind !== 'repayment')
    const desiredByIdentity = new Map(desired.map((item) => [item.identityId, item]))
    const identityIds = new Set([...existing.map((item) => item.identityId), ...desiredByIdentity.keys()])
    let totalDebt = 0
    for (const identityId of identityIds) {
      const target = desiredByIdentity.get(identityId)?.adjustment ?? 0
      const current = existing.filter((item) => item.identityId === identityId).reduce((sum, item) => sum + item.adjustment, 0)
      const difference = target - current
      totalDebt += Math.max(0, -target)
      if (difference === 0) continue
      const record: IdentityRepDebt = {
        id: `identity_debt_${stableKey(weekStart)}_${stableKey(identityId)}_r${existing.filter((item) => item.identityId === identityId).length + 1}`,
        identityId,
        weekStart,
        adjustment: difference,
        reason: difference < 0 ? 'No favorable progress on linked metrics.' : '24-hour evidence correction.',
        metricIds: desiredByIdentity.get(identityId)?.metricIds ?? [],
        kind: difference < 0 ? 'penalty' : 'correction',
        occurredAt: now()
      }
      this.upsert('identityRepDebt', record as unknown as EntityRecord)
    }
    return totalDebt
  }

  private nextDeathEarningMultiplier(current: number): number {
    return current >= 1 ? 0.5 : 0.25
  }

  private processWeekGameResult(snapshot: PerformanceWeekSnapshot, apply: boolean): WeekGameResult {
    this.ensureProgressionMigration()
    const existing = this.get('weekGameResults', `week_game_${snapshot.startDate}`) as unknown as WeekGameResult | undefined
    const settings = this.getProgressionSettings()
    const progressionEnabledAtClose = existing?.progressionEnabledAtClose ?? (existing ? true : settings.enabled)
    const weekPassRuleAtClose = existing?.weekPassRuleAtClose ?? { ...settings.sources.week_pass }
    const earningMultiplierAtClose = existing?.earningMultiplierAtClose ?? this.getCharacterState().earningMultiplier
    if (existing?.penaltyResetAt) {
      return { ...existing, progressionEnabledAtClose, weekPassRuleAtClose, earningMultiplierAtClose }
    }
    if (existing && Date.now() > Date.parse(existing.correctionDeadline)) {
      return { ...existing, progressionEnabledAtClose, weekPassRuleAtClose, earningMultiplierAtClose }
    }
    const scoring = this.progressionWeekScore(snapshot.startDate, snapshot.endDate)
    const score = scoring.score
    const eligible = scoring.eligible
    const passed = !eligible || score >= WEEK_PASS_SCORE
    const failed = progressionEnabledAtClose && eligible && !passed
    const currentEvents = this.progressionEvents()
    const coinsEarned = Math.max(0, currentEvents.filter((event) => {
      if (event.date < snapshot.startDate || event.date > snapshot.endDate) return false
      if (!event.source || !CANONICAL_PROGRESSION_SOURCES.has(event.source as ProgressionSource)) return false
      if (!passed && event.source === 'week_pass') return false
      return true
    }).reduce((sum, event) => sum + event.coins, 0))
    const coinPenalty = failed ? Math.floor(coinsEarned * FAILED_WEEK_COIN_PENALTY_PERCENT / 100) : 0
    const stalledGoalIds = failed
      ? snapshot.goals.filter((goal) => goal.metrics.length > 0 && goal.progressDelta <= 0).map((goal) => goal.id).slice(0, 3)
      : []
    const healthDamage = Math.min(MAX_WEEKLY_HEALTH_DAMAGE, stalledGoalIds.length * GOAL_STALL_DAMAGE)
    const desiredDebt = failed ? this.desiredIdentityDebt(snapshot.startDate, snapshot.endDate) : []
    const previewDebt = desiredDebt.reduce((sum, item) => sum + Math.max(0, -item.adjustment), 0)
    const calculatedAt = existing?.calculatedAt ?? now()
    const result: WeekGameResult = {
      id: `week_game_${snapshot.startDate}`,
      weekStart: snapshot.startDate,
      weekEnd: snapshot.endDate,
      progressionEnabledAtClose,
      weekPassRuleAtClose,
      earningMultiplierAtClose,
      eligible,
      score,
      passed,
      coinsEarned,
      coinPenalty,
      healthDamage,
      stalledGoalIds,
      identityDebt: previewDebt,
      revision: Number(existing?.revision ?? 0) + 1,
      calculatedAt,
      correctionDeadline: existing?.correctionDeadline ?? new Date(Date.parse(calculatedAt) + CORRECTION_WINDOW_HOURS * 3_600_000).toISOString()
    }
    if (!apply) return result
    this.db.exec('BEGIN IMMEDIATE')
    try {
      if (progressionEnabledAtClose && eligible && passed && weekPassRuleAtClose.enabled) {
        this.reconcileProgressionSource(
          `week_pass:${snapshot.startDate}`, 'week_pass', weekPassRuleAtClose.xp, weekPassRuleAtClose.coins,
          snapshot.endDate, `${weekPassRuleAtClose.label}: ${score}% week`, snapshot.startDate,
          {
            quantity: 1,
            xpPerUnit: weekPassRuleAtClose.xp,
            coinsPerUnit: weekPassRuleAtClose.coins,
            limit: weekPassRuleAtClose.limit,
            limitWindow: weekPassRuleAtClose.limitWindow,
            earningMultiplier: earningMultiplierAtClose
          },
          { areaAttributionVersion: 2, areaWeights: this.areaWeightsForKpis(this.getOutputSummary(snapshot.endDate, true).weeklyOutput) }
        )
      }
      else this.reconcileProgressionSource(`week_pass:${snapshot.startDate}`, 'week_pass', 0, 0, snapshot.endDate, 'Week pass reward corrected', snapshot.startDate)
      this.reconcileProgressionSource(
        `week_failure:${snapshot.startDate}`, 'system', 0, -coinPenalty,
        snapshot.endDate, `Failed-week penalty: ${FAILED_WEEK_COIN_PENALTY_PERCENT}% of Coins earned this week`, snapshot.startDate
      )
      const character = this.getCharacterState()
      const deathSourceId = `death:${snapshot.startDate}`
      const priorDeathEvents = currentEvents.filter((event) => event.sourceId === deathSourceId)
      const priorDeathTotals = this.progressionTotals(priorDeathEvents)
      const priorDeathMetadata = priorDeathEvents[0]?.metadata ?? {}
      const damageDifference = healthDamage - Number(existing?.healthDamage ?? 0)
      let health = Math.max(0, Math.min(character.maxHealth, character.health - damageDifference))
      let alive = character.alive
      let pendingSafeConsequence = character.pendingSafeConsequence
      let deathCount = character.deathCount
      let diedAt = character.diedAt
      let earningMultiplier = progressionEnabledAtClose && eligible && passed ? 1 : character.earningMultiplier
      if (health <= 0 && character.alive) {
        const level = this.progressionLevelState(this.progressionTotals().xp)
        const xpPenalty = Math.min(level.currentLevelXp, Math.ceil(level.currentLevelXp * DEATH_XP_PENALTY_PERCENT / 100))
        const availableCoins = Math.max(0, this.progressionTotals().coins)
        const postDeathMultiplier = this.nextDeathEarningMultiplier(character.earningMultiplier)
        this.reconcileProgressionSource(
          deathSourceId, 'system', -xpPenalty, -availableCoins,
          snapshot.endDate, 'Character death: current level progress reduced and Coins cleared.', snapshot.startDate, undefined,
          {
            preDeathHealth: character.health,
            preDeathMultiplier: character.earningMultiplier,
            preDeathCount: character.deathCount,
            preDeathDiedAt: character.diedAt,
            postDeathMultiplier
          }
        )
        alive = false
        pendingSafeConsequence = settings.safeConsequence.trim() || DEFAULT_SAFE_CONSEQUENCE
        earningMultiplier = postDeathMultiplier
        deathCount += 1
        diedAt = now()
      } else if (health > 0 && (priorDeathTotals.xp < 0 || priorDeathTotals.coins < 0) && existing?.healthDamage && damageDifference < 0) {
        this.reconcileProgressionSource(deathSourceId, 'system', 0, 0, snapshot.endDate, 'Death penalty reversed by evidence correction.', snapshot.startDate)
        const laterActiveDeath = [...new Set(currentEvents
          .filter((event) => event.sourceId.startsWith('death:') && event.sourceId !== deathSourceId && String(event.weekStart ?? '') > snapshot.startDate)
          .map((event) => event.sourceId))]
          .some((sourceId) => {
            const totals = this.progressionTotals(currentEvents.filter((event) => event.sourceId === sourceId))
            return totals.xp < 0 || totals.coins < 0
          })
        if (!laterActiveDeath) {
          health = Math.max(character.health, Math.max(0, Number(priorDeathMetadata.preDeathHealth ?? health)))
          alive = true
          pendingSafeConsequence = undefined
          earningMultiplier = passed ? 1 : Math.max(0.25, Math.min(1, Number(priorDeathMetadata.preDeathMultiplier ?? character.earningMultiplier)))
          deathCount = Math.max(0, Number(priorDeathMetadata.preDeathCount ?? character.deathCount - 1))
          diedAt = typeof priorDeathMetadata.preDeathDiedAt === 'string' ? priorDeathMetadata.preDeathDiedAt : undefined
        } else {
          // A later death owns the live character state; correcting this older
          // week must not leave a dead character displaying positive Health.
          health = character.health
        }
      }
      this.upsert('characterStates', {
        ...character,
        health,
        alive,
        earningMultiplier,
        pendingSafeConsequence,
        deathCount,
        diedAt,
        updatedAt: now()
      } as unknown as EntityRecord)
      result.identityDebt = this.reconcileIdentityDebt(snapshot.startDate, desiredDebt)
      this.upsert('weekGameResults', result as unknown as EntityRecord)
      this.db.exec('COMMIT')
      return result
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  private archivePerformanceWeek(
    startDate: string,
    endDate: string,
    reason: NonNullable<PerformanceWeekSnapshot['closeReason']>,
    closedOn = endDate
  ): PerformanceWeekSnapshot | undefined {
    const id = `performance_week_${startDate}`
    if (this.performanceDeletedWeekIds().has(id)) return undefined
    const existing = this.get('weeklyReviews', id)
    if (existing?.kind === 'performance_week') return existing as unknown as PerformanceWeekSnapshot
    this.performanceArchiveInProgress = true
    try {
      const snapshot = this.buildPerformanceSnapshot(startDate, endDate, 'closed', reason, closedOn, closedOn)
      const archived = this.upsert('weeklyReviews', snapshot as unknown as EntityRecord) as unknown as PerformanceWeekSnapshot
      this.processWeekGameResult(archived, true)
      return archived
    } finally {
      this.performanceArchiveInProgress = false
    }
  }

  ensurePerformanceWeek(date = localDateKey()): void {
    if (this.performanceArchiveInProgress) return
    const pendingAnchor = dateValueKey(this.getSetting('performance_pending_week_anchor_v1'))
    if (pendingAnchor && date >= pendingAnchor) {
      this.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, pendingAnchor)
      this.setSetting('performance_active_week_start_v1', pendingAnchor)
      this.setSetting('performance_pending_week_anchor_v1', '')
    }
    const current = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const stored = dateValueKey(this.getSetting('performance_active_week_start_v1'))
    if (!stored) {
      this.setSetting('performance_active_week_start_v1', current.startDate)
      return
    }
    if (stored >= current.startDate) {
      if (stored !== current.startDate) this.setSetting('performance_active_week_start_v1', current.startDate)
      return
    }
    let cursor = stored
    while (cursor < current.startDate) {
      this.archivePerformanceWeek(cursor, addDateKeyDays(cursor, 6), 'automatic')
      cursor = addDateKeyDays(cursor, 7)
    }
    this.setSetting('performance_active_week_start_v1', current.startDate)
  }

  getPerformanceOverview(date = localDateKey()): PerformanceOverview {
    this.ensurePerformanceWeek(date)
    const bounds = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const current = this.buildPerformanceSnapshot(bounds.startDate, bounds.endDate, 'active', undefined, undefined, date)
    const weeks = this.list('weeklyReviews')
      .filter((record) => record.kind === 'performance_week' && record.status === 'closed')
      .map((record) => record as unknown as PerformanceWeekSnapshot)
      .sort((left, right) => right.startDate.localeCompare(left.startDate))
    return { current, weeks }
  }

  endPerformanceWeek(date = localDateKey()): PerformanceOverview {
    this.ensurePerformanceWeek(date)
    const bounds = executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    this.archivePerformanceWeek(bounds.startDate, date, 'manual', date)
    this.setSetting('performance_pending_week_anchor_v1', addDateKeyDays(date, 1))
    return this.getPerformanceOverview(date)
  }

  setExecutionWeekAnchor(anchor: string, date = localDateKey()): void {
    const nextAnchor = dateValueKey(anchor)
    if (!nextAnchor) throw new Error('Choose a valid execution-week start date.')
    this.ensurePerformanceWeek(date)
    const currentStart = dateValueKey(this.getSetting('performance_active_week_start_v1'))
      ?? executionWeekBounds(date, this.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)).startDate
    this.archivePerformanceWeek(currentStart, date, 'anchor_changed', date)
    this.setSetting('performance_pending_week_anchor_v1', '')
    this.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, nextAnchor)
    const next = executionWeekBounds(date, nextAnchor)
    this.setSetting('performance_active_week_start_v1', next.startDate)
  }

  deletePerformanceWeek(id: string, date = localDateKey()): PerformanceOverview {
    const record = this.get('weeklyReviews', id)
    if (record?.kind !== 'performance_week') throw new Error('Performance week not found.')
    this.remove('weeklyReviews', id)
    const deleted = this.performanceDeletedWeekIds()
    deleted.add(id)
    this.setSetting('performance_deleted_weeks_v1', JSON.stringify([...deleted]))
    return this.getPerformanceOverview(date)
  }

  getCommandCenterSummary(date = localDateKey()): CommandCenterSummary {
    if (date === localDateKey() && !this.performanceArchiveInProgress) this.ensurePerformanceWeek(date)
    const preset = this.exportPreset()
    const workspaceMetricRecords = this.listWorkspaceRecords('db_metrics')
    const liveMetrics = this.liveMetricDefinitions(preset, workspaceMetricRecords)
    const observations = this.list('observations') as MetricObservation[]
    const floors = this.calculateFloors(date)
    const habitLogs = this.list('habitLogs')
    const dateRange = (endDate: string, days: number): string[] => Array.from({ length: days }, (_, index) => {
      const cursor = new Date(`${endDate}T00:00:00Z`)
      cursor.setUTCDate(cursor.getUTCDate() - (days - 1 - index))
      return localDateKey(cursor)
    })
    const liveMetricValue = (metricId: string, targetDate: string): number => {
      const metric = liveMetrics.find((item) => item.id === metricId)
      if (!metric) return 0
      const windowDays = metric.inputFrequency === 'weekly' ? 7 : metric.inputFrequency === 'monthly' ? 30 : 1
      const valueDates = metric.inputFrequency === 'weekly'
        ? Array.from({ length: 7 }, (_, index) => this.addDays(this.floorPeriodStart(targetDate, 'weekly'), index))
          .filter((day) => day <= targetDate)
        : dateRange(targetDate, windowDays)
      const values = valueDates
        .map((day) => this.dailyMetricValue(metricId, day, liveMetrics, observations))
        .filter((value): value is number => value !== null)
      if (metric.inputFrequency === 'on_demand') return values.at(-1) ?? 0
      if (metric.aggregation === 'sum') return values.reduce((sum, value) => sum + value, 0)
      if (metric.aggregation === 'average') return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0
      if (metric.aggregation === 'count_true') return values.filter(Boolean).length
      if (metric.aggregation === 'percent_true') return values.length ? values.filter(Boolean).length / values.length * 100 : 0
      if (metric.aggregation === 'min') return values.length < valueDates.length ? 0 : Math.min(...values)
      if (metric.aggregation === 'max') return Math.max(0, ...values)
      return values.at(-1) ?? 0
    }
    const floorMissingGraceDays = 3
    const floorDayDistance = (from: string, to: string): number =>
      Math.floor((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000)
    const inFloorWindow = (definition: FloorDefinition, targetDate: string): boolean => {
      const evaluationDate = this.floorEvaluationDate(definition, date)
      return targetDate <= evaluationDate && (!definition.trackFrom || targetDate >= definition.trackFrom.slice(0, 10)) && (!definition.trackUntil || targetDate <= definition.trackUntil.slice(0, 10))
    }
    const floorMetricIds = (definition: FloorDefinition): string[] => definition.metricIds?.length ? definition.metricIds : [definition.metricId]
    const floorHabitIds = (definition: FloorDefinition): string[] => definition.habitIds ?? []
    const floorHasInput = (definition: FloorDefinition, targetDate: string): boolean => {
      if (!inFloorWindow(definition, targetDate)) return false
      const cadence = definition.cadence ?? 'daily'
      const periodStart = this.floorPeriodStart(targetDate, cadence)
      const matchesPeriod = (sourceDate: string): boolean => cadence === 'daily' ? sourceDate === targetDate : this.floorPeriodStart(sourceDate, cadence) === periodStart && sourceDate <= targetDate
      return (
        observations.some((item) => floorMetricIds(definition).includes(item.metricId) && inFloorWindow(definition, item.date) && matchesPeriod(item.date)) ||
        habitLogs.some((item) => floorHabitIds(definition).includes(String(item.habitId)) && inFloorWindow(definition, String(item.date)) && matchesPeriod(String(item.date)) && item.eligible !== false && item.skipped !== true)
      )
    }
    const floorPendingEvidence = (targetDate: string): boolean => {
      const distance = floorDayDistance(targetDate, date)
      return distance >= 0 && distance < floorMissingGraceDays
    }
    const floorLiveValue = (definition: FloorDefinition, targetDate: string): number => {
      if (!inFloorWindow(definition, targetDate)) return 0
      const metricIds = floorMetricIds(definition)
      const sourceValue = this.floorSourceValue(definition, targetDate, preset, observations, habitLogs)
      if (sourceValue !== null) return sourceValue
      const hasInput = floorHasInput(definition, targetDate)
      if (!hasInput && definition.complianceOperator === '<=') {
        const confirmed = Number(definition.confirmedFloor ?? definition.manualFloor ?? definition.desiredFloor)
        return Math.max(confirmed, definition.desiredFloor) + Math.max(1, Math.abs(definition.desiredFloor - confirmed))
      }
      if (!hasInput) return 0
      return liveMetricValue(metricIds[0]!, targetDate)
    }
    const outputFloorLiveValue = (definition: FloorDefinition, targetDate: string): number => {
      const sourceValue = this.floorSourceValue(definition, targetDate, preset, observations, habitLogs, false)
      if (sourceValue !== null) return sourceValue
      if (definition.complianceOperator === '<=') {
        const confirmed = Number(definition.confirmedFloor ?? definition.manualFloor ?? definition.desiredFloor)
        return Math.max(confirmed, definition.desiredFloor) + Math.max(1, Math.abs(definition.desiredFloor - confirmed))
      }
      return 0
    }
    const floorDisplayValue = (definition: FloorDefinition, targetDate: string): number => {
      const hasInput = floorHasInput(definition, targetDate)
      if (hasInput) return floorLiveValue(definition, targetDate)
      return floorLiveValue(definition, targetDate)
    }
    const level = this.evaluateLevel(date)
    const robot = this.getRobotState(date)
    const todayObservations = observations.filter((item) => item.date === date)
    const clamp = (value: number): number => Math.max(0, Math.min(100, Math.round(value)))
    const floorFeedback = (definition: FloorDefinition) => {
      const evaluationDate = this.floorEvaluationDate(definition, date)
      const confirmed = Number(definition.confirmedFloor ?? definition.manualFloor ?? 0)
      const roof = Number(definition.stages?.[definition.activeStage ?? 0]?.roof ?? definition.desiredFloor)
      const meets = (value: number, target: number): boolean => definition.complianceOperator === '<=' ? value <= target : value >= target
      const countsAsPromotionRep = (value: number): boolean => {
        const metricId = floorMetricIds(definition)[0]
        if (metricId === 'calorie_deficit' && confirmed <= 0 && roof > 0) return value > 0
        return meets(value, roof)
      }
      const dailyEvidence = Array.from({ length: 14 }, (_, index) => {
        const target = new Date(`${evaluationDate}T00:00:00Z`)
        target.setUTCDate(target.getUTCDate() - index)
        const targetDate = localDateKey(target)
        const hasInput = floorHasInput(definition, targetDate)
        const pending = !hasInput && floorPendingEvidence(targetDate)
        return { date: targetDate, value: floorLiveValue(definition, targetDate), hasInput, pending }
      })
      const scoredEvidence = dailyEvidence.filter((item) => !item.pending)
      const reliability = Math.round(scoredEvidence.filter((item) => item.hasInput && meets(item.value, confirmed)).length / Math.max(1, scoredEvidence.length) * 100)
      let streak = 0
      for (const item of dailyEvidence) {
        if (item.pending) continue
        if (!item.hasInput || !meets(item.value, confirmed)) break
        streak += 1
      }
      let promotionReps = 0
      for (const item of dailyEvidence) {
        if (item.pending) continue
        if (!item.hasInput || !countsAsPromotionRep(item.value)) break
        promotionReps += 1
      }
      let missStreak = 0
      for (const item of dailyEvidence) {
        if (item.pending) continue
        if (item.hasInput && meets(item.value, confirmed)) break
        missStreak += 1
      }
      const missesInSeven = dailyEvidence.slice(0, 7).filter((item) => !item.pending && (!item.hasInput || !meets(item.value, confirmed))).length
      const required = Number(definition.promotionEvidenceReps ?? 5)
      const current = floorDisplayValue(definition, evaluationDate)
      const feedbackState: CommandCenterSummary['floors'][number]['feedbackState'] =
        promotionReps >= required ? 'promotion_ready' : missStreak >= 3 ? 'rebuild' : missesInSeven >= 2 ? 'at_risk' : 'protected'
      return {
        feedbackState,
        reliability,
        streak,
        promotionReps: Math.min(required, promotionReps),
        promotionRepsRequired: required,
        delta: definition.complianceOperator === '<=' ? confirmed - current : current - confirmed
      }
    }
    const floorCompletion = floors.length
      ? clamp(floors.reduce((sum, floor) => {
          const definition = preset.floors.find((item) => item.id === floor.floorId)
          if (!definition) return sum
          const live = floorDisplayValue(definition, date)
          return sum + (definition.complianceOperator === '<=' ? floor.desiredFloor / Math.max(1, live) : live / Math.max(1, floor.desiredFloor)) * 100
        }, 0) / floors.length)
      : 0
    const gateValues = Object.values(robot.context)
    const attackCompletion = clamp(
      (gateValues.filter(Boolean).length / Math.max(1, gateValues.length)) * 100
    )
    const recoveryState = this.getRecoveryState(date)
    const energyState = this.getEnergyState(date)
    const latestRecovery = recoveryState.latest
    const recoveryMetricIds = new Set(liveMetrics.filter((metric) => /sleep|stress|work|focus|recovery|workout|energy/i.test(`${metric.id} ${metric.name}`)).map((metric) => metric.id))
    const recoveryAvailable = Boolean(latestRecovery) || todayObservations.some((observation) => recoveryMetricIds.has(observation.metricId))
    const recoveryDebt = recoveryState.debtScore
    const driftCount = this.list('driftEvents').filter((item) => item.date === date).length
    const workspaceMetricSettings = new Map(workspaceMetricRecords.map((metric) => [metric.id, metric]))
    const metricDashboardFlag = (metric: MetricDefinition, flag: 'showInDailyScorecard' | 'showInTodayOutput'): boolean => {
      const workspaceMetric = workspaceMetricSettings.get(metric.id)
      const workspaceValue = workspaceMetric?.[flag]
      if (typeof workspaceValue === 'boolean') return workspaceValue
      return metric[flag] === true
    }
    const requiredMetrics = liveMetrics.filter((metric) => metric.active && metricDashboardFlag(metric, 'showInDailyScorecard'))
    const { todayOutput, weeklyOutput, todayOutputCompletion, weeklyOutputCompletion } = calculateDashboardOutput({
      preset,
      liveMetrics,
      workspaceMetricRecords,
      date,
      floorLiveValue: outputFloorLiveValue,
      liveMetricValue
    })
    const scorecardCompletion = requiredMetrics.length
      ? clamp(requiredMetrics.reduce((sum, metric) => {
          const floor = preset.floors.find((item) => item.active && item.metricId === metric.id)
          const target = Number(metric.targetMax ?? metric.targetMin ?? floor?.stages?.[floor.activeStage ?? 0]?.roof ?? floor?.desiredFloor ?? (metric.valueType === 'boolean' ? 1 : 0))
          const current = floor ? floorLiveValue(floor, date) : liveMetricValue(metric.id, date)
          if (metric.valueType === 'boolean') return sum + (current >= 1 ? 100 : 0)
          if (target > 0) return sum + (metric.direction === 'lower_better' ? target / Math.max(1, current) * 100 : current / target * 100)
          return sum + (current > 0 ? 100 : 0)
        }, 0) / requiredMetrics.length)
      : 0
    const dailyScore = clamp(scorecardCompletion)
    const dayType: CommandCenterSummary['scores']['dayType'] =
      recoveryDebt >= 60 ? 'recovery_day' : driftCount >= 2 ? 'drift_day' : dailyScore >= 75 ? 'attack_day' : 'floor_day'
    const trendDates = Array.from({ length: 7 }, (_, index) => {
      const current = new Date(`${date}T00:00:00Z`)
      current.setUTCDate(current.getUTCDate() - (6 - index))
      return localDateKey(current)
    })
    const floorTrend = trendDates.map((trendDate) => {
      const values = preset.floors.filter((floor) => floor.active).map((definition) => ({
        definition,
        value: floorLiveValue(definition, trendDate)
      }))
      if (!values.length) return 0
      return clamp(values.reduce((sum, item) => sum + (item.definition.complianceOperator === '<=' ? item.definition.desiredFloor / Math.max(1, item.value) : item.value / Math.max(1, item.definition.desiredFloor)) * 100, 0) / values.length)
    })
    const attackTrend = trendDates.map((trendDate) => {
      const session = this.get('dailySessions', `daily_session_${trendDate}`)
      const context = (session?.context as Partial<DayGateContext> | undefined) ?? {}
      return clamp(Object.values(context).filter(Boolean).length / 9 * 100)
    })
    const rewards = this.list('rewards')
    const currentXp = rewards.reduce((sum, item) => sum + Number(item.xp ?? 0), 0)
    const xpState = this.getXpLevelState(currentXp)
    const formatMetric = (metricId: string, numeric: number | null | undefined, boolean: boolean | null | undefined): string => {
      const metric = liveMetrics.find((item) => item.id === metricId)
      if (metric?.valueType === 'boolean') return boolean === null || boolean === undefined ? 'Missing' : boolean ? 'Done' : 'Missed'
      if (numeric === null || numeric === undefined) return 'Missing'
      if (metric?.valueType === 'currency') return `$${numeric.toLocaleString()}`
      return `${numeric.toLocaleString()}${metric?.unit ? ` ${metric.unit}` : ''}`
    }
    const activeIdentityDefinitions = preset.identityVotes.filter((item) => item.active && this.identityTracksEvidenceOn(item, date))
    const voteLogs = this.list('identityVoteLogs').filter((item) => item.date === date && item.completed === true)
    const completedVotes = new Set(voteLogs.map((item) => String(item.definitionId)))
    const categories = [...new Set(activeIdentityDefinitions.map((item) => item.category))]
    const tasks = this.listWorkspaceRecords('db_tasks')
    const calendar = [
      ...tasks.filter((item) => item.scheduledStart && item.status !== 'Done').map((item) => ({
        ...item,
        startAt: item.scheduledStart,
        endAt: item.scheduledEnd,
        category: item.taskType ?? 'task'
      })),
      ...this.list('calendarBlocks').filter((item) => String(item.startAt ?? '').startsWith(date))
    ].sort((a, b) => String(a.startAt).localeCompare(String(b.startAt))).slice(0, 8)
    const activeMissions = this.list('missions')
      .filter((item) => !['completed', 'cancelled'].includes(String(item.status)))
      .slice(0, 5)
      .map((item) => {
        const floor = floors.find((candidate) => candidate.floorId === item.floorId)
        return {
          ...item,
          progress: Number(item.progress ?? (floor?.currentFloor === null || !floor ? 0 : clamp(floor.currentFloor / Math.max(1, floor.desiredFloor) * 100)))
        }
      })
    const robotSteps = [
      ['boot_required', 'Boot Review'],
      ['calendar_required', 'Calendar Check'],
      ['attack_required', 'Attack Block'],
      ['engine_required', 'Floor Execution'],
      ['metrics_required', 'Metrics Log'],
      ['identity_votes_required', 'Identity Votes'],
      ['review_required', 'Night Review']
    ] as const
    const liveRecoverySignal = (pattern: RegExp, numericOnly = false): { metric?: MetricDefinition; observation?: MetricObservation } => {
      const metric = liveMetrics
        .filter((item) => pattern.test(`${item.id} ${item.name}`))
        .filter((item) => !numericOnly || !['boolean', 'text'].includes(item.valueType))
        .sort((a, b) => {
          const score = (item: MetricDefinition): number =>
            (/hours?|minutes?|duration/i.test(item.unit) ? 4 : 0) +
            (/^sleep_hours$|^focused_work_minutes$|^stress_score$/i.test(item.id) ? 5 : 0) -
            (/early|protected|quality|ritual/i.test(`${item.id} ${item.name}`) ? 6 : 0)
          return score(b) - score(a)
        })[0]
      return { metric, observation: metric ? todayObservations.find((item) => item.metricId === metric.id) : undefined }
    }
    const sleepSignal = liveRecoverySignal(/sleep/i, true)
    const stressSignal = liveRecoverySignal(/stress/i)
    const workSignal = liveRecoverySignal(/focused work|deep work/i)
    const workoutSignal = liveRecoverySignal(/workout/i)
    const signalValue = (signal: { metric?: MetricDefinition; observation?: MetricObservation }): string => {
      if (!signal.observation) return 'Not logged'
      if (signal.metric?.valueType === 'boolean') return signal.observation.booleanValue ? 'Done' : 'Missed'
      return `${Number(signal.observation.numericValue ?? 0).toLocaleString()}${signal.metric?.unit ? ` ${signal.metric.unit}` : ''}`
    }
    return {
      date,
      war: this.list('wars').find((item) => item.status === 'active') ?? null,
      widgets: preset.dashboardWidgets,
      level,
      xp: { current: currentXp, next: xpState.nextRankXp },
      scores: { floorCompletion, attackCompletion, todayOutputCompletion, weeklyOutputCompletion, recoveryDebt, dailyScore, dayType },
      trends: { floorCompletion: floorTrend, attackCompletion: attackTrend },
      floors: floors.filter((floor) => {
        const definition = preset.floors.find((item) => item.id === floor.floorId)
        return definition?.showOnDashboard !== false
      }).map((floor) => {
        const definition = preset.floors.find((item) => item.id === floor.floorId)
        const metric = liveMetrics.find((item) => item.id === definition?.metricId)
        const feedback = definition ? floorFeedback(definition) : { feedbackState: 'at_risk' as const, reliability: 0, streak: 0, promotionReps: 0, promotionRepsRequired: 5, delta: 0 }
        const displayDate = definition ? this.floorEvaluationDate(definition, date) : date
        const displayValue = definition ? floorDisplayValue(definition, displayDate) : 0
        const cadence = definition?.cadence ?? 'daily'
        const trend = definition ? Array.from({ length: 14 }, (_, index) => {
          const trendDate = this.addDays(displayDate, index - 13)
          return {
            date: trendDate,
            value: floorHasInput(definition, trendDate) ? floorDisplayValue(definition, trendDate) : null
          }
        }) : []
        return {
          id: floor.floorId,
          name: metric?.name ?? definition?.name ?? floor.floorId,
          unit: metric?.unit ?? '',
          cadence,
          periodLabel: cadence === 'weekly' ? 'THIS WEEK' : cadence === 'monthly' ? 'THIS MONTH' : 'TODAY PERFORMANCE',
          showOnDashboard: definition?.showOnDashboard !== false,
          current: displayValue,
          confirmed: Number(definition?.confirmedFloor ?? definition?.manualFloor ?? 0),
          desired: floor.desiredFloor,
          previousConfirmed: Number(definition?.previousConfirmedFloor ?? Number.NaN),
          completion: definition ? clamp(definition.complianceOperator === '<=' ? floor.desiredFloor / Math.max(1, displayValue) * 100 : displayValue / Math.max(1, floor.desiredFloor) * 100) : 0,
          status: floor.status,
          trend,
          ...feedback
        }
      }),
      robot: {
        state: robot.state,
        steps: robotSteps.map(([id, title], index, steps) => {
          const activeIndex = Math.max(0, steps.findIndex(([stepId]) => stepId === robot.state))
          return { id, title, status: index < activeIndex ? 'done' : index === activeIndex ? 'active' : 'pending' }
        })
      },
      calendar,
      todayOutput,
      weeklyOutput,
      scorecard: requiredMetrics.map((metric) => {
        const observation = todayObservations.find((item) => item.metricId === metric.id)
        return {
          id: metric.id,
          name: metric.name,
          value: formatMetric(metric.id, observation?.numericValue, observation?.booleanValue),
          completed: Boolean(observation)
        }
      }),
      fitness: this.getFitnessSummary(date),
      identity: {
        completed: activeIdentityDefinitions.filter((item) => completedVotes.has(item.id)).length,
        total: activeIdentityDefinitions.length,
        categories: categories.map((category) => {
          const definitions = activeIdentityDefinitions.filter((item) => item.category === category)
          return { name: category, completed: definitions.filter((item) => completedVotes.has(item.id)).length, total: definitions.length }
        })
      },
      recovery: {
        available: recoveryAvailable,
        debtScore: recoveryDebt,
        readinessScore: recoveryState.readinessScore,
        fatigueMultiplier: recoveryState.fatigueMultiplier,
        crashRisk: recoveryState.crashRisk,
        warning: recoveryState.warning,
        prescription: recoveryState.prescription,
        reasons: recoveryState.reasons,
        dailyBattery: energyState.dailyBattery,
        longTermEnergy: energyState.longTermEnergy,
        drainToday: energyState.drainToday,
        rechargeToday: energyState.rechargeToday,
        ledger: energyState.energyLedger,
        signals: [
          { name: 'Sleep', value: signalValue(sleepSignal), severity: sleepSignal.observation ? Number(sleepSignal.observation.numericValue ?? 0) < 6 ? 'bad' : 'good' : 'warning' },
          { name: 'Stress', value: signalValue(stressSignal), severity: stressSignal.observation ? Number(stressSignal.observation.numericValue ?? 0) >= 8 ? 'bad' : Number(stressSignal.observation.numericValue ?? 0) >= 6 ? 'warning' : 'good' : 'warning' },
          { name: 'Deep Work', value: signalValue(workSignal), severity: workSignal.observation && Number(workSignal.observation.numericValue ?? 0) > 360 ? 'warning' : 'good' },
          { name: 'Workout', value: workoutSignal.observation ? signalValue(workoutSignal) : 'Not logged', severity: workoutSignal.observation?.booleanValue ? 'good' : 'warning' }
        ]
      },
      resistance: this.resistanceRecords().filter((item) => this.resistanceDate(item, this.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone) === date).slice(0, 5),
      resistanceStats: this.getResistanceAnalytics(date),
      missions: activeMissions,
      weeklyReview: this.list('weeklyReviews').find((record) => record.kind !== 'performance_week') ?? null,
      systemRules: [
        "If it's not scheduled, it's not real.",
        'Floor maintains the business.',
        'Attack changes the business.',
        'What you tolerate becomes your life.',
        'Review. Adjust. Transcend.'
      ]
    }
  }

  getGuideSummary(date = localDateKey()): GuideSummary {
    const summary = this.getCommandCenterSummary(date)
    const tasks = this.listWorkspaceRecords('db_tasks')
    const activeGoals = this.listWorkspaceRecords('db_goals').filter((goal) => goal.status === 'Active')
    const inputGoals = this.listWorkspaceRecords('db_input_goals').filter((goal) => !['Paused', 'Archived', 'Done'].includes(String(goal.status)))
    const identities = this.listWorkspaceRecords('db_identity_votes').filter((identity) => identity.status !== 'Paused' && this.identityTracksEvidenceOn(identity, date))
    const beliefCases = this.listWorkspaceRecords('db_belief_court')
    const trials = this.listWorkspaceRecords('db_trials')
    const sacrificeLeaks = this.listWorkspaceRecords('db_sacrifice_leaks')
    const driveMaps = this.listWorkspaceRecords('db_drive_vacuum')
    const observations = this.list('observations') as MetricObservation[]
    const resistanceLogs = this.resistanceRecords()
    const driftEvents = this.list('driftEvents')
    const legacySacrifices = this.list('sacrifices')
    const guideEventsDatabase = this.get('workspaceDatabases', 'db_guide_events')
    const guideEventsAvailable = Boolean(guideEventsDatabase && guideEventsDatabase.archived !== true)
    const dateFromOffset = (offset: number): string => {
      const cursor = new Date(`${date}T00:00:00Z`)
      cursor.setUTCDate(cursor.getUTCDate() + offset)
      return localDateKey(cursor)
    }
    const recentDates = new Set(Array.from({ length: 3 }, (_, index) => dateFromOffset(-index)))
    const cardId = (type: GuideSummary['cards'][number]['type'], source: string): string =>
      `guide_${date}_${type}_${safeName(source).slice(0, 80)}`
    const cards: GuideSummary['cards'] = []
    const addCard = (card: Omit<GuideSummary['cards'][number], 'id' | 'createdAt'> & { sourceKey?: string }): void => {
      cards.push({
        ...card,
        id: cardId(card.type, card.sourceKey ?? card.source),
        createdAt: now()
      })
    }

    const riskyFloor = summary.floors
      .filter((floor) => ['rebuild', 'at_risk'].includes(floor.feedbackState) || floor.delta < 0)
      .sort((a, b) => {
        const weight = (floor: CommandCenterSummary['floors'][number]): number =>
          (floor.feedbackState === 'rebuild' ? 3 : floor.feedbackState === 'at_risk' ? 2 : 1) * 100 - floor.reliability
        return weight(b) - weight(a)
      })[0]
    const missingMetrics = summary.scorecard.filter((item) => !item.completed)
    const unscheduledKeyTask = tasks.find((task) => task.keyAction === true && !task.scheduledStart && !['Done', 'Archived'].includes(String(task.status)))
    const dueTask = tasks.find((task) =>
      !['Done', 'Archived'].includes(String(task.status)) &&
      (String(task.status) === 'Doing' || String(task.scheduledStart ?? '').startsWith(date))
    )
    const recentResistance = resistanceLogs.filter((log) => recentDates.has(String(log.date)))
    const unresolvedResistance = recentResistance.find((log) => log.resolved !== true && log.status !== 'Resolved')
    const todayStrategySwitches = observations
      .filter((observation) => observation.date === date && /strategy|switch/i.test(observation.metricId))
      .reduce((sum, observation) => sum + Number(observation.numericValue ?? (observation.booleanValue ? 1 : 0)), 0)
    const recentDrift = driftEvents.filter((event) => recentDates.has(String(event.date)))
    const relapsedSacrifice = sacrificeLeaks.find((leak) => leak.status === 'Relapsed' || Number(leak.relapseCount ?? 0) > 0)
      ?? legacySacrifices.find((leak) => leak.status === 'relapsed')
    const stalledGoal = activeGoals.find((goal) => {
      const hasWhy = String(goal.whyChain ?? '').trim().length > 12
      return !hasWhy || (summary.scores.todayOutputCompletion < 35 && missingMetrics.length >= 2)
    })

    if (riskyFloor) {
      addCard({
        type: 'protect_floor',
        priority: riskyFloor.feedbackState === 'rebuild' ? 96 : 82,
        severity: riskyFloor.feedbackState === 'rebuild' ? 'critical' : 'warning',
        title: `Protect ${riskyFloor.name}`,
        command: `Do the smallest real action that proves ${riskyFloor.name} today.`,
        reason: `${riskyFloor.name} is ${riskyFloor.feedbackState.replace('_', ' ')} with ${riskyFloor.reliability}% reliability and ${riskyFloor.streak} current streak.`,
        consequence: 'If the floor keeps leaking, the OS treats the lower behavior as the real standard.',
        principle: 'Floor flipping: what repeats becomes the floor.',
        source: `${riskyFloor.name}: ${riskyFloor.current ?? 0}/${riskyFloor.desired} ${riskyFloor.unit}`,
        route: '/database/db_floors',
        actionLabel: 'Open floor controls',
        sourceKey: riskyFloor.id
      })
    }

    if (summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55 || summary.recovery.crashRisk === 'high' || summary.recovery.crashRisk === 'critical' || summary.recovery.fatigueMultiplier < 1) {
      addCard({
        type: 'recover_now',
        priority: summary.recovery.crashRisk === 'critical' ? 100 : 88,
        severity: summary.recovery.crashRisk === 'critical' || summary.recovery.dailyBattery <= 20 ? 'critical' : 'warning',
        title: 'Recover before output quality collapses',
        command: 'Start a recovery method before adding more attack load.',
        reason: `Daily battery ${summary.recovery.dailyBattery}%, long-term energy ${summary.recovery.longTermEnergy}%, crash risk ${summary.recovery.crashRisk}.`,
        consequence: 'Rewards are reduced under fatigue; repeated overload drains tomorrow’s starting battery.',
        principle: 'Discipline includes recovery. Capacity is a resource, not a mood.',
        source: summary.recovery.reasons.join(' · ') || summary.recovery.warning,
        route: '/recovery',
        actionLabel: 'Start recovery'
      })
    }

    const promotionFloor = summary.floors.find((floor) => floor.feedbackState === 'promotion_ready')
    if (promotionFloor) {
      addCard({
        type: 'flip_floor',
        priority: 78,
        severity: 'success',
        title: `Confirm ${promotionFloor.name} floor raise`,
        command: 'Review the evidence and decide whether to raise the confirmed floor.',
        reason: `${promotionFloor.promotionReps}/${promotionFloor.promotionRepsRequired} promotion reps are complete.`,
        consequence: 'Accepted floors become the new minimum standard; rejected floors keep gathering evidence.',
        principle: 'Oscillatory lifecycle: only stable evidence earns a new floor.',
        source: `${promotionFloor.name} promotion evidence`,
        route: '/floors',
        actionLabel: 'Review promotion',
        sourceKey: promotionFloor.id
      })
    }

    if (missingMetrics.length) {
      addCard({
        type: 'reality_check',
        priority: 70,
        severity: 'warning',
        title: 'Reality check is incomplete',
        command: `Log ${missingMetrics.slice(0, 3).map((item) => item.name).join(', ')}.`,
        reason: `${missingMetrics.length} dashboard scorecard inputs are missing for ${date}.`,
        consequence: 'Missing evidence blocks floor flips and makes the dashboard lie by omission.',
        principle: 'Metrics judge reality. Every miss is data, not identity.',
        source: missingMetrics.map((item) => item.id).join(', '),
        route: '/metrics',
        actionLabel: 'Open trackables'
      })
    }

    if (unscheduledKeyTask) {
      addCard({
        type: 'schedule_key_task',
        priority: 66,
        severity: 'warning',
        title: 'Key action is not scheduled',
        command: `Schedule "${String(unscheduledKeyTask.title)}" or delete it as fake work.`,
        reason: 'A key action exists without a time block.',
        consequence: 'Unscheduled intentions do not change the floor.',
        principle: "If it's not scheduled, it's not real.",
        source: String(unscheduledKeyTask.title),
        route: '/database/db_tasks',
        actionLabel: 'Schedule task',
        sourceKey: unscheduledKeyTask.id
      })
    }

    if (dueTask || summary.todayOutput.some((item) => item.completion < 100)) {
      const output = summary.todayOutput.find((item) => item.completion < 100)
      addCard({
        type: 'start_attack_block',
        priority: 62,
        severity: 'info',
        title: dueTask ? `Attack block: ${String(dueTask.title)}` : 'Start today’s output block',
        command: dueTask ? `Work on "${String(dueTask.title)}" now.` : `Move ${output?.name ?? 'the leading output'} toward its floor target.`,
        reason: dueTask ? 'This task is scheduled or already marked Doing.' : `Today’s output is ${summary.scores.todayOutputCompletion}% complete.`,
        consequence: 'Attack blocks create new evidence; passive planning does not.',
        principle: 'Single-task focus: one battle, one proof, then review.',
        source: dueTask ? String(dueTask.title) : `${output?.current ?? 0}/${output?.target ?? 0} ${output?.name ?? 'output'}`,
        route: dueTask ? '/database/db_tasks' : '/metrics',
        actionLabel: dueTask ? 'Open task' : 'Log output'
      })
    }

    const resistanceMissing = !summary.resistance.length && (summary.scores.todayOutputCompletion < 60 || Boolean(riskyFloor))
    if (resistanceMissing) {
      addCard({
        type: 'log_resistance',
        priority: 58,
        severity: 'info',
        title: 'Name the resistance pattern',
        command: 'Log the resistance instead of letting it stay vague.',
        reason: 'Performance pressure is visible, but no resistance event has been named today.',
        consequence: 'Unnamed resistance repeats as environment; named resistance becomes a target.',
        principle: 'Trial by fire: resistance is the map to the next exposure.',
        source: `Output ${summary.scores.todayOutputCompletion}% · floor ${summary.scores.floorCompletion}%`,
        route: '/database/db_resistance',
        actionLabel: 'Log resistance'
      })
    }

    const painSignals = [
      riskyFloor ? `floor leak: ${riskyFloor.name}` : '',
      missingMetrics.length >= 2 ? `${missingMetrics.length} missing reality inputs` : '',
      !recentResistance.length && (Boolean(riskyFloor) || missingMetrics.length >= 2 || summary.scores.todayOutputCompletion < 60) ? 'resistance not named in the last 3 days' : '',
      summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55 ? `energy strain: daily ${summary.recovery.dailyBattery}%, reserve ${summary.recovery.longTermEnergy}%` : '',
      unscheduledKeyTask ? `unscheduled key action: ${String(unscheduledKeyTask.title)}` : '',
      todayStrategySwitches > 0 ? `${todayStrategySwitches} strategy switch attempt${todayStrategySwitches === 1 ? '' : 's'}` : ''
    ].filter(Boolean)
    if (painSignals.length >= 2) {
      const overworkCrash = (summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55) && (summary.recovery.drainToday > summary.recovery.rechargeToday || summary.scores.todayOutputCompletion >= 60)
      const planningTrap = Boolean(unscheduledKeyTask) && summary.scores.todayOutputCompletion < 60
      const avoidanceBlindSpot = missingMetrics.length >= 2 && !recentResistance.length
      const strategySwitching = todayStrategySwitches > 0
      const identityLeak = Boolean(riskyFloor) && identities.some((identity) => Number(identity.reps ?? 0) < Number(identity.adoptionThreshold ?? 100))
      const painCyclePattern =
        overworkCrash ? 'Overwork crash loop' :
        strategySwitching ? 'Strategy switching' :
        planningTrap ? 'Planning trap' :
        avoidanceBlindSpot ? 'Avoidance blind spot' :
        identityLeak ? 'Identity leak' :
        riskyFloor ? 'Floor leak' :
        'Resistance loop'
      const interruptProtocol =
        painCyclePattern === 'Overwork crash loop' ? 'Start one recovery method now, then protect only the smallest non-negotiable floor.' :
        painCyclePattern === 'Strategy switching' ? 'Quarantine the new idea until weekly review, then execute the current next action for five minutes.' :
        painCyclePattern === 'Planning trap' ? 'Schedule the key action immediately or start an ugly five-minute rep without changing the system.' :
        painCyclePattern === 'Avoidance blind spot' ? 'Log the resistance pattern, then complete one tiny proof before any more planning.' :
        painCyclePattern === 'Identity leak' ? 'Pick one linked identity behavior and finish it today, even at minimum viable quality.' :
        painCyclePattern === 'Floor leak' ? 'Protect the leaking floor with the smallest real rep. Do not chase the ceiling first.' :
        'Name the resistance and convert it into one concrete five-minute action.'
      addCard({
        type: 'pain_action',
        priority: overworkCrash ? 94 : planningTrap || avoidanceBlindSpot ? 86 : 76,
        severity: overworkCrash || painSignals.length >= 4 ? 'critical' : 'warning',
        title: painCyclePattern,
        command: interruptProtocol,
        reason: painSignals.join(' · '),
        consequence: 'If this loop stays unnamed, the app can track the damage but cannot break the pattern.',
        principle: 'Trial by fire: the pain pattern is the next gate, not a reason to redesign the system.',
        source: painSignals.join(' | '),
        painCyclePattern,
        interruptProtocol,
        route: painCyclePattern === 'Overwork crash loop' ? '/recovery' : painCyclePattern === 'Planning trap' ? '/database/db_tasks' : '/database/db_resistance',
        actionLabel: painCyclePattern === 'Overwork crash loop' ? 'Start recovery' : painCyclePattern === 'Planning trap' ? 'Open tasks' : 'Log resistance',
        sourceKey: painCyclePattern
      })
    }

    const matchingBeliefCase = riskyFloor
      ? beliefCases.find((item) =>
          item.status !== 'Proved' &&
          (item.floorId === riskyFloor.id || String(item.title ?? '').toLowerCase().includes(riskyFloor.name.toLowerCase()))
        )
      : undefined
    if (riskyFloor && !matchingBeliefCase && (riskyFloor.reliability < 50 || riskyFloor.streak === 0 || resistanceMissing)) {
      addCard({
        type: 'belief_court',
        priority: 72,
        severity: 'warning',
        title: 'Open a belief case',
        command: `Create a Belief Court case for why ${riskyFloor.name} keeps slipping.`,
        reason: `${riskyFloor.name} is not only a metric problem; repeated floor leaks usually hide a belief or identity assumption.`,
        consequence: 'Without a belief case, you may keep attacking symptoms while the old belief keeps regenerating the behavior.',
        principle: 'Belief court: expose the belief, test it, and collect denying evidence.',
        source: `${riskyFloor.name}: ${riskyFloor.reliability}% reliability, ${riskyFloor.streak} streak`,
        route: '/database/db_belief_court',
        actionLabel: 'Open Belief Court',
        sourceKey: riskyFloor.id
      })
    }

    const trialToday = trials.some((trial) => String(trial.date ?? '').startsWith(date) && trial.status !== 'Completed')
    if (!trialToday && (unresolvedResistance || resistanceMissing) && (summary.scores.todayOutputCompletion < 80 || Boolean(riskyFloor))) {
      const resistanceType = String(unresolvedResistance?.resistanceType ?? unresolvedResistance?.title ?? 'pain_avoidance')
      addCard({
        type: 'trial_mode',
        priority: 68,
        severity: 'warning',
        title: 'Convert resistance into a trial',
        command: 'Create one graded trial: define the minimum rep, rate pain before, do it, then rate pain after.',
        reason: unresolvedResistance ? `Unresolved resistance is active: ${resistanceType}.` : 'Resistance is implied by the evidence but has not been converted into exposure.',
        consequence: 'Resistance that is only logged becomes autobiography. Resistance converted into a trial becomes training.',
        principle: 'Trial by fire: meet resistance with a controlled rep, not with more analysis.',
        source: resistanceType,
        route: '/database/db_trials',
        actionLabel: 'Create trial',
        sourceKey: resistanceType
      })
    }

    const sacrificeDrift = recentDrift.find((event) => /sacrifice|browser|distraction|strategy/i.test(`${String(event.type ?? '')} ${String(event.note ?? '')}`))
    if (relapsedSacrifice || sacrificeDrift) {
      addCard({
        type: 'sacrifice_leak',
        priority: 84,
        severity: 'warning',
        title: 'Contain the sacrifice leak',
        command: 'Write the environment change that makes this leak harder to repeat.',
        reason: relapsedSacrifice ? `Relapse logged: ${String(relapsedSacrifice.title ?? 'sacrifice leak')}.` : `Recent drift suggests an environment leak: ${String(sacrificeDrift?.type ?? 'drift')}.`,
        consequence: 'If the leak stays available, discipline has to fight the same battle every day.',
        principle: 'Sacrifice audit: remove the competing behavior safely and concretely.',
        source: String(relapsedSacrifice?.title ?? sacrificeDrift?.note ?? sacrificeDrift?.type ?? 'sacrifice leak'),
        route: '/database/db_sacrifice_leaks',
        actionLabel: 'Open leaks',
        sourceKey: String(relapsedSacrifice?.id ?? sacrificeDrift?.id ?? 'sacrifice')
      })
    }

    const driveMap = stalledGoal ? driveMaps.find((map) => map.goalId === stalledGoal.id && map.status !== 'Retired') : undefined
    if (stalledGoal && (!driveMap || driveMap.status === 'Flat')) {
      addCard({
        type: 'drive_vacuum',
        priority: 64,
        severity: 'info',
        title: 'Recharge the drive map',
        command: `Reconnect "${String(stalledGoal.title)}" to its why-chain and next proof.`,
        reason: !driveMap ? 'The active goal has no Drive Vacuum map.' : 'The Drive Vacuum map is marked flat while output pressure is visible.',
        consequence: 'When the goal loses emotional charge, the system becomes a checklist you eventually ignore.',
        principle: 'Drive vacuum: reconnect the goal to consequence, identity, and one visible proof.',
        source: String(stalledGoal.title),
        route: '/database/db_drive_vacuum',
        actionLabel: 'Open drive map',
        sourceKey: stalledGoal.id
      })
    }

    const needsFloorReview = Boolean(promotionFloor || riskyFloor)
    const reviewExists = this.listWorkspaceRecords('db_reviews').some((review) => String(review.weekStart ?? review.date ?? '').startsWith(date) || (review.status === 'Open' && /floor/i.test(String(review.title ?? ''))))
    if (needsFloorReview && !reviewExists && (new Date(`${date}T00:00:00Z`).getUTCDay() === 0 || promotionFloor)) {
      addCard({
        type: 'floor_review',
        priority: promotionFloor ? 80 : 60,
        severity: promotionFloor ? 'success' : 'info',
        title: 'Run floor flip review',
        command: 'Review evidence, recovery cost, belief leak, and decide: raise, hold, or deload.',
        reason: promotionFloor ? `${promotionFloor.name} is promotion-ready.` : `${riskyFloor?.name ?? 'A floor'} needs a weekly decision.`,
        consequence: 'Without a review ceremony, floors either inflate from hype or stay stuck after enough proof exists.',
        principle: 'Oscillatory lifecycle: only stable evidence earns a new floor.',
        source: promotionFloor?.name ?? riskyFloor?.name ?? 'floor review',
        route: '/weekly-review',
        actionLabel: 'Open review',
        sourceKey: promotionFloor?.id ?? riskyFloor?.id ?? 'floor_review'
      })
    }

    const identityNeedingEvidence = identities.find((identity) => {
      const trackFrom = dateValueKey(identity.trackFrom)
      const trackUntil = dateValueKey(identity.trackUntil)
      const count = this.list('identityVoteLogs').filter((log) => {
        const evidenceDate = dateValueKey(log.date)
        return log.definitionId === identity.id && log.completed === true && Boolean(evidenceDate && evidenceDate <= date && (!trackFrom || evidenceDate >= trackFrom) && (!trackUntil || evidenceDate <= trackUntil))
      }).length
      return count < Number(identity.adoptionThreshold ?? 100)
    })
    if (identityNeedingEvidence) {
      addCard({
        type: 'review_belief',
        priority: 46,
        severity: 'info',
        title: `Prove: ${String(identityNeedingEvidence.title)}`,
        command: 'Complete one linked behavior that casts evidence for this identity.',
        reason: 'Identity adoption advances only through linked actions, habits, tasks, workflow, metrics, or recovery.',
        consequence: 'Beliefs without confirming evidence stay motivational, not operational.',
        principle: 'Belief system: confirming evidence rewrites identity.',
        source: String(identityNeedingEvidence.title),
        route: '/database/db_identity_votes',
        actionLabel: 'Configure evidence',
        sourceKey: identityNeedingEvidence.id
      })
    }

    const hour = new Date().getHours()
    const nightStep = this.getWorkflowRun(date).steps.find((step) => /night|review/i.test(step.title))
    if (hour >= 19 && nightStep?.status !== 'Done') {
      addCard({
        type: 'night_review',
        priority: 74,
        severity: 'warning',
        title: 'Close the loop tonight',
        command: 'Run Night Review before the day decays into memory.',
        reason: 'The review step is still open and it is late enough to close evidence.',
        consequence: 'No review means no clean learning loop for tomorrow.',
        principle: 'Review. Adjust. Transcend.',
        source: nightStep?.title ?? 'Night Review',
        route: '/robot',
        actionLabel: 'Open workflow'
      })
    }

    if (!cards.length) {
      addCard({
        type: 'start_attack_block',
        priority: 40,
        severity: 'success',
        title: 'System stable',
        command: 'Pick the highest-leverage task and create one clean proof.',
        reason: 'No urgent floor, energy, resistance, or evidence gaps are currently blocking execution.',
        consequence: 'Stable days are where the next floor gets quietly built.',
        principle: 'Protect the floor. Cast the votes. Repeat.',
        source: 'Command center clear',
        route: '/database/db_tasks',
        actionLabel: 'Open tasks'
      })
    }

    const sorted = cards.sort((a, b) => b.priority - a.priority).slice(0, 8)
    if (guideEventsAvailable) {
      for (const card of sorted) {
        if (!this.getWorkspaceRecord('db_guide_events', card.id)) {
          this.saveWorkspaceRecord('db_guide_events', {
            id: card.id,
            title: card.command,
            status: 'Open',
            date,
            type: card.type,
            severity: card.severity,
            priority: card.priority,
            principle: card.principle,
            source: card.source,
            painCyclePattern: card.painCyclePattern,
            interruptProtocol: card.interruptProtocol,
            reason: card.reason,
            consequence: card.consequence,
            route: card.route
          })
        }
      }
    }

    const primaryCard = sorted[0] ?? null
    const state: GuideSummary['state'] =
      primaryCard?.type === 'recover_now' ? 'recover' :
      ['night_review', 'weekly_review', 'reality_check'].includes(String(primaryCard?.type)) ? 'review' :
      summary.war || activeGoals.length ? 'attack' : 'setup'
    const activeStepByType: Partial<Record<GuideCard['type'], GuideSummary['runbook']['activeStepId']>> = {
      reality_check: 'reality_audit',
      drive_vacuum: 'outcome_goal',
      protect_floor: 'floor_design',
      flip_floor: 'weekly_floor_review',
      floor_review: 'weekly_floor_review',
      schedule_key_task: 'calendar_commitment',
      start_attack_block: 'daily_execution',
      log_resistance: 'pain_resistance',
      trial_mode: 'pain_resistance',
      pain_action: 'pain_resistance',
      recover_now: 'recovery_capacity',
      night_review: 'night_review',
      review_belief: 'identity_belief',
      belief_court: 'identity_belief',
      sacrifice_leak: 'pain_resistance'
    }
    const activeStepId = activeStepByType[primaryCard?.type ?? 'start_attack_block'] ?? (
      !activeGoals.length ? 'outcome_goal' :
      !inputGoals.length ? 'input_design' :
      !summary.floors.length ? 'floor_design' :
      missingMetrics.length ? 'reality_audit' :
      unscheduledKeyTask ? 'calendar_commitment' :
      summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55 ? 'recovery_capacity' :
      identityNeedingEvidence ? 'identity_belief' :
      'daily_execution'
    )
    const stepStatus = (id: GuideSummary['runbook']['activeStepId'], done: boolean, atRisk = false, locked = false): GuideSummary['runbook']['steps'][number]['status'] => {
      if (id === activeStepId) return atRisk ? 'at_risk' : 'current'
      if (atRisk) return 'at_risk'
      if (done) return 'done'
      return locked ? 'locked' : 'current'
    }
    const allOutputComplete = summary.todayOutput.length > 0 && summary.todayOutput.every((item) => item.completion >= 100)
    const hasScheduledAction = tasks.some((task) => !['Done', 'Archived'].includes(String(task.status)) && String(task.scheduledStart ?? '').startsWith(date))
    const runbookSteps: GuideSummary['runbook']['steps'] = [
      {
        id: 'reality_audit',
        title: 'Reality Audit',
        doctrine: 'Metrics judge reality.',
        status: stepStatus('reality_audit', missingMetrics.length === 0, missingMetrics.length > 0),
        evidence: missingMetrics.length ? `${missingMetrics.length} inputs missing today.` : 'Required evidence is logged.',
        route: '/metrics',
        actionLabel: 'Log evidence'
      },
      {
        id: 'outcome_goal',
        title: 'Outcome Goal',
        doctrine: 'Define the win before designing the system.',
        status: stepStatus('outcome_goal', activeGoals.length > 0, activeGoals.length === 0),
        evidence: activeGoals.length ? `${activeGoals.length} active goal${activeGoals.length === 1 ? '' : 's'}.` : 'No active outcome goal.',
        route: '/database/db_goals',
        actionLabel: 'Set goal'
      },
      {
        id: 'input_design',
        title: 'Input Design',
        doctrine: 'Reverse-engineer the controllable inputs.',
        status: stepStatus('input_design', inputGoals.length > 0, activeGoals.length > 0 && inputGoals.length === 0, activeGoals.length === 0),
        evidence: inputGoals.length ? `${inputGoals.length} input goal${inputGoals.length === 1 ? '' : 's'} connected.` : 'No measurable input goals yet.',
        route: '/database/db_input_goals',
        actionLabel: 'Design inputs'
      },
      {
        id: 'floor_design',
        title: 'Floor Design',
        doctrine: 'What repeats becomes the floor.',
        status: stepStatus('floor_design', summary.floors.length > 0 && !riskyFloor, Boolean(riskyFloor), inputGoals.length === 0),
        evidence: riskyFloor ? `${riskyFloor.name} is ${riskyFloor.feedbackState.replace('_', ' ')}.` : `${summary.floors.length} floor${summary.floors.length === 1 ? '' : 's'} tracked.`,
        route: '/database/db_floors',
        actionLabel: 'Configure floors'
      },
      {
        id: 'calendar_commitment',
        title: 'Calendar Commitment',
        doctrine: "If it is not scheduled, it is not real.",
        status: stepStatus('calendar_commitment', !unscheduledKeyTask && hasScheduledAction, Boolean(unscheduledKeyTask), inputGoals.length === 0),
        evidence: unscheduledKeyTask ? `Unscheduled key action: ${String(unscheduledKeyTask.title)}.` : hasScheduledAction ? 'A real block exists today.' : 'No scheduled action today.',
        route: '/database/db_tasks',
        actionLabel: 'Schedule action'
      },
      {
        id: 'daily_execution',
        title: 'Daily Execution',
        doctrine: 'One proof before more planning.',
        status: stepStatus('daily_execution', allOutputComplete, summary.scores.todayOutputCompletion < 60 && summary.todayOutput.length > 0, !hasScheduledAction && !dueTask),
        evidence: summary.todayOutput.length ? `Today output ${summary.scores.todayOutputCompletion}%.` : 'Pick an output metric to attack.',
        route: dueTask ? '/database/db_tasks' : '/metrics',
        actionLabel: dueTask ? 'Open task' : 'Log output'
      },
      {
        id: 'pain_resistance',
        title: 'Pain / Resistance',
        doctrine: 'Resistance is the gate, not a bug.',
        status: stepStatus('pain_resistance', painSignals.length < 2 || recentResistance.length > 0, painSignals.length >= 2 || Boolean(unresolvedResistance)),
        evidence: painSignals.length >= 2 ? `${painSignals.length} pain-cycle signals.` : recentResistance.length ? 'Resistance is named.' : 'No obvious pain cycle.',
        route: '/database/db_trials',
        actionLabel: 'Run trial'
      },
      {
        id: 'recovery_capacity',
        title: 'Recovery Capacity',
        doctrine: 'Discipline debt must be paid before it compounds.',
        status: stepStatus('recovery_capacity', summary.recovery.dailyBattery > 35 && summary.recovery.longTermEnergy > 55, summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55),
        evidence: `Daily ${summary.recovery.dailyBattery}%, reserve ${summary.recovery.longTermEnergy}%.`,
        route: '/recovery',
        actionLabel: 'Open recovery'
      },
      {
        id: 'night_review',
        title: 'Night Review',
        doctrine: 'Close the loop before memory edits the evidence.',
        status: stepStatus('night_review', hour < 19 || nightStep?.status === 'Done', hour >= 19 && nightStep?.status !== 'Done'),
        evidence: hour >= 19 ? String(nightStep?.status ?? 'Not started') : 'Opens tonight.',
        route: '/robot',
        actionLabel: 'Review day'
      },
      {
        id: 'weekly_floor_review',
        title: 'Weekly Floor Review',
        doctrine: 'Raise, hold, or deload only after evidence.',
        status: stepStatus('weekly_floor_review', reviewExists && !promotionFloor, Boolean(promotionFloor || (riskyFloor && !reviewExists))),
        evidence: promotionFloor ? `${promotionFloor.name} is ready for review.` : reviewExists ? 'Review draft exists.' : 'No review required yet.',
        route: '/weekly-review',
        actionLabel: 'Review floors'
      },
      {
        id: 'identity_belief',
        title: 'Identity / Belief',
        doctrine: 'Identity is adopted through repeated proof.',
        status: stepStatus('identity_belief', !identityNeedingEvidence && !matchingBeliefCase, Boolean(identityNeedingEvidence || matchingBeliefCase)),
        evidence: identityNeedingEvidence ? `${String(identityNeedingEvidence.title)} needs proof.` : matchingBeliefCase ? 'Belief case is open.' : 'Identity evidence is stacking.',
        route: identityNeedingEvidence ? '/database/db_identity_votes' : '/database/db_belief_court',
        actionLabel: 'Update belief'
      }
    ]
    const runbookCompletion = Math.round(runbookSteps.filter((step) => step.status === 'done').length / runbookSteps.length * 100)
    const commandByStep: Record<GuideSummary['runbook']['activeStepId'], string> = {
      reality_audit: 'Reality Audit: log the missing evidence.',
      outcome_goal: 'Outcome Goal: define the win.',
      input_design: 'Input Design: connect the controllable inputs.',
      floor_design: 'Floor Design: protect or configure the weak floor.',
      calendar_commitment: 'Calendar Commitment: schedule the next real action.',
      daily_execution: 'Daily Execution: complete one proof before more planning.',
      pain_resistance: 'Pain / Resistance: name the pattern, then run one tiny trial.',
      recovery_capacity: 'Recovery Capacity: recover before adding more load.',
      night_review: 'Night Review: close the day with evidence.',
      weekly_floor_review: 'Weekly Floor Review: raise, hold, or deload from evidence.',
      identity_belief: 'Identity / Belief: cast one proof for the person you are becoming.'
    }
    return {
      date,
      command: commandByStep[activeStepId] ?? primaryCard?.command ?? 'Define the next proof.',
      state,
      primaryCard,
      cards: sorted,
      runbook: {
        activeStepId,
        completion: runbookCompletion,
        steps: runbookSteps
      },
      principles: [
        { name: 'Reality', status: missingMetrics.length ? 'needs_evidence' : 'clear', detail: missingMetrics.length ? `${missingMetrics.length} metrics still missing.` : 'Required evidence is logged.' },
        { name: 'Floor', status: riskyFloor ? 'at_risk' : 'clear', detail: riskyFloor ? `${riskyFloor.name} needs protection.` : 'Visible floors are stable enough for today.' },
        { name: 'Energy', status: summary.recovery.dailyBattery <= 35 || summary.recovery.longTermEnergy <= 55 ? 'at_risk' : 'clear', detail: `Daily ${summary.recovery.dailyBattery}%, reserve ${summary.recovery.longTermEnergy}%.` },
        { name: 'Identity', status: identityNeedingEvidence ? 'needs_evidence' : 'clear', detail: identityNeedingEvidence ? `${String(identityNeedingEvidence.title)} needs a linked proof.` : 'Identity evidence is stacking.' },
        { name: 'Pain Cycle', status: painSignals.length >= 2 ? 'at_risk' : 'clear', detail: painSignals.length >= 2 ? `${painSignals.length} loop signals detected.` : 'No repeated pain loop detected.' }
      ]
    }
  }

  getGamificationSummary(date = localDateKey()): GamificationSummary {
    this.ensureProgressionMigration()
    const rewards = this.progressionEvents().map((event) => ({ ...event, category: event.source })) as unknown as EntityRecord[]
    const totalXp = rewards.reduce((sum, reward) => sum + Number(reward.xp ?? 0), 0)
    const coins = rewards.reduce((sum, reward) => sum + Number(reward.coins ?? 0), 0)
    const gems = 0
    const todayXp = rewards.filter((reward) => reward.date === date).reduce((sum, reward) => sum + Number(reward.xp ?? 0), 0)
    const xpState = this.getXpLevelState(totalXp)
    const masteryRank = xpState.level
    const currentRankXp = xpState.currentRankXp
    const nextRankXp = xpState.nextRankXp
    const masteryTitle = xpState.title
    const rewardMultiplier = xpState.rewardMultiplier
    const rewardDates = new Set(rewards.filter((reward) => Number(reward.xp ?? 0) > 0).map((reward) => String(reward.date)))
    const recoveryDates = new Set(this.list('recoveryLogs')
      .filter((log) => ['floor_only', 'light_day', 'full_recovery'].includes(String(log.recoveryPrescription ?? log.prescription ?? '').toLowerCase()))
      .map((log) => String(log.date)))
    const previousDate = (value: string): string => {
      const current = new Date(`${value}T00:00:00Z`)
      current.setUTCDate(current.getUTCDate() - 1)
      return localDateKey(current)
    }
    let cursor = date
    let streak = 0
    while (rewardDates.has(cursor) || recoveryDates.has(cursor)) {
      streak += 1
      cursor = previousDate(cursor)
    }
    const taskXp = (task: EntityRecord): number => {
      const difficultyXp: Record<string, number> = { Trivial: 5, Standard: 15, Hard: 35, Boss: 75 }
      return Number(task.xpReward ?? difficultyXp[String(task.difficulty ?? 'Standard')] ?? 15) + (task.keyAction === true ? 10 : 0)
    }
    const taskQuests = this.listWorkspaceRecords('db_tasks')
      .filter((task) => task.status !== 'Done')
      .sort((a, b) => Number(Boolean(b.keyAction)) - Number(Boolean(a.keyAction)))
      .slice(0, 4)
      .map((task) => ({ id: `quest_task_${task.id}`, title: String(task.title), kind: task.keyAction === true ? 'key action' : 'task', xp: taskXp(task), completed: false, route: '/database/db_tasks' }))
    const workflowQuests = this.getWorkflowRun(date).steps.filter((step) => step.status !== 'Done').slice(0, 2)
      .map((step) => ({ id: `quest_workflow_${step.id}`, title: step.title, kind: 'daily workflow', xp: Number(step.xpReward ?? 5), completed: false, route: '/robot' }))
    const categoryCount = (category: string): number => rewards.filter((reward) => reward.category === category).length
    const identityReps = this.list('identityVoteLogs').filter((log) => log.completed === true).length
    const evidenceCounts: Record<string, number> = {
      rewards: rewards.length,
      streak,
      identity_reps: identityReps,
      floor_promotions: categoryCount('floor'),
      tasks: categoryCount('task'),
      missions: categoryCount('mission')
    }
    const achievements = this.listWorkspaceRecords('db_achievements')
      .filter((record) => record.status !== 'Paused')
      .map((record) => {
        const target = Math.max(1, Number(record.target ?? 1))
        const rawProgress = Number(evidenceCounts[String(record.conditionType)] ?? 0)
        return {
          id: record.id,
          title: String(record.title),
          description: String(record.description ?? ''),
          progress: Math.min(target, rawProgress),
          target,
          achieved: rawProgress >= target
        }
      })
    const nextAchievement = achievements.filter((achievement) => !achievement.achieved).sort((a, b) => (b.progress / b.target) - (a.progress / a.target))[0] ?? null
    return {
      totalXp,
      todayXp,
      coins,
      gems,
      masteryRank,
      masteryTitle,
      currentRankXp,
      nextRankXp,
      rewardMultiplier,
      streak,
      streakProtected: recoveryDates.has(date),
      quests: [...taskQuests, ...workflowQuests].slice(0, 5),
      achievements,
      nextAchievement,
      recentRewards: rewards.slice(0, 8)
    }
  }

  quickCapture(kind: QuickCaptureKind, payload: Record<string, unknown>): EntityRecord {
    const date = String(payload.date ?? localDateKey())
    const id = `${kind}_${randomUUID()}`
    if (kind === 'task') {
      throw new Error('Quick Tasks are retired. Capture a note, metric, or resistance instead.')
    }
    if (kind === 'mission') {
      throw new Error('Missions are retired. Use an Input Goal or a note instead.')
    }
    if (kind === 'resistance') {
      const resistanceType = payload.resistanceType === 'burnout_claim'
        ? 'burnout'
        : isResistanceType(payload.resistanceType) ? payload.resistanceType : 'uncertainty'
      const exactThought = String(payload.note ?? payload.rawThought ?? payload.title ?? 'Resistance captured')
      return this.saveWorkspaceRecord('db_resistance', {
        id,
        title: String(payload.title ?? resistanceTypeLabel(resistanceType)),
        status: 'Observed',
        date,
        exactThought,
        rawThought: exactThought,
        resistanceType,
        severity: String(payload.severity ?? 'medium'),
        defeated: false,
        resolved: false
      })
    }
    if (kind === 'metric') {
      const metricId = String(payload.metricId ?? '')
      if (!this.get('metrics', metricId)) throw new Error('Select a valid metric.')
      return this.logObservation({
        id: `observation_${metricId}_${date}`,
        metricId,
        date,
        numericValue: typeof payload.value === 'number' ? payload.value : Number(payload.value),
        booleanValue: null,
        textValue: null,
        source: 'quick_capture'
      }) as EntityRecord
    }
    return this.upsert('ideas', {
      id,
      date,
      title: String(payload.title ?? 'New note'),
      note: String(payload.note ?? ''),
      status: 'quarantined',
      source: 'quick_capture'
    })
  }

  private readDailyContext(date = localDateKey()): DayGateContext {
    const id = `daily_session_${date}`
    const session = this.get('dailySessions', id)
    const requiredMetricIds = this.exportPreset().metrics
      .filter((metric) => metric.active && metric.requiredForDayClose)
      .map((metric) => metric.id)
    const observed = new Set(
      (this.list('observations') as MetricObservation[])
        .filter((observation) => observation.date === date)
        .map((observation) => observation.metricId)
    )
    const requiredVoteIds = this.exportPreset().identityVotes
      .filter((vote) => vote.active && vote.required && this.identityTracksEvidenceOn(vote, date))
      .map((vote) => vote.id)
    const completedVotes = new Set(
      this.list('identityVoteLogs')
        .filter((vote) => vote.date === date && vote.completed === true)
        .map((vote) => String(vote.definitionId))
    )
    const persisted = (session?.context as Partial<DayGateContext> | undefined) ?? {}
    const context: DayGateContext = {
      bootCompleted: persisted.bootCompleted ?? false,
      floorChecked: persisted.floorChecked ?? false,
      activeMissionScheduled: this.list('missions').some(
        (mission) => mission.scheduled === true && mission.status === 'active'
      ),
      attackCompleted: persisted.attackCompleted ?? false,
      engineCompleted: persisted.engineCompleted ?? false,
      requiredMetricsComplete: requiredMetricIds.every((idValue) => observed.has(idValue)),
      requiredIdentityVotesComplete: requiredVoteIds.every((idValue) => completedVotes.has(idValue)),
      recoveryChecked: this.list('recoveryLogs').some(
        (log) => log.date === date && log.checkComplete !== false
      ),
      nightReviewComplete: this.list('dailyReviews').some((review) => review.date === date)
    }
    return context
  }

  getDailyContext(date = localDateKey()): DayGateContext {
    const context = this.readDailyContext(date)
    const id = `daily_session_${date}`
    this.upsert('dailySessions', { id, date, context, state: deriveRobotState(context), closed: false })
    return context
  }

  getRobotState(date?: string): { state: RobotState; context: DayGateContext } {
    // Dashboard/HUD polling must be a pure read. Persist the daily session only
    // from explicit workflow mutations such as advanceRobot or closeDay.
    const context = this.readDailyContext(date)
    return { state: deriveRobotState(context), context }
  }

  advanceRobot(state: RobotState, date = localDateKey()) {
    const context = advanceRobotContext(state, this.getDailyContext(date))
    const nextState = deriveRobotState(context)
    this.upsert('dailySessions', {
      id: `daily_session_${date}`,
      date,
      context,
      state: nextState,
      closed: nextState === 'shutdown_complete'
    })
    return { state: nextState, context }
  }

  closeDay(date = localDateKey()) {
    const context = this.getDailyContext(date)
    const result = canCloseDay(context)
    if (result.closed) {
      this.upsert('dailySessions', {
        id: `daily_session_${date}`,
        date,
        context,
        state: 'shutdown_complete',
        closed: true,
        closedAt: now()
      })
      this.applyDailyCompletionRewards(date)
    }
    return result
  }

  runWeeklyReview(weekStart: string): EntityRecord {
    const start = new Date(`${weekStart}T00:00:00Z`)
    const end = new Date(start)
    end.setUTCDate(end.getUTCDate() + 6)
    const weekEnd = localDateKey(end)
    const floors = this.calculateFloors(weekEnd)
    const level = this.evaluateLevel(weekEnd)
    const lagging = floors
      .filter((floor) => !floor.flipped)
      .sort((a, b) => a.coverage - b.coverage)[0]
    const missions = this.generateMissions()
    const review = this.upsert('weeklyReviews', {
      id: `weekly_${weekStart}`,
      weekStart,
      weekEnd,
      currentLevel: Number(this.getSetting('current_level') ?? 0),
      newLevel: level.currentLevel,
      floorFlipped: floors.some((floor) => floor.flipped),
      mainLaggingDomain: lagging?.floorId ?? '',
      mainResistancePattern: this.resistanceRecords()[0]?.resistanceType ?? '',
      sacrificeLeak: this.list('sacrifices').find((item) => item.status === 'relapsed')?.title ?? '',
      nextMissionId: missions.find((mission) => mission.status === 'proposed')?.id ?? '',
      nextFloorStatement: lagging ? `Raise ${lagging.floorId} from ${lagging.currentFloor ?? 'unmapped'}.` : 'Maintain the flipped floors.',
      oneRuleNextWeek: 'Schedule the highest-leverage floor mission before optional work.',
      status: 'draft'
    })
    return review
  }

  doctrineSearch(query: string): Array<{ id: string; title: string; content: string }> {
    if (!query.trim()) return []
    return this.db
      .prepare('SELECT doc_id AS id, title, snippet(doctrine_fts, 2, "", "", " … ", 24) AS content FROM doctrine_fts WHERE doctrine_fts MATCH ? LIMIT 40')
      .all(query) as Array<{ id: string; title: string; content: string }>
  }

  async backup(destination: string): Promise<void> {
    await backupDatabase(this.db, destination)
  }

  exportAll(): Record<string, unknown> {
    const accountingTables = [
      'accounting_books', 'accounting_accounts', 'accounting_categories', 'accounting_entries',
      'accounting_lines', 'accounting_budgets', 'accounting_budget_goals', 'accounting_budget_bucket_ledger', 'accounting_budget_funding_actions', 'accounting_exchange_rates',
      'accounting_metric_mappings', 'accounting_weekly_closes', 'accounting_sync_devices',
      'accounting_sync_events', 'accounting_sync_cursors', 'accounting_conflicts', 'accounting_sync_state'
    ]
    return {
      exportedAt: now(),
      settings: this.getSettings(),
      preset: this.exportPreset(),
      entities: Object.fromEntries(
        (Object.keys(ENTITY_TABLES) as AppEntity[]).map((entity) => [entity, this.list(entity)])
      ),
      sleep: this.db.prepare('SELECT * FROM sleep_logs ORDER BY date DESC').all(),
      accounting: Object.fromEntries(accountingTables.map((table) => [
        table.replace('accounting_', ''),
        this.db.prepare(`SELECT * FROM ${table}`).all()
      ]))
    }
  }

  bootstrap(appVersion: string): BootstrapData {
    const requested: AppEntity[] = [
      'profiles',
      'becomingSelf',
      'ideas',
      'observations',
      'floorSnapshots',
      'identityVoteLogs',
      'resistanceLogs',
      'recoveryLogs',
      'calendarBlocks',
      'browserTabs',
      'doctrineDocs'
    ]
    const workspace = this.workspaceBundle()
    return {
      settings: this.getSettings(),
      activePreset: this.exportPreset(),
      entities: Object.fromEntries(requested.map((entity) => [entity, this.list(entity)])),
      diagnostics: {
        databasePath: this.path,
        appVersion,
        platform: process.platform,
        migrations: this.migrationCount()
      },
      ...workspace
    }
  }

  audit(type: string, detail: Record<string, unknown>): void {
    if (type.startsWith('entity_') && detail.entity === 'auditEvents') return
    const table = ENTITY_TABLES.auditEvents
    const timestamp = now()
    const record = {
      id: randomUUID(),
      type,
      detail,
      createdAt: timestamp
    }
    this.db
      .prepare(`INSERT INTO ${table}(id, data_json, created_at, updated_at) VALUES (?, ?, ?, ?)`)
      .run(record.id, JSON.stringify(record), timestamp, timestamp)
    this.auditWritesSinceRetention += 1
    if (this.auditWritesSinceRetention >= 250) {
      this.auditWritesSinceRetention = 0
      const boundaryRow = this.db.prepare(
        `SELECT MIN(rowid) AS boundary FROM (SELECT rowid FROM ${table} ORDER BY rowid DESC LIMIT ${AUDIT_RETENTION_LIMIT})`
      ).get() as { boundary?: number | null }
      const boundary = Number(boundaryRow?.boundary ?? 0)
      const cutoff = new Date(Date.now() - AUDIT_RETENTION_DAYS * 86_400_000).toISOString()
      this.db.prepare(
        `DELETE FROM ${table} WHERE rowid IN (
           SELECT rowid FROM ${table}
           WHERE rowid < ? AND (created_at < ? OR COALESCE(json_extract(data_json, '$.type'), '') LIKE 'entity_%')
           ORDER BY rowid ASC LIMIT 1000
         )`
      ).run(boundary, cutoff)
    }
  }
}

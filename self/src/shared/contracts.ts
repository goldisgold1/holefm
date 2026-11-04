import { z } from 'zod'
import type { ResistanceType } from './resistance.js'

export const idSchema = z.string().min(1)
export const isoDateSchema = z.string().regex(/^\d{4}-\d{2}-\d{2}$/)

export const valueTypeSchema = z.enum([
  'number',
  'boolean',
  'text',
  'duration_minutes',
  'currency',
  'percent'
])
export type ValueType = z.infer<typeof valueTypeSchema>

export const directionSchema = z.enum(['higher_better', 'lower_better', 'target_range', 'neutral'])
export type Direction = z.infer<typeof directionSchema>

export const aggregationSchema = z.enum([
  'sum',
  'average',
  'count_true',
  'last',
  'min',
  'max',
  'percent_true'
])
export type Aggregation = z.infer<typeof aggregationSchema>

export const domainDefinitionSchema = z.object({
  id: idSchema,
  name: z.string().min(1),
  description: z.string().optional().default(''),
  color: z.string().optional().default('#6ee7b7'),
  icon: z.string().optional().default('circle'),
  sortOrder: z.number().int().default(0),
  active: z.boolean().default(true)
})
export type DomainDefinition = z.infer<typeof domainDefinitionSchema>

export const metricDefinitionSchema = z.object({
  id: idSchema,
  domainId: idSchema,
  name: z.string().min(1),
  description: z.string().optional().default(''),
  unit: z.string().default(''),
  valueType: valueTypeSchema,
  direction: directionSchema,
  aggregation: aggregationSchema,
  inputFrequency: z.enum(['daily', 'weekly', 'monthly', 'on_demand']).default('daily'),
  requiredForDayClose: z.boolean().default(false),
  showInTodayOutput: z.boolean().optional(),
  showInDailyScorecard: z.boolean().optional(),
  targetMin: z.number().optional(),
  targetMax: z.number().optional(),
  energyMode: z.enum(['primary', 'evidence_only', 'independent']).optional(),
  energyCostPerUnit: z.number().min(0).optional(),
  intensityZone: z.number().min(1).max(7).optional(),
  active: z.boolean().default(true)
})
export type MetricDefinition = z.infer<typeof metricDefinitionSchema>

export const floorDefinitionSchema = z.object({
  id: idSchema,
  metricId: idSchema,
  metricIds: z.array(idSchema).optional(),
  habitIds: z.array(idSchema).optional(),
  combineMode: z.enum(['average', 'minimum']).optional(),
  sourceTargets: z.record(z.string(), z.number().positive()).optional(),
  name: z.string().min(1),
  cadence: z.enum(['daily', 'weekly', 'monthly']).optional().default('daily'),
  showOnDashboard: z.boolean().optional().default(true),
  trackFrom: z.string().optional(),
  trackUntil: z.string().optional(),
  currentFloorMethod: z.enum(['manual', 'percentile', 'rolling_average', 'min_sustained', 'count_threshold', 'compliance_rate']),
  percentile: z.number().min(0).max(100).default(25),
  sampleWindowDays: z.number().int().positive().default(14),
  manualFloor: z.number().optional(),
  desiredFloor: z.number(),
  desiredMax: z.number().optional(),
  complianceOperator: z.enum(['>=', '<=', 'between', '==']).default('>='),
  ceilingMethod: z.enum(['percentile', 'max', 'manual']).default('percentile'),
  ceilingPercentile: z.number().min(0).max(100).default(90),
  manualCeiling: z.number().optional(),
  flipRule: z.enum(['consecutive_days', 'days_out_of_window', 'weekly_average']),
  flipConsecutiveDays: z.number().int().positive().default(7),
  flipDaysRequired: z.number().int().positive().default(12),
  flipWindowDays: z.number().int().positive().default(14),
  minimumCoverage: z.number().min(0).max(1).default(0.8),
  confirmedFloor: z.number().optional(),
  previousConfirmedFloor: z.number().optional(),
  promotionEvidenceReps: z.number().int().positive().optional(),
  promotionStep: z.number().positive().optional(),
  activeStage: z.number().int().min(0).max(4).optional(),
  stages: z.array(z.object({
    floor: z.number(),
    roof: z.number()
  })).max(5).optional(),
  active: z.boolean().default(true)
})
export type FloorDefinition = z.infer<typeof floorDefinitionSchema>

export type FloorPromotionCandidate = {
  id: string
  kind?: 'raise' | 'deload'
  floorId: string
  floorName: string
  metricName: string
  unit: string
  currentFloor: number
  suggestedFloor: number
  average: number
  reps: number
  requiredReps: number
  reason?: string
}

export const levelConditionSchema = z.object({
  metricId: idSchema,
  operator: z.enum(['>=', '<=', '==', 'between']),
  value: z.number(),
  valueMax: z.number().optional(),
  windowDays: z.number().int().positive(),
  aggregation: z.enum(['average', 'sum', 'percent_true', 'floor'])
})
export type LevelCondition = z.infer<typeof levelConditionSchema>

export const levelDefinitionSchema = z.object({
  id: idSchema,
  levelNumber: z.number().int().nonnegative(),
  title: z.string().min(1),
  description: z.string().optional().default(''),
  requiredConditions: z.array(levelConditionSchema).default([]),
  unlocks: z.array(z.string()).default([]),
  requiredXp: z.number().nonnegative().optional(),
  xpRequirementMultiplier: z.number().positive().optional(),
  rewardMultiplier: z.number().nonnegative().optional(),
  promotionCoins: z.number().int().nonnegative().optional(),
  promotionGems: z.number().int().nonnegative().optional(),
  active: z.boolean().default(true)
})
export type LevelDefinition = z.infer<typeof levelDefinitionSchema>

export const identityEvidenceRuleSchema = z.object({
  mode: z.enum(['once_daily', 'threshold']).default('once_daily'),
  /** Evidence needed for one repetition. Threshold rules only. */
  threshold: z.number().positive().default(1),
  /** Maximum repetitions this source may cast in one day. */
  dailyCap: z.number().int().positive().default(1),
  /** Use the metric's native value or normalize durations to minutes. */
  thresholdUnit: z.enum(['source', 'minutes']).default('source')
})
export type IdentityEvidenceRule = z.infer<typeof identityEvidenceRuleSchema>

export const identityVoteDefinitionSchema = z.object({
  id: idSchema,
  domainId: idSchema,
  title: z.string().min(1),
  identityStatement: z.string().optional(),
  category: z.enum(['keystone', 'productivity', 'acquisition', 'body', 'mind', 'money', 'lifestyle', 'custom']),
  linkedMetricId: z.string().optional(),
  goalId: z.string().optional(),
  evidenceType: z.enum(['metric', 'floor', 'task', 'project', 'workflow', 'habit', 'recovery', 'manual']).optional(),
  evidenceSourceId: z.string().optional(),
  metricIds: z.array(z.string()).default([]),
  floorIds: z.array(z.string()).default([]),
  projectIds: z.array(z.string()).default([]),
  taskIds: z.array(z.string()).default([]),
  habitIds: z.array(z.string()).default([]),
  recoveryMethodIds: z.array(z.string()).default([]),
  workflowStepIds: z.array(z.string()).default([]),
  evidenceRules: z.record(z.string(), identityEvidenceRuleSchema).default({}),
  required: z.boolean().default(false),
  weight: z.number().int().positive().default(1),
  xpReward: z.number().int().nonnegative().optional(),
  adoptionThreshold: z.number().positive().optional(),
  repCorrection: z.number().int().optional(),
  trackFrom: z.string().optional(),
  trackUntil: z.string().optional(),
  active: z.boolean().default(true)
})
export type IdentityVoteDefinition = z.infer<typeof identityVoteDefinitionSchema>

export const standardDefinitionSchema = z.object({
  id: idSchema,
  domainId: idSchema,
  title: z.string().min(1),
  minimumBehavior: z.string().min(1),
  breachCondition: z.string().min(1),
  breachPenalty: z.string().min(1),
  active: z.boolean().default(true)
})
export type StandardDefinition = z.infer<typeof standardDefinitionSchema>

export const missionTemplateSchema = z.object({
  id: idSchema,
  name: z.string().min(1),
  domainId: idSchema,
  triggerMetricId: z.string().optional(),
  triggerCondition: z.string().optional().default(''),
  difficulty: z.enum(['easy', 'medium', 'hard', 'boss']),
  description: z.string().default(''),
  successCondition: z.string().min(1),
  estimatedMinutes: z.number().int().positive().default(30),
  active: z.boolean().default(true)
})
export type MissionTemplate = z.infer<typeof missionTemplateSchema>

export const protocolDefinitionSchema = z.object({
  id: idSchema,
  name: z.string().min(1),
  triggerTypes: z.array(z.string()).default([]),
  steps: z.array(z.string()).min(1),
  terminalAction: z.string().min(1),
  active: z.boolean().default(true)
})
export type ProtocolDefinition = z.infer<typeof protocolDefinitionSchema>

export const dashboardWidgetDefinitionSchema = z.object({
  id: idSchema,
  title: z.string().min(1),
  type: z.enum([
    'metric_card',
    'floor_card',
    'level_card',
    'streak',
    'chart',
    'next_action',
    'drift_warning',
    'recovery',
    'mission',
    'floor_strip',
    'robot_mode',
    'calendar',
    'scorecard',
    'identity_votes',
    'resistance',
    'weekly_review',
    'system_rules'
  ]),
  metricId: z.string().optional(),
  floorId: z.string().optional(),
  config: z.record(z.string(), z.unknown()).default({}),
  sortOrder: z.number().int().default(0),
  active: z.boolean().default(true)
})
export type DashboardWidgetDefinition = z.infer<typeof dashboardWidgetDefinitionSchema>

export const metricConditionSchema = z.object({
  kind: z.literal('metric'),
  metricId: idSchema,
  aggregation: z.enum(['latest', 'average', 'sum', 'min', 'max', 'percent_true', 'count']),
  windowDays: z.number().int().positive().default(1),
  operator: z.enum(['>=', '<=', '>', '<', '==', 'between']),
  value: z.number(),
  valueMax: z.number().optional(),
  missing: z.enum(['fail', 'pass', 'ignore']).default('fail')
})

export type RuleNode =
  | z.infer<typeof metricConditionSchema>
  | { kind: 'all'; children: RuleNode[] }
  | { kind: 'any'; children: RuleNode[] }
  | { kind: 'not'; child: RuleNode }

export const ruleNodeSchema: z.ZodType<RuleNode> = z.lazy(() =>
  z.discriminatedUnion('kind', [
    metricConditionSchema,
    z.object({ kind: z.literal('all'), children: z.array(ruleNodeSchema).min(1) }),
    z.object({ kind: z.literal('any'), children: z.array(ruleNodeSchema).min(1) }),
    z.object({ kind: z.literal('not'), child: ruleNodeSchema })
  ])
)

export const configurableRuleSchema = z.object({
  id: idSchema,
  name: z.string().min(1),
  category: z.enum(['drift', 'recovery', 'reward', 'mission', 'browser', 'custom']),
  condition: ruleNodeSchema,
  actionType: z.string().min(1),
  actionConfig: z.record(z.string(), z.unknown()).default({}),
  priority: z.number().int().default(0),
  cooldownMinutes: z.number().int().nonnegative().default(0),
  active: z.boolean().default(true)
})
export type ConfigurableRule = z.infer<typeof configurableRuleSchema>

export const browserRuleSchema = z.object({
  id: idSchema,
  pattern: z.string().min(1),
  behavior: z.enum(['allow', 'block']),
  mode: z.enum(['always', 'attack']),
  active: z.boolean().default(true)
})
export type BrowserRule = z.infer<typeof browserRuleSchema>

export const presetPackSchema = z.object({
  schemaVersion: z.literal(1).default(1),
  id: idSchema,
  name: z.string().min(1),
  description: z.string().default(''),
  domains: z.array(domainDefinitionSchema),
  metrics: z.array(metricDefinitionSchema),
  floors: z.array(floorDefinitionSchema),
  levels: z.array(levelDefinitionSchema),
  identityVotes: z.array(identityVoteDefinitionSchema),
  missions: z.array(missionTemplateSchema),
  standards: z.array(standardDefinitionSchema),
  protocols: z.array(protocolDefinitionSchema),
  rules: z.array(configurableRuleSchema),
  browserRules: z.array(browserRuleSchema),
  dashboardWidgets: z.array(dashboardWidgetDefinitionSchema)
})
export type PresetPack = z.infer<typeof presetPackSchema>

export const metricObservationSchema = z.object({
  id: idSchema,
  metricId: idSchema,
  date: isoDateSchema,
  numericValue: z.number().nullable().optional(),
  booleanValue: z.boolean().nullable().optional(),
  textValue: z.string().nullable().optional(),
  source: z.string().default('manual'),
  createdAt: z.string(),
  updatedAt: z.string()
})
export type MetricObservation = z.infer<typeof metricObservationSchema>

export type FloorStatus = 'insufficient_data' | 'below_floor' | 'at_floor' | 'above_floor' | 'flipped'

export type FloorCalculation = {
  floorId: string
  currentFloor: number | null
  averageState: number | null
  currentCeiling: number | null
  desiredFloor: number
  status: FloorStatus
  flipped: boolean
  coverage: number
  qualifyingDays: number
  consecutiveDays: number
  explanation: string[]
}

export const propertyTypeSchema = z.enum([
  'title',
  'text',
  'rich_text',
  'number',
  'currency',
  'boolean',
  'select',
  'multi_select',
  'date',
  'date_range',
  'duration',
  'status',
  'url',
  'relation',
  'rollup',
  'formula',
  'progress',
  'metric_reference',
  'tags'
])
export type PropertyType = z.infer<typeof propertyTypeSchema>

export const propertyDefinitionSchema = z.object({
  id: idSchema,
  name: z.string().min(1),
  type: propertyTypeSchema,
  required: z.boolean().default(false),
  protected: z.boolean().default(false),
  options: z.array(z.string()).default([]),
  relationDatabaseId: z.string().optional(),
  rollupPropertyId: z.string().optional(),
  formulaId: z.string().optional(),
  defaultValue: z.unknown().optional(),
  config: z.record(z.string(), z.unknown()).default({})
})
export type PropertyDefinition = z.infer<typeof propertyDefinitionSchema>

export const workspaceDatabaseSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  name: z.string().min(1),
  icon: z.string().default('database'),
  color: z.string().default('#60a5fa'),
  systemType: z.string().optional(),
  properties: z.array(propertyDefinitionSchema),
  archived: z.boolean().default(false),
  sortOrder: z.number().int().default(0)
})
export type WorkspaceDatabase = z.infer<typeof workspaceDatabaseSchema>

export const savedViewSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  databaseId: idSchema,
  name: z.string().min(1),
  type: z.enum(['table', 'board', 'list', 'calendar', 'timeline', 'gallery', 'chart', 'oscillation', 'habit_grid']),
  filters: z.array(z.record(z.string(), z.unknown())).default([]),
  sorts: z.array(z.record(z.string(), z.unknown())).default([]),
  groupBy: z.string().optional(),
  visibleProperties: z.array(z.string()).default([]),
  config: z.record(z.string(), z.unknown()).default({}),
  sortOrder: z.number().int().default(0)
})
export type SavedView = z.infer<typeof savedViewSchema>

export const dashboardWidgetSchema = z.object({
  id: idSchema,
  dashboardId: idSchema,
  type: z.enum([
    'oscillation',
    'floor',
    'metric',
    'goal_progress',
    'project_progress',
    'task_list',
    'calendar',
    'habit_grid',
    'streak',
    'recovery',
    'resistance',
    'belief_experiment',
    'becoming_evidence',
    'weekly_review',
    'text',
    'quick_capture',
    'chart'
  ]),
  title: z.string().min(1),
  x: z.number().int().nonnegative(),
  y: z.number().int().nonnegative(),
  w: z.number().int().min(1).max(12),
  h: z.number().int().min(1).max(12),
  config: z.record(z.string(), z.unknown()).default({})
})
export type DashboardWidget = z.infer<typeof dashboardWidgetSchema>

export const dashboardSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  name: z.string().min(1),
  isDefault: z.boolean().default(false),
  widgets: z.array(dashboardWidgetSchema).default([])
})
export type Dashboard = z.infer<typeof dashboardSchema>

export const workspacePageSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  parentId: z.string().optional(),
  title: z.string().min(1),
  icon: z.string().default('page'),
  cover: z.string().optional(),
  kind: z.enum(['document', 'dashboard', 'database']).default('document'),
  databaseId: z.string().optional(),
  favorite: z.boolean().default(false),
  archived: z.boolean().default(false),
  sortOrder: z.number().int().default(0)
})
export type WorkspacePage = z.infer<typeof workspacePageSchema>

export const pageBlockSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  pageId: idSchema,
  parentBlockId: z.string().optional(),
  type: z.enum(['text', 'heading', 'bulleted_list', 'numbered_list', 'quote', 'todo', 'toggle', 'callout', 'divider', 'bookmark', 'page_link', 'embed', 'image', 'file', 'pdf', 'database_view', 'calendar', 'chart', 'engine']),
  content: z.record(z.string(), z.unknown()).default({}),
  sortOrder: z.number().int().default(0),
  column: z.number().int().min(0).max(11).default(0),
  width: z.number().min(1).max(12).default(12),
  height: z.number().min(1).max(20).default(2),
  archived: z.boolean().default(false)
})
export type PageBlock = z.infer<typeof pageBlockSchema>

export const semanticBindingSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  databaseId: idSchema,
  role: z.enum(['title', 'workflow_status', 'completed_status', 'scheduled_start', 'scheduled_end', 'metric_value', 'parent', 'children', 'project', 'tasks']),
  propertyId: idSchema,
  optionId: z.string().optional()
})
export type SemanticBinding = z.infer<typeof semanticBindingSchema>

export const workflowTemplateSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  title: z.string().min(1),
  active: z.boolean().default(true),
  steps: z.array(z.object({
    id: idSchema,
    title: z.string().min(1),
    gate: z.string().optional(),
    required: z.boolean().default(true),
    xpReward: z.number().int().nonnegative().optional(),
    sortOrder: z.number().int()
  })).default([])
})
export type WorkflowTemplate = z.infer<typeof workflowTemplateSchema>

export const workflowRunSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  templateId: idSchema,
  date: isoDateSchema,
  steps: z.array(z.object({
    id: idSchema,
    templateStepId: idSchema,
    title: z.string().min(1),
    status: z.string().default('Not started'),
    overrideReason: z.string().optional(),
    xpReward: z.number().int().nonnegative().optional(),
    sortOrder: z.number().int()
  })).default([]),
  closed: z.boolean().default(false)
})
export type WorkflowRun = z.infer<typeof workflowRunSchema>

export const calendarSourceSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  databaseId: idSchema,
  name: z.string().min(1),
  startPropertyId: idSchema,
  endPropertyId: z.string().optional(),
  color: z.string().default('#60a5fa'),
  active: z.boolean().default(true)
})
export type CalendarSource = z.infer<typeof calendarSourceSchema>

export type CalendarItem = {
  id: string
  databaseId: string
  recordId: string
  title: string
  start: string
  end?: string
  allDay: boolean
  color: string
  status?: string
  recurring?: boolean
  recurrence?: string
  reminderMinutes?: number
  conflict?: boolean
  planningOrder?: number
}

export const recurrenceRuleSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  databaseId: idSchema,
  recordId: idSchema,
  frequency: z.enum(['daily', 'weekly', 'monthly']),
  interval: z.number().int().positive().default(1),
  until: z.string().optional(),
  count: z.number().int().positive().optional()
})
export type RecurrenceRule = z.infer<typeof recurrenceRuleSchema>

export const reminderSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  databaseId: idSchema,
  recordId: idSchema,
  minutesBefore: z.number().int().nonnegative(),
  enabled: z.boolean().default(true)
})
export type Reminder = z.infer<typeof reminderSchema>

export const revisionSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  entityType: z.string().min(1),
  entityId: idSchema,
  operation: z.enum(['create', 'update', 'archive', 'restore']),
  before: z.unknown().optional(),
  after: z.unknown().optional(),
  createdAt: z.string()
})
export type Revision = z.infer<typeof revisionSchema>

export type FormulaNode =
  | { kind: 'literal'; value: string | number | boolean | null }
  | { kind: 'field'; field: string }
  | { kind: 'unary'; operator: 'not' | 'negate'; value: FormulaNode }
  | {
      kind: 'binary'
      operator: '+' | '-' | '*' | '/' | '>' | '>=' | '<' | '<=' | '==' | 'and' | 'or'
      left: FormulaNode
      right: FormulaNode
    }
  | { kind: 'if'; condition: FormulaNode; whenTrue: FormulaNode; whenFalse: FormulaNode }
  | {
      kind: 'function'
      name: 'sum' | 'average' | 'min' | 'max' | 'percentile' | 'count' | 'completion_rate' | 'normalize'
      args: FormulaNode[]
    }

export const formulaDefinitionSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  name: z.string().min(1),
  expression: z.string().default(''),
  ast: z.custom<FormulaNode>(),
  outputType: z.enum(['number', 'boolean', 'text']),
  active: z.boolean().default(true)
})
export type FormulaDefinition = z.infer<typeof formulaDefinitionSchema>

export type OscillationPhase =
  | 'baseline'
  | 'stable'
  | 'climbing'
  | 'unstable_peak'
  | 'declining'
  | 'collapse'
  | 'recovery'
  | 'consolidating'
  | 'established'

export type OscillationPoint = {
  date: string
  value: number | null
  smoothed: number | null
  floor: number | null
  average: number | null
  ceiling: number | null
  desiredFloor: number
  recoveryState?: string
  events: Array<{ type: string; severity?: string; note?: string }>
}

export type OscillationAnalysis = {
  metricId: string
  floorId: string
  rangeDays: number
  phase: OscillationPhase
  prescription: 'collect_data' | 'maintain' | 'raise' | 'consolidate' | 'reduce' | 'recover' | 'repair_environment'
  confidence: number
  currentFloor: number | null
  average: number | null
  ceiling: number | null
  desiredFloor: number
  evidenceRemaining: number
  points: OscillationPoint[]
  explanation: string[]
}

export const habitDefinitionSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  title: z.string().min(1),
  valueType: z.enum(['boolean', 'count', 'duration', 'quantity', 'range']),
  scheduleType: z.enum(['daily', 'weekdays', 'weekly_quota', 'interval', 'custom']),
  weekdays: z.array(z.number().int().min(0).max(6)).default([]),
  weeklyQuota: z.number().int().positive().optional(),
  intervalDays: z.number().int().positive().optional(),
  minimum: z.number().optional(),
  target: z.number().optional(),
  ceiling: z.number().optional(),
  metricId: z.string().optional(),
  goalId: z.string().optional(),
  projectId: z.string().optional(),
  contributesToFloor: z.boolean().default(false),
  recoveryBehavior: z.enum(['required', 'optional', 'skip']).default('optional'),
  calendarMinutes: z.number().int().nonnegative().default(0),
  active: z.boolean().default(true)
})
export type HabitDefinition = z.infer<typeof habitDefinitionSchema>

export const automationDefinitionSchema = z.object({
  id: idSchema,
  workspaceId: idSchema,
  name: z.string().min(1),
  trigger: z.object({ type: z.string().min(1), config: z.record(z.string(), z.unknown()).default({}) }),
  conditions: z.array(z.record(z.string(), z.unknown())).default([]),
  actions: z.array(z.object({ type: z.string().min(1), config: z.record(z.string(), z.unknown()).default({}) })).min(1),
  priority: z.number().int().default(0),
  cooldownMinutes: z.number().int().nonnegative().default(0),
  active: z.boolean().default(true),
  disableOnError: z.boolean().default(true)
})
export type AutomationDefinition = z.infer<typeof automationDefinitionSchema>

export type LevelEvaluation = {
  currentLevel: number
  currentTitle: string
  progress: number
  conditions: Array<{ levelId: string; metricId: string; passed: boolean; actual: number | null }>
}

export type RecoveryInput = {
  sleepHours: number
  sleepQuality: number
  deepWorkMinutes: number
  attackBlocksCompleted: number
  workoutDone: boolean
  stressScore: number
  badSleepStreak: number
}

export type RecoveryResult = {
  debtScore: number
  prescription: 'normal' | 'light_day' | 'floor_only' | 'full_recovery'
  reasons: string[]
}

export type FocusSessionState = {
  active: EntityRecord | null
  /** Most recently completed session still waiting for its optional KPI results. */
  pendingCompletionReview: EntityRecord | null
  tasks: EntityRecord[]
  metrics: MetricDefinition[]
  outputValues: Record<string, number>
  todayMinutes: number
  dailyBattery: number
  longTermEnergy: number
  drainToday: number
  rechargeToday: number
  recommendation: string
  energyLedger: EnergyLedgerEntry[]
}

export type FocusMode = 'focus' | 'production'
export type TimeLabelSource = 'manual' | 'plan' | 'task' | 'rule' | 'default'

export type FocusStartOptions = {
  taskId?: string
  /** Optional Google Calendar priority selected from the HUD. */
  priorityTaskKey?: string
  priorityTaskTitle?: string
  targetMinutes?: number
  mode?: FocusMode
  labelId?: string
  plannedSessionId?: string
  description?: string
  title?: string
  godMode?: boolean
  /** Optional mastery lane. Legacy and automatic sessions default to Work. */
  areaId?: string
  /** Optional metrics selected before the timer; values are requested after completion. */
  completionMetricIds?: string[]
  /** @deprecated Legacy single-metric selection retained for older renderer bundles. */
  completionMetricId?: string
  /** @deprecated Legacy pre-entered value retained for data compatibility only. */
  completionMetricValue?: number
  /** HUD presentation and completion behavior. Timed styles complete at targetMinutes. */
  timerStyle?: 'stopwatch' | 'countdown'
}

export type FocusCompletionResult = {
  metricId: string
  numericValue?: number
  booleanValue?: boolean
}

export type AreaKind = 'work' | 'fitness' | 'hobby' | 'custom'

export type AreaProgress = {
  id: string
  title: string
  kind: AreaKind
  color: string
  level: number
  currentXp: number
  requiredXp: number
  totalXp: number
  todaySeconds: number
  totalSeconds: number
  metricIds: string[]
  active: boolean
}

export type AreaOverview = {
  defaultAreaId: string
  areas: AreaProgress[]
}

export type TimeFocusClass = 'focus' | 'neutral' | 'distracting'

export type TimeTrackingRange = {
  start: string
  end: string
}

export type TimeLabel = {
  id: string
  title: string
  description: string
  color: string
  focusClass: TimeFocusClass
  active: boolean
}

export type TimeLabelInput = {
  id?: string
  title: string
  description?: string
  color?: string
  focusClass?: TimeFocusClass
}

export type TimePlan = {
  id: string
  title: string
  description?: string
  labelId?: string
  taskId?: string
  scheduledStart: string
  scheduledEnd: string
  status: 'Planned' | 'Completed' | 'Cancelled'
  targetMinutes: number
}

export type TimePlanInput = {
  id?: string
  title: string
  description?: string
  labelId?: string
  taskId?: string
  scheduledStart: string
  scheduledEnd: string
  status?: TimePlan['status']
  targetMinutes?: number
}

export type TimeEntry = {
  id: string
  date: string
  title: string
  description?: string
  /** The mastery Area that owns this timer. Work remains the default. */
  areaId: string
  areaTitle: string
  areaColor: string
  areaKind: AreaKind
  labelId?: string
  labelSource: TimeLabelSource
  labelLocked: boolean
  taskId?: string
  plannedSessionId?: string
  mode: FocusMode
  status: string
  startedAt?: string
  endedAt?: string
  elapsedSeconds: number
  manual: boolean
  automatic: boolean
  godMode: boolean
}

export type TimeEntryInput = {
  id?: string
  title: string
  description?: string
  labelId?: string
  taskId?: string
  plannedSessionId?: string
  mode?: FocusMode
  startedAt: string
  endedAt: string
}

export type TimeEntryUpdateInput = {
  id: string
  labelId?: string | null
  startedAt?: string
  endedAt?: string
}

export type TimeSegment = {
  id: string
  sessionId: string
  startedAt: string
  endedAt?: string
  elapsedSeconds: number
  virtual?: boolean
}

export type ActivityRule = {
  id: string
  title: string
  target: 'app' | 'site' | 'title'
  match: 'exact' | 'contains' | 'regex'
  pattern: string
  titlePattern?: string
  titleMatch?: 'exact' | 'contains' | 'regex'
  labelId?: string
  focusClass: TimeFocusClass
  priority: number
  active: boolean
}

export type ActivityRuleInput = {
  id?: string
  title: string
  target: ActivityRule['target']
  match: ActivityRule['match']
  pattern: string
  titlePattern?: string
  titleMatch?: ActivityRule['titleMatch']
  labelId?: string
  focusClass?: TimeFocusClass
  priority?: number
}

export type ActivitySample = {
  capturedAt: string
  app: string
  /** Ephemeral foreground PID used only to safely close an actively blocked target. */
  processId?: number
  siteHost?: string
  url?: string
  windowTitle?: string
  idle?: boolean
}

export type ActivityEvidence = {
  id: string
  sessionId: string
  startedAt: string
  endedAt?: string
  app: string
  siteHost?: string
  url?: string
  windowTitle?: string
  labelId?: string
  ruleId?: string
  focusClass: TimeFocusClass | 'uncategorized'
  elapsedSeconds: number
}

export type RecentActivityItem = {
  id: string
  app: string
  siteHost?: string
  url?: string
  windowTitle?: string
  labelId?: string
  ruleId?: string
  focusClass: TimeFocusClass | 'uncategorized'
  firstSeenAt: string
  lastSeenAt: string
}

export type TimeTrackingSettings = {
  watcherEnabled: boolean
  trackingPaused: boolean
  automaticTrackingEnabled: boolean
  autoStartThresholdSeconds: number
  /** Starts automatically detected sessions as a finite countdown. */
  automaticCountdownEnabled: boolean
  /** Default duration for automatically detected countdown sessions. */
  automaticCountdownMinutes: number
  autoStopGraceSeconds: number
  nonFocusLabelIds: string[]
  distractionBlockerMode: 'off' | 'popup' | 'notification'
  distractionLabelIds: string[]
  distractionThresholdSeconds: number
  idleThresholdSeconds: number
  persistWindowTitles: boolean
  persistFullUrls: boolean
  godModeExitDifficulty: 1 | 2 | 3
}

export type DistractionAlert = {
  sessionId: string
  labelId: string
  labelTitle: string
  app: string
  processId?: number
  siteHost?: string
  url?: string
  durationSeconds: number
  detectedAt: string
  mode: Exclude<TimeTrackingSettings['distractionBlockerMode'], 'off'>
}

export type GodModeBlockSignal = {
  sessionId: string
  scope?: 'session' | 'universal'
  labelId: string
  labelTitle: string
  app: string
  processId?: number
  siteHost?: string
  url?: string
  detectedAt: string
}

export type UniversalGodModeState = {
  active: boolean
  startedAt?: string
  targetKind?: 'input_goal' | 'daily_kpi'
  targetId?: string
  targetTitle?: string
  nonFocusLabelIds: string[]
  exitDifficulty?: 1 | 2 | 3
}

export type UniversalGodModeTarget = {
  kind: 'input_goal' | 'daily_kpi'
  id: string
  title: string
}

export type UniversalGodModeStartInput = {
  target: UniversalGodModeTarget
  exitPassword?: string
}

export type UniversalGodModeExitChallenge = {
  confirmation?: string
  reflection?: string
  password?: string
}

export type TimeTrackingDailyTotal = {
  date: string
  totalSeconds: number
  focusSeconds: number
  scoredSeconds: number
  focusPercent: number
}

export type TimeTrackingByLabel = {
  labelId?: string
  labelTitle: string
  color: string
  totalSeconds: number
  percent: number
}

export type FocusEvidenceSummary = {
  observedSeconds: number
  scoredSeconds: number
  focusSeconds: number
  neutralSeconds: number
  nonFocusSeconds: number
  distractingSeconds: number
  uncategorizedSeconds: number
  focusPercent: number
}

export type TimeTrackingReport = {
  range: TimeTrackingRange
  totalSeconds: number
  dailyTotals: TimeTrackingDailyTotal[]
  byLabel: TimeTrackingByLabel[]
  focusEvidence: FocusEvidenceSummary
}

export type PerformanceKpiSnapshot = {
  id: string
  name: string
  unit: string
  current: number
  target: number
  completion: number
}

export type PerformanceGoalSnapshot = {
  id: string
  title: string
  progress: number
  startingProgress: number
  progressDelta: number
  metrics: PerformanceKpiSnapshot[]
}

export type PerformanceIdentitySnapshot = {
  id: string
  title: string
  reps: number
}

export type PerformanceResistanceSnapshot = {
  type: string
  label: string
  logged: number
  overcame: number
  failed: number
}

export type PerformanceWeekSnapshot = {
  id: string
  kind: 'performance_week'
  status: 'active' | 'closed'
  startDate: string
  endDate: string
  closedOn?: string
  closedAt?: string
  closeReason?: 'automatic' | 'manual' | 'anchor_changed'
  score: number
  floorScore: number
  outputScore: number
  workSeconds: number
  focusedSeconds: number
  focusPercent: number
  kpis: PerformanceKpiSnapshot[]
  goals: PerformanceGoalSnapshot[]
  identities: PerformanceIdentitySnapshot[]
  resistance: PerformanceResistanceSnapshot[]
  floors: CommandCenterSummary['floors']
}

export type PerformanceOverview = {
  current: PerformanceWeekSnapshot
  weeks: PerformanceWeekSnapshot[]
}

export type AutomaticTrackingStatus = {
  state: 'paused' | 'waiting' | 'detecting' | 'auto_tracking' | 'manual'
  detectionSeconds: number
  thresholdSeconds: number
  candidateLabelId?: string
}

export type TimeTrackingDashboard = TimeTrackingReport & {
  date: string
  labels: TimeLabel[]
  entries: TimeEntry[]
  segments: TimeSegment[]
  plans: TimePlan[]
  rules: ActivityRule[]
  recentActivity: RecentActivityItem[]
  recentUnclassified: RecentActivityItem[]
  trackingStatus: AutomaticTrackingStatus
}

export type HudMode = 'timer' | 'compact' | 'goals' | 'kpis' | 'expanded'

export type HudContentSize = {
  mode: HudMode
  /** Scale used by the renderer for this measurement; stale reports are ignored. */
  windowScale: number
  /** Intrinsic renderer width in CSS pixels, normalized to a 100% HUD window scale. */
  width: number
  /** Intrinsic renderer height in CSS pixels, normalized to a 100% HUD window scale. */
  height: number
}

export type HudWindowFitResult = {
  applied: boolean
  mode: HudMode
  bounds?: { x: number; y: number; width: number; height: number }
}

export type HudPreferences = {
  mode: HudMode
  pinnedDailyMetricIds: string[]
  pinnedWeeklyMetricIds: string[]
  /** Independent allowlist for metrics that can be edited in Tracker mode. */
  trackerMetricIds: string[]
  pinnedInputGoalIds: string[]
  /** Active identity votes shown in the HUD identity-adoption view. */
  pinnedIdentityVoteIds: string[]
  /** User-selected catalog rewards shown behind the HUD Rewards button. */
  pinnedRewardIds: string[]
  /** Optional reward explicitly selected as the next target in the HUD. */
  targetRewardId: string
  /** Local metric that receives today's automatically tracked work time. Empty disables sync. */
  workTodayMetricId: string
  /** Identity that receives evidence when resistance is overcome. Empty disables casting evidence. */
  resistanceIdentityVoteId: string
  showGoalWarnings: boolean
  showGoalMetrics: boolean
  /** Shows the compact level, XP, Coins, and Health rail in the desktop HUD. */
  showProgressionRail: boolean
  /** Shows Character Health beneath XP when the progression rail is visible. */
  showHealthRail: boolean
  /** Shows the XP/Coin stakes beside goals, KPI pools, and priority tasks. */
  showRewardValues: boolean
  /** Plays one combined RPG pickup cue when a new positive XP or Coin event is earned. */
  rewardSoundsEnabled: boolean
  timerMode: 'focus' | 'production'
  /** Work is the silent default; other Areas are selected only when wanted. */
  timerAreaId: string
  dayStartTime: string
  dayEndTime: string
  fontScale: number
  windowScale: number
}

export type HudProgressionSummary = {
  enabled: boolean
  level: number
  currentLevelXp: number
  requiredXp: number
  xpRemaining: number
  coins: number
  health: number
  earningMultiplier: number
  rewardMarket: RewardMarketSummary
  nextReward?: {
    id: string
    title: string
    costCoins: number
    requiredLevel?: number
    coinGap: number
    goalReady: boolean
    areaReady: boolean
    financialReady: boolean
    marketReady: boolean
    ready: boolean
  }
  lastEvent?: {
    id: string
    xp: number
    coins: number
    kind: 'earned' | 'penalty' | 'level_up'
    source?: ProgressionSource | 'legacy' | 'system' | 'shop'
    occurredAt: string
  }
}

/** Read-only projection of the exact penalties used when the current execution week closes. */
export type HudPenaltySummary = {
  alert: boolean
  status: 'clear' | 'watch' | 'active'
  /** Human-readable causes for the live state. The HUD must never show a generic penalty without these. */
  reasons: Array<{
    kind: 'week' | 'coins' | 'health' | 'rep_debt' | 'death' | 'revival' | 'earnings'
    title: string
    detail: string
  }>
  week: {
    score: number
    passScore: number
    eligible: boolean
    day: number
    daysLeft: number
    failing: boolean
    coinsEarned: number
    pendingCoinLoss: number
  }
  goals: {
    stalled: number
    pendingHealthDamage: number
    stalledGoals: Array<{ id: string; title: string; pendingHealthDamage: number }>
  }
  identity: {
    pendingDebt: number
    outstandingDebt: number
  }
  character: {
    health: number
    maxHealth: number
    projectedHealth: number
    alive: boolean
    deathRisk: boolean
    earningMultiplier: number
    recentHealthDamage: Array<{
      id: string
      weekStart: string
      weekEnd: string
      occurredAt: string
      amount: number
      score: number
      goalTitles: string[]
    }>
  }
}

export type HudRewardRate = {
  label: string
  enabled: boolean
  xp: number
  coins: number
  limit?: number
  limitWindow: 'day' | 'week' | 'lifetime'
}

export type HudRewardRates = {
  calendarTasks: Record<GoogleCalendarTaskPriority, HudRewardRate>
  dailyKpi: HudRewardRate
  weeklyKpi: HudRewardRate
  inputGoalMilestone: HudRewardRate
  inputGoalCompletion: HudRewardRate
}

export type HudKpi = {
  /** Dashboard floor/metric identity. Distinct from metricId when one metric has daily and weekly floors. */
  sourceId?: string
  metricId: string
  companyScope?: 'company'
  name: string
  unit: string
  valueType: 'number' | 'boolean' | 'currency' | 'percent' | 'duration_minutes'
  cadence: 'daily' | 'weekly'
  aggregation: Aggregation
  todayValue: number | boolean | null
  periodValue: number
  target: number
  completion: number
  step: number
  editable: boolean
}

export type HudGoalProgress = {
  id: string
  title: string
  companyScope?: 'company'
  priority: string
  deadline?: string
  daysLeft?: number
  inputCompletion: number | null
  outcomeCompletion: number | null
  inputSummary: string
  drivers: Array<{
    kind: 'metric' | 'floor' | 'project' | 'task' | 'habit' | 'workflow'
    id: string
    name: string
    current: number
    target: number
    unit: string
    completion: number
  }>
  outcomeCurrent?: number
  outcomeTarget?: number
  outcomeUnit?: string
  todayProgressDelta: number
  weekProgressDelta?: number
  progressStreak: number
  inactiveDays: number
  momentumState: 'neutral' | 'progressing' | 'stalled' | 'regressing' | 'near_completion' | 'complete'
  momentumWarning: boolean
  momentumMessage: string
  celebration?: string
}

export type HudTask = {
  id: string
  title: string
  status: string
  priority: 'Low' | 'Medium' | 'High'
  projectId?: string
  projectTitle?: string
  goalId?: string
  inputGoalIds: string[]
  successCondition: string
  estimateMinutes: number
  scheduledStart?: string
  scheduledEnd?: string
  taskType: string
  difficulty?: string
  keyAction: boolean
  metricIds: string[]
  focused: boolean
  overdue: boolean
}

export type HudCalendarEvent = {
  id: string
  calendarId: string
  title: string
  calendarTitle?: string
  /** Google Calendar event color. Used by the HUD priority list. */
  colorId?: string
  etag?: string
  start: string
  end: string
  allDay?: boolean
  eventType?: string
  transparency?: string
}

export type HudCalendarChoice = {
  id: string
  summary: string
  primary: boolean
  selected: boolean
  color?: string
}

export type GoogleCalendarHudState = {
  status: 'not_configured' | 'disconnected' | 'connecting' | 'connected' | 'offline' | 'reauthorization_required'
  current: HudCalendarEvent | null
  next: HudCalendarEvent | null
  agenda: HudCalendarEvent[]
  priorities?: HudCalendarEvent[]
  overlapCount: number
  lastSyncedAt?: string
  stale: boolean
  timezone: string
  message?: string
  calendars: HudCalendarChoice[]
}

export type GoogleCalendarTaskPriority = 'mit' | 'secondary' | 'delegate'

export type GoogleCalendarTaskCreateInput = {
  title: string
  priority: GoogleCalendarTaskPriority
}

export type PlanningSnapshot = {
  weekStart: string
  weekEnd: string
  tasks: EntityRecord[]
  workBlocks: EntityRecord[]
  projects: EntityRecord[]
  outcomeGoals: EntityRecord[]
  inputGoals: EntityRecord[]
  warMapNotes?: EntityRecord[]
  areas: EntityRecord[]
  metrics: EntityRecord[]
  observations: EntityRecord[]
  priorityHistory: PriorityDayLog[]
  planningYearStartMonth: number
  planningYearStartDate: string
  calendarStatus: 'synced' | 'local_only' | 'needs_attention'
  calendarMessage?: string
}

export type PlanningWeekTasks = {
  weekStart: string
  weekEnd: string
  tasks: EntityRecord[]
  workBlocks: EntityRecord[]
  projects: EntityRecord[]
}

export type PriorityHistoryTask = {
  id: string
  eventId: string
  calendarId: string
  calendarTitle?: string
  title: string
  priority: GoogleCalendarTaskPriority
  done: boolean
  start: string
  end: string
  allDay?: boolean
}

export type PriorityDayLog = {
  id: string
  date: string
  timezone: string
  tasks: PriorityHistoryTask[]
  total: number
  completed: number
  mitCount: number
  secondaryCount: number
  delegateCount: number
  capturedAt: string
  createdAt?: string
  updatedAt?: string
}

export type HudDriveVacuum = {
  id: string
  title: string
  whyLines: string[]
  painIfUnchanged?: string
  identityAtStake?: string
  nextProof?: string
}

export type HudResistanceState = {
  driveVacuum: HudDriveVacuum | null
  defeatedToday: number
  analytics: HudResistanceAnalytics
}

export type HudResistanceAnalytics = {
  loggedToday: number
  loggedWeek: number
  loggedMonth: number
  loggedTotal: number
  overcameToday: number
  overcameWeek: number
  overcameMonth: number
  overcameTotal: number
  failedToday: number
  failedWeek: number
  failedMonth: number
  failedTotal: number
  /** Lifetime overcameTotal / loggedTotal as a percentage from 0 to 100. */
  overcomeRate: number
  /** Average actual focused seconds after each eligible resistance victory. */
  averageWorkAfterResistanceSeconds: number
  /** Victories with a valid defeatedAt and linked focus session in the average. */
  workAfterResistanceSamples: number
}

export type HudIdentityAdoption = {
  id: string
  title: string
  statement?: string
  category: string
  reps: number
  target: number
  completion: number
  adopted: boolean
  todayReps: number
  weekReps?: number
  inputs?: Array<{ id: string; title: string; rule: string; current: number; unit: string; dailyCap: number; todayReps: number; weekReps: number }>
  trackFrom?: string
  trackUntil?: string
  daysLeft?: number
  nextRepCurrent?: number
  nextRepThreshold?: number
  nextRepRemaining?: number
  nextRepProgress?: number
  todayRepCap?: number
  nextRepUnit?: string
}

export type HudResistanceDefeatInput = {
  thought: string
  resistanceType: ResistanceType
  whatNeedsDone: string
  inputGoalId: string
  metricIds: string[]
  twoMinuteAction: string
  startOptions?: FocusStartOptions
  mutationId: string
}

export type HudResistanceFeltInput = {
  mutationId: string
}

export type HudResistanceEncounterResult = {
  snapshot: HudSnapshot
  resistanceId: string
  focusSessionId: string
  twoMinuteAction: string
}

export type HudResistanceContinueInput = {
  resistanceId: string
  mutationId: string
}

export type HudSnapshot = {
  generatedAt: string
  timezone: string
  preferences: HudPreferences
  focus: FocusSessionState
  universalGodMode?: UniversalGodModeState
  scores: { today: number | null; week: number | null }
  executionWeek: { startDate: string; endDate: string; day: number; daysLeft: number }
  dailyKpis: HudKpi[]
  weeklyKpis: HudKpi[]
  availableKpis: HudKpi[]
  fitness: FitnessSummary
  sleep: SleepOverview
  goals: HudGoalProgress[]
  tasks: { today: HudTask[]; inbox: HudTask[]; thisWeek: HudTask[] }
  calendar: GoogleCalendarHudState
  resistance: HudResistanceState
  identities: HudIdentityAdoption[]
  progression: HudProgressionSummary
  areas: AreaProgress[]
  penalties: HudPenaltySummary
  rewards: RewardCatalogItem[]
  rewardRates: HudRewardRates
  accounting?: AccountingMotivationSummary
  clickThrough: boolean
}

export type HudMetricMutation = {
  metricId: string
  operation: 'set' | 'increment' | 'toggle'
  value?: number | boolean
  mutationId: string
}

export type HudTaskMutation = {
  id: string
  patch: Partial<EntityRecord>
  mutationId: string
}

export type EnergyLedgerEntry = {
  id: string
  date: string
  source: string
  detail: string
  dailyBattery: number
  longTermEnergy: number
}

export const robotStates = [
  'boot_required',
  'floor_check_required',
  'calendar_required',
  'attack_required',
  'engine_required',
  'metrics_required',
  'identity_votes_required',
  'recovery_check_required',
  'review_required',
  'shutdown_complete'
] as const
export type RobotState = (typeof robotStates)[number]

export type DayGateContext = {
  bootCompleted: boolean
  floorChecked: boolean
  activeMissionScheduled: boolean
  attackCompleted: boolean
  engineCompleted: boolean
  requiredMetricsComplete: boolean
  requiredIdentityVotesComplete: boolean
  recoveryChecked: boolean
  nightReviewComplete: boolean
}

export type CommandCenterSummary = {
  date: string
  war: EntityRecord | null
  widgets: DashboardWidgetDefinition[]
  level: LevelEvaluation
  xp: { current: number; next: number }
  scores: {
    floorCompletion: number
    attackCompletion: number
    todayOutputCompletion: number
    weeklyOutputCompletion: number
    recoveryDebt: number
    dailyScore: number
    dayType: 'attack_day' | 'floor_day' | 'recovery_day' | 'drift_day'
  }
  trends: {
    floorCompletion: number[]
    attackCompletion: number[]
  }
  floors: Array<{
    id: string
    name: string
    unit: string
    cadence: 'daily' | 'weekly' | 'monthly'
    periodLabel: string
    showOnDashboard: boolean
    current: number | null
    confirmed: number
    desired: number
    previousConfirmed?: number
    completion: number
    status: FloorStatus
    feedbackState: 'protected' | 'at_risk' | 'rebuild' | 'promotion_ready'
    reliability: number
    streak: number
    promotionReps: number
    promotionRepsRequired: number
    delta: number
    trend: Array<{
      date: string
      value: number | null
    }>
  }>
  robot: {
    state: RobotState
    steps: Array<{ id: string; title: string; status: 'done' | 'active' | 'pending' }>
  }
  calendar: EntityRecord[]
  todayOutput: Array<{ id: string; metricId?: string; floorId?: string; name: string; unit: string; current: number; target: number; completion: number }>
  weeklyOutput: Array<{ id: string; metricId?: string; floorId?: string; name: string; unit: string; current: number; target: number; completion: number }>
  scorecard: Array<{ id: string; name: string; value: string; completed: boolean }>
  fitness?: FitnessSummary
  identity: {
    completed: number
    total: number
    categories: Array<{ name: string; completed: number; total: number }>
  }
  recovery: {
    available: boolean
    debtScore: number
    readinessScore: number
    fatigueMultiplier: number
    crashRisk: 'low' | 'rising' | 'high' | 'critical'
    warning: string
    prescription: string
    reasons: string[]
    signals: Array<{ name: string; value: string; severity: 'good' | 'warning' | 'bad' }>
    dailyBattery: number
    longTermEnergy: number
    drainToday: number
    rechargeToday: number
    ledger: EnergyLedgerEntry[]
  }
  resistance: EntityRecord[]
  resistanceStats: HudResistanceAnalytics
  missions: EntityRecord[]
  weeklyReview: EntityRecord | null
  systemRules: string[]
}

export type GuideCard = {
  id: string
  type:
    | 'protect_floor'
    | 'recover_now'
    | 'start_attack_block'
    | 'log_resistance'
    | 'review_belief'
    | 'flip_floor'
    | 'pain_action'
    | 'schedule_key_task'
    | 'night_review'
    | 'weekly_review'
    | 'reality_check'
    | 'belief_court'
    | 'trial_mode'
    | 'sacrifice_leak'
    | 'drive_vacuum'
    | 'floor_review'
  priority: number
  severity: 'info' | 'warning' | 'critical' | 'success'
  title: string
  command: string
  reason: string
  consequence: string
  principle: string
  source: string
  painCyclePattern?: string
  interruptProtocol?: string
  route?: string
  actionLabel?: string
  createdAt: string
}

export type DoctrineRunbookStepId =
  | 'reality_audit'
  | 'outcome_goal'
  | 'input_design'
  | 'floor_design'
  | 'calendar_commitment'
  | 'daily_execution'
  | 'pain_resistance'
  | 'recovery_capacity'
  | 'night_review'
  | 'weekly_floor_review'
  | 'identity_belief'

export type DoctrineRunbookStep = {
  id: DoctrineRunbookStepId
  title: string
  doctrine: string
  status: 'done' | 'current' | 'at_risk' | 'locked'
  evidence: string
  route: string
  actionLabel: string
}

export type GuideSummary = {
  date: string
  command: string
  state: 'attack' | 'recover' | 'review' | 'setup'
  primaryCard: GuideCard | null
  cards: GuideCard[]
  runbook: {
    activeStepId: DoctrineRunbookStepId
    completion: number
    steps: DoctrineRunbookStep[]
  }
  principles: Array<{ name: string; status: 'clear' | 'needs_evidence' | 'at_risk'; detail: string }>
}

export type FitnessSummary = {
  date: string
  heightCm: number
  age: number
  sex: 'male' | 'female'
  weightKg: number | null
  bodyFatPercent: number | null
  shoulderWidthCm: number | null
  waistCm: number | null
  shoulderWidthToWaistRatio: number | null
  steps: number | null
  calories: number | null
  burned: number | null
  protein: number | null
  bmr: number | null
  neat: number | null
  deficit: number | null
  formula: string
  missingInputs: string[]
}

export type SleepLog = {
  id: string
  date: string
  bedtime: string
  wakeTime: string
  timeInBedMinutes: number
  sleepMinutes: number
  awakeMinutes: number
  sleepScore: number | null
  remMinutes: number | null
  deepMinutes: number | null
  awakenings: number | null
  notes: string
  createdAt: string
  updatedAt: string
}

export type SleepLogInput = {
  id?: string
  date: string
  bedtime: string
  wakeTime: string
  awakeMinutes?: number | null
  sleepScore?: number | null
  remMinutes?: number | null
  deepMinutes?: number | null
  awakenings?: number | null
  notes?: string
}

export type SleepOverview = {
  date: string
  today: string
  current: SleepLog | null
  recent: SleepLog[]
  averages7d: {
    sleepMinutes: number | null
    sleepScore: number | null
    remMinutes: number | null
    deepMinutes: number | null
  }
}

export type MealEstimateRequest = {
  date: string
  text?: string
  imageDataUrl?: string
  apply?: boolean
}

export type MealEstimateResponse = {
  calories: number
  proteinGrams: number
  carbsGrams: number
  fatGrams: number
  confidence: number
  meals?: Array<{
    name: string
    description?: string
    calories: number
    proteinGrams: number
    carbsGrams: number
    fatGrams: number
    confidence: number
    items: Array<{ name: string; quantity: string; calories: number; proteinGrams: number }>
    notes?: string
  }>
  items: Array<{ name: string; quantity: string; calories: number; proteinGrams: number }>
  notes: string
  source: 'offline' | 'openai'
}

export const XP_DIFFICULTY_PRESETS = {
  relaxed: 400,
  balanced: 700,
  hard: 1_400,
  brutal: 3_000
} as const

export type LevelingDifficulty = keyof typeof XP_DIFFICULTY_PRESETS | 'custom'

export type ProgressionSource =
  | 'morning_routine'
  | 'daily_kpi'
  | 'weekly_kpi'
  | 'focus'
  /** Kept for historical reward events created before priority-specific rates. */
  | 'calendar_task'
  | 'calendar_task_mit'
  | 'calendar_task_secondary'
  | 'calendar_task_delegate'
  | 'resistance'
  | 'god_mode'
  | 'week_pass'
  | 'input_goal_milestone'
  | 'input_goal_completion'
  | 'outcome_goal_completion'
  | 'floor_promotion'
  | 'level_up'

export type ProgressionSourceRule = {
  label: string
  enabled: boolean
  xp: number
  coins: number
  /** Optional award count cap for the named window. Pools use one reconciled award. */
  limit?: number
  limitWindow: 'day' | 'week' | 'lifetime'
  unitMinutes?: number
}

export type LevelingSettings = {
  version: 1
  enabled: boolean
  difficulty: LevelingDifficulty
  /** The active epoch's fixed XP requirement. Presets are 400/700/1400/3000. */
  xpPerLevel: number
  customXpPerLevel?: number
  safeConsequence: string
  /** Maximum Coins that can be spent in one calendar month before a qualifying Outcome Goal clears the lock. */
  monthlyRewardSpendCap: number
  sources: Record<ProgressionSource, ProgressionSourceRule>
}

export type LevelingSettingsPatch = Omit<Partial<LevelingSettings>, 'sources' | 'version' | 'xpPerLevel'> & {
  sources?: Partial<Record<ProgressionSource, Partial<ProgressionSourceRule>>>
}

export type LevelEpoch = {
  id: string
  startsAtXp: number
  startsAtLevel: number
  xpPerLevel: number
  difficulty: LevelingDifficulty
  createdAt: string
}

export type RewardEventKind = 'earned' | 'penalty' | 'level_up' | 'claim' | 'migration' | 'correction'

export type RewardEvent = {
  id: string
  sourceId: string
  source?: ProgressionSource | 'legacy' | 'system' | 'shop'
  kind: RewardEventKind
  xp: number
  coins: number
  date: string
  occurredAt: string
  note: string
  mutationId?: string
  weekStart?: string
  reversesEventId?: string
  metadata?: Record<string, unknown>
}

export type OutcomeGoalCompletionInput = {
  goalId: string
  mutationId: string
}

export type OutcomeGoalCompletionResult = {
  completed: boolean
  alreadyRewarded: boolean
  goal: EntityRecord
  event?: RewardEvent
  xpAwarded: number
  coinsAwarded: number
  summary: ProgressionSummary
}

export type RewardCatalogItem = {
  id: string
  title: string
  description?: string
  category?: string
  kind?: 'standard' | 'milestone'
  /** User-defined position in the Milestone Reward path. */
  milestoneOrder?: number
  /** Compressed local image selected by the user. */
  imageUrl?: string
  costCoins: number
  repeatable: boolean
  requiredLevel?: number
  requiredAreaId?: string
  requiredAreaLevel?: number
  /** Optional Accounting locks, stored in the Business book's base-currency minor units. */
  requiredBalanceMinor?: number
  requiredCurrentMonthRevenueMinor?: number
  requiredAverageMonthlyRevenueMinor?: number
  /** Computed at read time. */
  areaRequirement?: {
    id: string
    title: string
    level: number
    requiredLevel: number
    completed: boolean
  }
  requiredGoalType?: 'outcome_goal' | 'input_goal'
  requiredGoalId?: string
  /** Computed at read time; never trusted as the authoritative completion state. */
  goalRequirement?: {
    type: 'outcome_goal' | 'input_goal'
    id: string
    title: string
    completed: boolean
  }
  restoreHp?: number
  active: boolean
  createdAt: string
  updatedAt: string
}

export type RewardMarketSummary = {
  month: string
  monthlyCap: number
  spentThisMonth: number
  remainingThisMonth: number
  unlimited: boolean
  unlockedByGoal?: { id: string; title: string }
}

export type CharacterState = {
  id: 'primary'
  health: number
  maxHealth: number
  earningMultiplier: number
  alive: boolean
  diedAt?: string
  deathCount: number
  pendingSafeConsequence?: string
  highestLevel?: number
  highestLevelStartXp?: number
  updatedAt: string
}

export type WeekGameResult = {
  id: string
  weekStart: string
  weekEnd: string
  /** Frozen when the week is first closed so later settings edits cannot rewrite its rules. */
  progressionEnabledAtClose: boolean
  weekPassRuleAtClose: ProgressionSourceRule
  earningMultiplierAtClose: number
  eligible: boolean
  score: number
  passed: boolean
  coinsEarned: number
  coinPenalty: number
  healthDamage: number
  stalledGoalIds: string[]
  identityDebt: number
  revision: number
  calculatedAt: string
  correctionDeadline: string
  /** A manual exception that preserves the report while preventing its penalties from being reapplied. */
  penaltyResetAt?: string
  penaltyResetMutationId?: string
}

export type IdentityRepDebt = {
  id: string
  identityId: string
  weekStart: string
  adjustment: number
  reason: string
  metricIds: string[]
  kind?: 'penalty' | 'correction' | 'repayment'
  repaymentForLogId?: string
  occurredAt: string
}

export type ProgressionSummary = HudProgressionSummary & {
  lifetimeXp: number
  difficulty: LevelingDifficulty
  xpPerLevel: number
  estimatedDaysToNext: number | null
  recentEvents: RewardEvent[]
  alive: boolean
  safeConsequence?: string
}

export type RewardClaimInput = { rewardId: string; mutationId: string }
export type RewardClaimResult = {
  claimed: boolean
  event: RewardEvent
  reward: RewardCatalogItem
  summary: ProgressionSummary
}

export type ProgressionResetResult = {
  reset: true
  event: RewardEvent
  summary: ProgressionSummary
}

export type PenaltyResetResult = {
  reset: boolean
  event?: RewardEvent
  weekResult?: WeekGameResult
  summary: ProgressionSummary
}

export type SafeConsequenceResult = {
  confirmed: boolean
  event: RewardEvent
  summary: ProgressionSummary
}

export type ProgressionRecalculation = {
  applied: boolean
  generatedAt: string
  correctionWindowHours: number
  changedSourceIds: string[]
  weekResults: WeekGameResult[]
  summary: ProgressionSummary
}

export type GamificationSummary = {
  totalXp: number
  todayXp: number
  coins: number
  gems: number
  masteryRank: number
  masteryTitle: string
  currentRankXp: number
  nextRankXp: number
  rewardMultiplier: number
  streak: number
  streakProtected: boolean
  quests: Array<{ id: string; title: string; kind: string; xp: number; completed: boolean; route: string }>
  achievements: Array<{ id: string; title: string; description: string; progress: number; target: number; achieved: boolean }>
  nextAchievement: { id: string; title: string; description: string; progress: number; target: number; achieved: boolean } | null
  recentRewards: EntityRecord[]
}

export type QuickCaptureKind = 'task' | 'mission' | 'resistance' | 'metric' | 'note'

export type AppEntity =
  | 'domains'
  | 'metrics'
  | 'floors'
  | 'levels'
  | 'identityVotes'
  | 'standards'
  | 'missionTemplates'
  | 'dashboardWidgets'
  | 'protocols'
  | 'rules'
  | 'browserRules'
  | 'wars'
  | 'strategies'
  | 'ideas'
  | 'observations'
  | 'floorSnapshots'
  | 'missions'
  | 'calendarBlocks'
  | 'identityVoteLogs'
  | 'resistanceLogs'
  | 'driftEvents'
  | 'recoveryLogs'
  | 'dailyReviews'
  | 'weeklyReviews'
  | 'rewards'
  | 'profiles'
  | 'becomingSelf'
  | 'driveVacuums'
  | 'sacrifices'
  | 'beliefMaps'
  | 'beliefEvidence'
  | 'dailySessions'
  | 'browserTabs'
  | 'doctrineDocs'
  | 'coachRuns'
  | 'auditEvents'
  | 'workspaces'
  | 'workspaceDatabases'
  | 'workspaceRecords'
  | 'savedViews'
  | 'dashboards'
  | 'formulas'
  | 'automations'
  | 'automationRuns'
  | 'goals'
  | 'projects'
  | 'tasks'
  | 'habits'
  | 'habitLogs'
  | 'beliefExperiments'
  | 'environmentChanges'
  | 'floorTrainingCycles'
  | 'syncMappings'
  | 'syncConflicts'
  | 'workspacePages'
  | 'pageBlocks'
  | 'semanticBindings'
  | 'workflowTemplates'
  | 'workflowRuns'
  | 'calendarSources'
  | 'recurrenceRules'
  | 'reminders'
  | 'revisions'
  | 'trashEntries'
  | 'focusSessions'
  | 'focusSegments'
  | 'activitySegments'
  | 'activityRules'
  | 'activityReviewItems'
  | 'energySnapshots'
  | 'energyLedger'
  | 'batteryEfficiency'
  | 'rewardEvents'
  | 'rewardCatalog'
  | 'characterStates'
  | 'levelEpochs'
  | 'weekGameResults'
  | 'identityRepDebt'
  | 'priorityDayLogs'
  | 'morningRoutineItems'
  | 'morningRoutineLogs'

export type EntityRecord = Record<string, unknown> & { id: string }

export type MorningRoutineItem = {
  id: string
  title: string
  /** Local weekdays, Sunday = 0. */
  weekdays: number[]
  active: boolean
  sortOrder: number
}

export type MorningRoutineCheck = {
  id: string
  itemId: string
  title: string
  date: string
  completed: boolean
  rewardXp?: number
  rewardCoins?: number
  resistanceId?: string
  resistanceThought?: string
}

export type MorningRoutineOverview = {
  date: string
  today: string
  items: MorningRoutineItem[]
  checks: MorningRoutineCheck[]
  whyLines: string[]
  reward: { xp: number; coins: number; enabled: boolean; limit: number }
}

export type BootstrapData = {
  settings: Record<string, string>
  activePreset: PresetPack
  entities: Partial<Record<AppEntity, EntityRecord[]>>
  diagnostics: {
    databasePath: string
    appVersion: string
    platform: string
    migrations: number
  }
  workspace?: EntityRecord
  databases?: WorkspaceDatabase[]
  views?: SavedView[]
  dashboards?: Dashboard[]
  pages?: WorkspacePage[]
}

export type SoundtrackTrack = {
  id: string
  title: string
  fileName: string
  addedAt: string
  available: boolean
  streamUrl: string
}

export type SoundtrackState = {
  tracks: SoundtrackTrack[]
  currentTrackId?: string
  playing: boolean
  /** Linear media volume from 0 to 1. */
  volume: number
}

export type CoachRequest = {
  mode: 'resistance' | 'night_review' | 'weekly_review' | 'mission'
  input: string
  context: Record<string, unknown>
}

export type CoachResponse = {
  diagnosis: string
  pattern: string
  recommendedAction: string
  cautions: string[]
  source: 'offline' | 'openai'
}

export type BrowserViewState = {
  visible: boolean
  tabId?: string
  url?: string
  title?: string
  canGoBack?: boolean
  canGoForward?: boolean
  attackMode?: boolean
  zoomFactor?: number
}

export type BrowserViewBounds = {
  x: number
  y: number
  width: number
  height: number
  viewportWidth?: number
  viewportHeight?: number
}

export type NotionDataSource = { id: string; title: string; url: string }
export type NotionSyncReview = {
  id: string
  databaseId: string
  dataSourceId: string
  remoteId: string
  localId?: string
  incoming: EntityRecord
  local?: EntityRecord
  remoteEditedAt?: string
}

export type AccountingCurrency = 'USD' | 'VND' | 'USDT' | string

export type AccountingBook = {
  id: string
  name: string
  baseCurrency: AccountingCurrency
  archived: boolean
  revision: number
  createdAt: string
  updatedAt: string
}

export type MoneyAccount = {
  id: string
  bookId: string
  name: string
  kind: 'bank' | 'cash' | 'crypto' | 'platform'
  currency: AccountingCurrency
  archived: boolean
  revision: number
  createdAt: string
  updatedAt: string
  balanceMinor?: number
  baseBalanceMinor?: number
}

export type AccountingCategory = {
  id: string
  bookId: string
  name: string
  kind: 'income' | 'expense' | 'equity' | 'fx'
  systemKey?: string
  archived: boolean
  revision: number
  createdAt: string
  updatedAt: string
}

export type JournalLine = {
  id: string
  entryId: string
  accountId?: string
  accountName?: string
  categoryId?: string
  currency: AccountingCurrency
  nativeAmount: number
  debitBase: number
  creditBase: number
  rateToBase?: string
}

export type JournalEntry = {
  id: string
  bookId: string
  kind: 'income' | 'expense' | 'transfer' | 'exchange' | 'opening' | 'refund' | 'owner_transfer' | 'reversal'
  occurredAt: string
  description: string
  status: 'draft' | 'posted' | 'reversed'
  linkId?: string
  reversedEntryId?: string
  rateAsOf?: string
  revision: number
  createdAt: string
  updatedAt: string
  lines: JournalLine[]
  displayAmountMinor?: number
  displayCurrency?: AccountingCurrency
}

export type MonthlyBudget = {
  id: string
  bookId: string
  categoryId: string
  month: string
  limitBase: number
  spentBase: number
  remainingBase: number
  paceBase: number
  revision: number
  createdAt: string
  updatedAt: string
}

export type AccountingBudgetGoal = {
  id: string
  name: string
  mode: 'refill' | 'accumulate'
  allocationType: 'fixed' | 'percent' | 'remainder'
  currency: 'USD' | 'VND'
  /** Refill target or fixed monthly allocation, in native minor units. */
  targetMinor: number
  percentBasisPoints: number
  capMinor?: number
  balanceMinor: number
  priority: number
  prerequisiteGoalId?: string
  /** Default real account where this reserved money should live. */
  destinationAccountId?: string
  enabled: boolean
  archived: boolean
  lastAllocationMonth?: string
  lastAllocationMinor: number
  lastAllocationSourceBaseMinor: number
  revision: number
  createdAt: string
  updatedAt: string
}

export type AccountingBudgetGoalInput = {
  id?: string
  name: string
  mode: AccountingBudgetGoal['mode']
  allocationType: AccountingBudgetGoal['allocationType']
  currency: AccountingBudgetGoal['currency']
  target: string
  percent: number
  cap: string
  priority: number
  prerequisiteGoalId?: string
  destinationAccountId?: string
  enabled: boolean
}

export type AccountingBudgetBucketEntry = {
  id: string
  month: string
  kind: 'month_end_allocation' | 'transfer'
  sourceGoalId?: string
  destinationGoalId?: string
  amountMinor: number
  currency: 'USD' | 'VND'
  sourceBaseMinor: number
  note: string
  createdAt: string
}

export type AccountingBudgetBucketTransferInput = {
  sourceGoalId: string
  destinationGoalId: string
  amount: string
  note?: string
}

export type AccountingBudgetGoalAllocationResult = {
  month: string
  sourceCurrency: 'USD'
  profitPoolMinor: number
  alreadyAllocatedMinor: number
  newlyAllocatedMinor: number
  remainingMinor: number
  goals: AccountingBudgetGoal[]
}

export type AccountingBudgetFundingAction = {
  id: string
  month: string
  budgetGoalId: string
  destinationAccountId?: string
  amountMinor: number
  currency: 'USD' | 'VND'
  sourceBaseMinor: number
  status: 'pending' | 'funded'
  journalEntryId?: string
  fundedAt?: string
  revision: number
  createdAt: string
  updatedAt: string
}

export type AccountingBudgetFundingInput = {
  id: string
  sourceAccountId: string
  sourceAmount?: string
  destinationAmount?: string
  feeAmount?: string
  sourceRateToBase?: string
  destinationRateToBase?: string
  occurredAt: string
}

export type ExchangeRate = {
  id: string
  bookId: string
  currency: AccountingCurrency
  rateToBase: string
  asOf: string
  createdAt: string
}

export type AccountingConflict = {
  id: string
  entityType: string
  entityId: string
  local: Record<string, unknown>
  incoming: Record<string, unknown>
  status: 'open' | 'resolved'
  createdAt: string
  resolvedAt?: string
}

export type AccountingSyncStatus = {
  state: 'idle' | 'discovering' | 'syncing' | 'synced' | 'local_only' | 'pairing' | 'error'
  paired: boolean
  active: boolean
  deviceId: string
  deviceName: string
  peerName?: string
  lastSyncAt?: string
  message?: string
  receivedEvents?: number
  sentEvents?: number
}

export type AccountingDashboard = {
  month: string
  selectedBookId: string
  books: AccountingBook[]
  accounts: MoneyAccount[]
  availableAccounts: MoneyAccount[]
  categories: AccountingCategory[]
  entries: JournalEntry[]
  budgets: MonthlyBudget[]
  budgetGoals: AccountingBudgetGoal[]
  budgetBucketLedger: AccountingBudgetBucketEntry[]
  budgetFundingActions: AccountingBudgetFundingAction[]
  budgetGoalPool: {
    sourceCurrency: 'USD'
    profitPoolMinor: number
    allocatedMinor: number
    remainingMinor: number
  }
  metricMappings: AccountingMetricMapping[]
  conflicts: AccountingConflict[]
  summary: {
    startingBalanceBase: number
    cashBase: number
    incomeBase: number
    expensesBase: number
    profitBase: number
    cashReceivedBase: number
    budgetRemainingBase: number
  }
  sync: AccountingSyncStatus
}

export type AccountingMotivationSummary = {
  bookId: string
  bookName: string
  currency: AccountingCurrency
  startingBalanceMinor: number
  currentBalanceMinor: number
  cumulativeNetProfitMinor: number
  currentMonthRevenueMinor: number
  currentMonthNetProfitMinor: number
  averageMonthlyRevenueMinor: number
  rewardAllowanceMinor: number
  recordedMonths: number
  monthlyRevenue: Array<{ month: string; revenueMinor: number }>
  generatedAt: string
}

export type AccountingTransactionInput = {
  id?: string
  kind: JournalEntry['kind']
  bookId: string
  occurredAt: string
  description: string
  status?: 'draft' | 'posted'
  accountId?: string
  sourceAccountId?: string
  destinationAccountId?: string
  categoryId?: string
  amount: string
  destinationAmount?: string
  feeAmount?: string
  sourceRateToBase?: string
  destinationRateToBase?: string
  rateAsOf?: string
}

export type AccountingAccountInput = Pick<MoneyAccount, 'name' | 'bookId' | 'kind' | 'currency'> & { id?: string }
export type AccountingCategoryInput = Pick<AccountingCategory, 'name' | 'bookId' | 'kind'> & { id?: string }
export type AccountingBudgetInput = { id?: string; bookId: string; categoryId: string; month: string; limit: string }
export type AccountingMetricMapping = {
  id: string
  bookId: string
  metricId: string
  source: 'gross_income' | 'net_profit' | 'cash_received'
  enabled: boolean
}
export type AccountingWeeklyCloseInput = { bookId: string; weekStart: string }
export type AccountingPairingCode = { code: string; expiresAt: string }
export type AccountingFxQuote = {
  baseCurrency: 'USD'
  quoteCurrency: 'VND'
  rate: string
  rateDate: string
  fetchedAt: string
  source: 'Frankfurter'
  stale: boolean
}

/** Where the renderer is running: the Electron desktop app, or a browser talking to the server. */
export type RuntimeInfo = { kind: 'desktop' | 'web' }

export type TranscendenceApi = {
  runtime: RuntimeInfo
  bootstrap: () => Promise<BootstrapData>
  accounting: {
    dashboard: (bookId?: string, month?: string) => Promise<AccountingDashboard>
    motivation: () => Promise<AccountingMotivationSummary>
    post: (input: AccountingTransactionInput) => Promise<JournalEntry | JournalEntry[]>
    postDraft: (id: string) => Promise<JournalEntry>
    reverse: (id: string, reason: string) => Promise<JournalEntry>
    deleteEntry: (id: string) => Promise<void>
    latestUsdVnd: (refresh?: boolean) => Promise<AccountingFxQuote>
    saveAccount: (input: AccountingAccountInput) => Promise<MoneyAccount>
    archiveAccount: (id: string) => Promise<void>
    saveCategory: (input: AccountingCategoryInput) => Promise<AccountingCategory>
    archiveCategory: (id: string) => Promise<void>
    saveBudget: (input: AccountingBudgetInput) => Promise<MonthlyBudget>
    deleteBudget: (id: string) => Promise<void>
    saveBudgetGoal: (input: AccountingBudgetGoalInput) => Promise<AccountingBudgetGoal>
    archiveBudgetGoal: (id: string) => Promise<void>
    allocateBudgetGoals: (month: string) => Promise<AccountingBudgetGoalAllocationResult>
    moveBudgetGoalFunds: (input: AccountingBudgetBucketTransferInput) => Promise<AccountingBudgetBucketEntry>
    fundBudgetGoal: (input: AccountingBudgetFundingInput) => Promise<AccountingBudgetFundingAction>
    saveMetricMapping: (input: AccountingMetricMapping) => Promise<AccountingMetricMapping>
    closeWeek: (input: AccountingWeeklyCloseInput) => Promise<void>
    exportCsv: (kind: 'transactions' | 'ledger' | 'balances' | 'budgets' | 'cashflow', bookId?: string) => Promise<string | null>
    exportJson: () => Promise<string | null>
    importJson: () => Promise<boolean>
    openSyncWindow: () => Promise<AccountingSyncStatus>
    syncStatus: () => Promise<AccountingSyncStatus>
    stopSync: () => Promise<AccountingSyncStatus>
    syncNow: () => Promise<AccountingSyncStatus>
    createPairingCode: () => Promise<AccountingPairingCode>
    joinPairing: (code: string) => Promise<AccountingSyncStatus>
    revokePeer: () => Promise<AccountingSyncStatus>
    resolveConflict: (id: string, choice: 'local' | 'incoming') => Promise<void>
  }
  entities: {
    list: (entity: AppEntity) => Promise<EntityRecord[]>
    upsert: (entity: AppEntity, record: EntityRecord) => Promise<EntityRecord>
    remove: (entity: AppEntity, id: string) => Promise<void>
  }
  presets: {
    exportCurrent: () => Promise<PresetPack>
    importPack: (pack: PresetPack) => Promise<PresetPack>
    reset: () => Promise<PresetPack>
  }
  metrics: {
    log: (observation: Omit<MetricObservation, 'createdAt' | 'updatedAt'>) => Promise<MetricObservation>
    calculateFloors: (date?: string) => Promise<FloorCalculation[]>
    evaluateLevel: (date?: string) => Promise<LevelEvaluation>
    analyzeOscillation: (metricId: string, rangeDays?: number, date?: string) => Promise<OscillationAnalysis>
    floorPromotions: (date?: string) => Promise<FloorPromotionCandidate[]>
    decideFloorPromotion: (floorId: string, suggestedFloor: number, accept: boolean) => Promise<void>
  }
  workspace: {
    get: () => Promise<{
      workspace: EntityRecord
      databases: WorkspaceDatabase[]
      views: SavedView[]
      dashboards: Dashboard[]
    }>
    saveDatabase: (database: WorkspaceDatabase) => Promise<WorkspaceDatabase>
    archiveDatabase: (id: string) => Promise<void>
    listRecords: (databaseId: string) => Promise<EntityRecord[]>
    saveRecord: (databaseId: string, record: EntityRecord) => Promise<EntityRecord>
    archiveRecord: (databaseId: string, id: string) => Promise<void>
    saveView: (view: SavedView) => Promise<SavedView>
    saveDashboard: (dashboard: Dashboard) => Promise<Dashboard>
    installTemplate: (templateId: string) => Promise<void>
    listPages: () => Promise<WorkspacePage[]>
    savePage: (page: WorkspacePage) => Promise<WorkspacePage>
    archivePage: (id: string) => Promise<void>
    duplicatePage: (id: string) => Promise<WorkspacePage>
    listTrash: () => Promise<EntityRecord[]>
    restoreTrash: (id: string) => Promise<void>
    listBlocks: (pageId: string) => Promise<PageBlock[]>
    saveBlock: (block: PageBlock) => Promise<PageBlock>
    archiveBlock: (id: string) => Promise<void>
    listRevisions: (entityType?: string, entityId?: string) => Promise<Revision[]>
    restoreRevision: (revisionId: string) => Promise<void>
    calendarItems: (from: string, to: string) => Promise<CalendarItem[]>
    reschedule: (databaseId: string, recordId: string, start: string, end?: string) => Promise<EntityRecord>
    getWorkflow: (date?: string) => Promise<WorkflowRun>
    saveWorkflowTemplate: (template: WorkflowTemplate) => Promise<WorkflowTemplate>
    updateWorkflowStep: (runId: string, stepId: string, changes: Record<string, unknown>) => Promise<WorkflowRun>
  }
  habits: {
    list: () => Promise<EntityRecord[]>
    save: (habit: HabitDefinition) => Promise<EntityRecord>
    log: (habitId: string, date: string, value: number | boolean, skipped?: boolean) => Promise<EntityRecord>
  }
  formulas: {
    evaluate: (ast: FormulaNode, context: Record<string, unknown>) => Promise<unknown>
  }
  automations: {
    run: (triggerType: string, payload: Record<string, unknown>, dryRun?: boolean) => Promise<EntityRecord[]>
  }
  execution: {
    commandCenter: (date?: string) => Promise<CommandCenterSummary>
    guide: (date?: string) => Promise<GuideSummary>
    quickCapture: (kind: QuickCaptureKind, payload: Record<string, unknown>) => Promise<EntityRecord>
    getRobotState: (date?: string) => Promise<{ state: RobotState; context: DayGateContext }>
    advanceRobotState: (state: RobotState, date?: string) => Promise<{ state: RobotState; context: DayGateContext }>
    generateMissions: () => Promise<EntityRecord[]>
    closeDay: (date?: string) => Promise<{ closed: boolean; reasons: string[] }>
    runWeeklyReview: (weekStart: string) => Promise<EntityRecord>
    gamification: (date?: string) => Promise<GamificationSummary>
  }
  progression: {
    getSummary: () => Promise<ProgressionSummary>
    getSettings: () => Promise<LevelingSettings>
    updateSettings: (patch: LevelingSettingsPatch) => Promise<LevelingSettings>
    listRewards: () => Promise<RewardCatalogItem[]>
    saveReward: (reward: Partial<RewardCatalogItem> & Pick<RewardCatalogItem, 'id' | 'title' | 'costCoins'>) => Promise<RewardCatalogItem>
    deleteReward: (id: string) => Promise<void>
    claimReward: (input: RewardClaimInput) => Promise<RewardClaimResult>
    confirmSafeConsequence: (input: { mutationId: string }) => Promise<SafeConsequenceResult>
    recalculate: (input: { apply: boolean }) => Promise<ProgressionRecalculation>
    reset: (input: { mutationId: string }) => Promise<ProgressionResetResult>
    resetLatestPenalty: (input: { mutationId: string }) => Promise<PenaltyResetResult>
    completeOutcomeGoal: (input: OutcomeGoalCompletionInput) => Promise<OutcomeGoalCompletionResult>
  }
  areas: {
    overview: (date?: string) => Promise<AreaOverview>
  }
  morningRoutine: {
    overview: (date?: string) => Promise<MorningRoutineOverview>
    save: (item: MorningRoutineItem) => Promise<MorningRoutineItem>
    remove: (id: string) => Promise<void>
    check: (input: { itemId: string; date: string; completed: boolean }) => Promise<MorningRoutineOverview>
    feelResistance: (input: { itemId: string; date: string; thought: string }) => Promise<MorningRoutineOverview>
  }
  sleep: {
    overview: (date?: string) => Promise<SleepOverview>
    save: (input: SleepLogInput) => Promise<SleepOverview>
    remove: (id: string) => Promise<SleepOverview>
  }
  performance: {
    overview: (date?: string) => Promise<PerformanceOverview>
    endWeek: (date?: string) => Promise<PerformanceOverview>
    deleteWeek: (id: string) => Promise<PerformanceOverview>
  }
  focus: {
    state: (date?: string) => Promise<FocusSessionState>
    start: {
      (options?: FocusStartOptions): Promise<FocusSessionState>
      (taskId?: string, targetMinutes?: number, mode?: FocusMode): Promise<FocusSessionState>
    }
    pause: (reason?: string) => Promise<FocusSessionState>
    resume: () => Promise<FocusSessionState>
    /** Adds minutes to the target of the active countdown without changing elapsed time. */
    extend: (minutes: number) => Promise<FocusSessionState>
    assignTask: (taskId?: string) => Promise<FocusSessionState>
    /** Associates an optional Google Calendar priority without replacing the session task/title. */
    assignPriorityTask: (priorityTaskKey?: string, priorityTaskTitle?: string) => Promise<FocusSessionState>
    assignLabel: (labelId?: string) => Promise<FocusSessionState>
    stop: (complete?: boolean) => Promise<FocusSessionState>
    completeReview: (sessionId: string, results: FocusCompletionResult[]) => Promise<FocusSessionState>
    logOutput: (metricId: string, value: number) => Promise<FocusSessionState>
    showHud: () => Promise<void>
    hideHud: () => Promise<void>
    showMap: () => Promise<void>
    hideMap: () => Promise<void>
    toggleClickThrough: () => Promise<boolean>
    onChanged: (callback: () => void) => () => void
    onClickThrough: (callback: (enabled: boolean) => void) => () => void
  }
  timeTracking: {
    dashboard: (input?: string | TimeTrackingRange) => Promise<TimeTrackingDashboard>
    report: (range: TimeTrackingRange) => Promise<TimeTrackingReport>
    saveLabel: (input: TimeLabelInput) => Promise<TimeLabel>
    archiveLabel: (id: string) => Promise<void>
    savePlan: (input: TimePlanInput) => Promise<TimePlan>
    archivePlan: (id: string) => Promise<void>
    saveManualEntry: (input: TimeEntryInput) => Promise<TimeEntry>
    updateEntry: (input: TimeEntryUpdateInput) => Promise<TimeEntry>
    entryActivity: (id: string) => Promise<ActivityEvidence[]>
    deleteEntry: (id: string) => Promise<void>
    /** @deprecated Retained for compatibility with older renderer bundles. */
    deleteManualEntry: (id: string) => Promise<void>
    getSettings: () => Promise<TimeTrackingSettings>
    setSettings: (patch: Partial<TimeTrackingSettings>) => Promise<TimeTrackingSettings>
    getUniversalGodMode: () => Promise<UniversalGodModeState>
    startUniversalGodMode: (input: UniversalGodModeStartInput) => Promise<UniversalGodModeState>
    endUniversalGodMode: (challenge: UniversalGodModeExitChallenge) => Promise<UniversalGodModeState>
    getLaunchOnStartup: () => Promise<boolean>
    setLaunchOnStartup: (enabled: boolean) => Promise<boolean>
    saveRule: (input: ActivityRuleInput) => Promise<ActivityRule>
    archiveRule: (id: string) => Promise<void>
    onChanged: (callback: () => void) => () => void
  }
  hud: {
    getSnapshot: () => Promise<HudSnapshot>
    setMode: (mode: HudMode) => Promise<HudSnapshot>
    fitContent: (size: HudContentSize) => Promise<HudWindowFitResult>
    setMetric: (input: HudMetricMutation) => Promise<HudSnapshot>
    defeatResistance: (input: HudResistanceDefeatInput) => Promise<HudResistanceEncounterResult>
    feelResistance: (input: HudResistanceFeltInput) => Promise<HudResistanceEncounterResult>
    continueResistance: (input: HudResistanceContinueInput) => Promise<HudSnapshot>
    failResistance: (input: HudResistanceContinueInput) => Promise<HudSnapshot>
    setPreferences: (patch: Partial<HudPreferences>) => Promise<HudSnapshot>
    onChanged: (callback: () => void) => () => void
  }
  googleCalendar: {
    importCredentials: () => Promise<GoogleCalendarHudState>
    connect: () => Promise<GoogleCalendarHudState>
    setSelectedCalendarIds: (ids: string[]) => Promise<GoogleCalendarHudState>
    setEventDone: (calendarId: string, eventId: string, done: boolean, priority: GoogleCalendarTaskPriority) => Promise<GoogleCalendarHudState>
    setEventPriority: (calendarId: string, eventId: string, priority: GoogleCalendarTaskPriority) => Promise<GoogleCalendarHudState>
    createPriorityTask: (input: GoogleCalendarTaskCreateInput) => Promise<GoogleCalendarHudState>
    refresh: () => Promise<GoogleCalendarHudState>
    disconnect: () => Promise<GoogleCalendarHudState>
    onChanged: (callback: () => void) => () => void
  }
  planning: {
    list: (date?: string, syncCalendar?: boolean, view?: 'week' | 'month') => Promise<PlanningSnapshot>
    weekTasks: (date?: string) => Promise<PlanningWeekTasks>
    saveTask: (record: EntityRecord) => Promise<EntityRecord>
    saveWorkBlock: (record: EntityRecord) => Promise<EntityRecord>
    archiveWorkBlock: (id: string) => Promise<void>
    batchUpdateTasks: (input: { ids: string[]; projectId?: string | null; date?: string }) => Promise<EntityRecord[]>
    saveProject: (record: EntityRecord) => Promise<EntityRecord>
    reorderCompany: (databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => Promise<void>
    reorder: (databaseId: 'db_tasks' | 'db_projects', groupKey: string, ids: string[]) => Promise<void>
    archiveTask: (id: string, removeCalendar: boolean) => Promise<void>
    archiveProject: (id: string) => Promise<void>
    resolveConflict: (id: string, choice: 'local' | 'calendar') => Promise<EntityRecord>
    onChanged: (callback: () => void) => () => void
  }
  company: {
    status: () => Promise<AccountingSyncStatus>
    members: () => Promise<Array<{ deviceId: string; deviceName: string; role: string; lastSeenAt: string }>>
    renameMember: (deviceId: string, name: string) => Promise<Array<{ deviceId: string; deviceName: string; role: string; lastSeenAt: string }>>
    conflicts: () => Promise<import('./company.js').CompanyConflict[]>
    resolveConflict: (id: string, choice: 'local' | 'incoming') => Promise<void>
    createPairingCode: () => Promise<AccountingPairingCode>
    joinPairing: (code: string) => Promise<AccountingSyncStatus>
    revokePeer: () => Promise<AccountingSyncStatus>
    openSync: () => Promise<AccountingSyncStatus>
    stopSync: () => Promise<AccountingSyncStatus>
    sharePreview: (databaseId: import('./company.js').CompanyDatabaseId, id: string) => Promise<Array<{ databaseId: import('./company.js').CompanyDatabaseId; record: EntityRecord }>>
    share: (databaseId: import('./company.js').CompanyDatabaseId, id: string) => Promise<Array<{ databaseId: import('./company.js').CompanyDatabaseId; record: EntityRecord }>>
    unshare: (databaseId: import('./company.js').CompanyDatabaseId, id: string) => Promise<void>
    onChanged: (callback: () => void) => () => void
    onDataChanged: (callback: () => void) => () => void
  }
  settings: {
    get: () => Promise<Record<string, string>>
    set: (key: string, value: string) => Promise<void>
    setSecret: (key: 'openai_api_key' | 'notion_api_key', value: string) => Promise<void>
    hasSecret: (key: 'openai_api_key' | 'notion_api_key') => Promise<boolean>
  }
  soundtrack: {
    state: () => Promise<SoundtrackState>
    importMp3: () => Promise<SoundtrackState>
    remove: (trackId: string) => Promise<SoundtrackState>
    select: (trackId: string, play?: boolean) => Promise<SoundtrackState>
    setPlaying: (playing: boolean) => Promise<SoundtrackState>
    setVolume: (volume: number) => Promise<SoundtrackState>
    next: () => Promise<SoundtrackState>
    previous: () => Promise<SoundtrackState>
    onChanged: (callback: (state: SoundtrackState) => void) => () => void
  }
  browser: {
    show: (tabId: string) => Promise<BrowserViewState>
    hide: () => Promise<void>
    setLayout: (insets: { top?: number; left?: number; right?: number; bottom?: number }) => Promise<BrowserViewState>
    setBounds: (bounds: BrowserViewBounds) => Promise<BrowserViewState>
    navigate: (url: string) => Promise<BrowserViewState>
    back: () => Promise<BrowserViewState>
    forward: () => Promise<BrowserViewState>
    reload: () => Promise<BrowserViewState>
    setZoom: (factor: number) => Promise<BrowserViewState>
    setAttackMode: (enabled: boolean) => Promise<BrowserViewState>
    onState: (callback: (state: BrowserViewState) => void) => () => void
  }
  embeds: {
    show: (id: string, url: string, bounds: BrowserViewBounds, persistent?: boolean) => Promise<void>
    hide: (id: string) => Promise<void>
    setBounds: (id: string, bounds: BrowserViewBounds) => Promise<void>
    getBounds: (id: string) => Promise<BrowserViewBounds | null>
    getUrl: (id: string) => Promise<string | null>
    reload: (id: string) => Promise<void>
    navigate: (id: string, url: string) => Promise<void>
    setZoom: (id: string, factor: number) => Promise<number>
  }
  zoom: {
    get: () => Promise<number>
    set: (factor: number) => Promise<number>
  }
  integrations: {
    coach: (request: CoachRequest) => Promise<CoachResponse>
    estimateMeal: (request: MealEstimateRequest) => Promise<MealEstimateResponse>
    importDoctrinePdf: () => Promise<{ imported: number; title?: string }>
    searchDoctrine: (query: string) => Promise<Array<{ id: string; title: string; content: string }>>
    notionStatus: () => Promise<{ connected: boolean; workspace?: string }>
    notionDiscover: () => Promise<NotionDataSource[]>
    notionPush: (databaseId: string, dataSourceId: string) => Promise<{ pushed: number }>
    notionReview: (databaseId: string, dataSourceId: string) => Promise<NotionSyncReview[]>
    notionApply: (reviewId: string) => Promise<EntityRecord>
  }
  data: {
    backup: () => Promise<string | null>
    restore: () => Promise<boolean>
    exportJson: () => Promise<string | null>
    resetTrackedStats: () => Promise<void>
    /** Explicit maintenance only; never run synchronously during startup. */
    compact: () => Promise<void>
  }
}

/** Window controls of the Electron shell, present in local mode and server mode; absent in a plain browser. */
export type DesktopShell = {
  setTitleBar: (symbolColor: string) => Promise<void>
  server: () => Promise<{ url?: string; enabled: boolean }>
  connectServer: (url: string) => Promise<{ ok: boolean; message?: string }>
  useLocalWorkspace: () => Promise<void>
}

declare global {
  interface Window {
    transcendence: TranscendenceApi
    transcendenceShell?: DesktopShell
  }
}

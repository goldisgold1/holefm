import type { Dashboard, EntityRecord, SavedView, WorkspaceDatabase } from './contracts.js'

export type WorkspaceTemplate = {
  id: string
  name: string
  description: string
  workspace: EntityRecord
  databases: WorkspaceDatabase[]
  views: SavedView[]
  dashboards: Dashboard[]
  records: Array<{ databaseId: string; record: EntityRecord }>
}

const workspaceId = 'workspace_primary'

function database(
  id: string,
  name: string,
  systemType: string,
  properties: WorkspaceDatabase['properties'],
  sortOrder: number
): WorkspaceDatabase {
  return { id, workspaceId, name, systemType, properties, sortOrder, icon: 'database', color: '#60a5fa', archived: false }
}

const common = [
  { id: 'title', name: 'Name', type: 'title' as const, required: true, protected: true, options: [], config: {} },
  { id: 'status', name: 'Status', type: 'status' as const, required: true, protected: false, options: ['Backlog', 'Active', 'Scheduled', 'Doing', 'Done', 'Paused'], config: {} },
  { id: 'notes', name: 'Notes', type: 'rich_text' as const, required: false, protected: false, options: [], config: {} }
]

const databases: WorkspaceDatabase[] = [
  database('db_goals', 'Goals', 'goals', [
    ...common,
    { id: 'baseline', name: 'Baseline', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'target', name: 'Target', type: 'number', required: true, protected: false, options: [], config: {} },
    { id: 'currentValue', name: 'Current result', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'metricId', name: 'Metric', type: 'metric_reference', required: false, protected: false, options: [], config: {} },
    { id: 'goalMetricWindow', name: 'Metric period', type: 'select', required: false, protected: false, options: ['current_month', 'goal_period', 'latest'], config: {} },
    { id: 'goalMetricDirection', name: 'Metric direction', type: 'select', required: false, protected: false, options: ['higher_better', 'lower_better'], config: {} },
    { id: 'leadMetricIds', name: 'Lead metrics', type: 'multi_select', required: false, protected: false, options: [], config: {} },
    { id: 'floorId', name: 'Floor to raise', type: 'relation', relationDatabaseId: 'db_floors', required: false, protected: false, options: [], config: {} },
    { id: 'strategy', name: 'Active strategy', type: 'rich_text', required: false, protected: false, options: [], config: {} },
    { id: 'keyActions', name: 'Key actions', type: 'rich_text', required: false, protected: false, options: [], config: {} },
    { id: 'constraints', name: 'Constraints', type: 'rich_text', required: false, protected: false, options: [], config: {} },
    { id: 'becomingSelf', name: 'Becoming self proof', type: 'rich_text', required: false, protected: false, options: [], config: {} },
    { id: 'inputGoals', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { reciprocal: true, reciprocalPropertyId: 'goalId' } },
    { id: 'reviewDate', name: 'Review date', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'startDate', name: 'Plan from', type: 'date', required: false, protected: true, options: [], config: {} },
    { id: 'deadline', name: 'Plan until', type: 'date', required: false, protected: true, options: [], config: {} },
    { id: 'whyChain', name: 'Why chain', type: 'rich_text', required: false, protected: false, options: [], config: {} },
    { id: 'completionCriteria', name: 'Completion criteria', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'xpReward', name: 'Completion XP', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'coinReward', name: 'Completion coins', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'completedAt', name: 'Completed at', type: 'date_range', required: false, protected: true, options: [], config: {} },
    { id: 'completionRewardSourceId', name: 'Completion reward source', type: 'text', required: false, protected: true, options: [], config: {} },
    { id: 'gemReward', name: 'Completion gems', type: 'number', required: false, protected: false, options: [], config: {} }
  ], 1),
  database('db_input_goals', 'Input Goals', 'input_goals', [
    ...common,
    { id: 'goalId', name: 'Outcome goal', type: 'relation', relationDatabaseId: 'db_goals', required: true, protected: false, options: [], config: { multiple: false, reciprocal: true, reciprocalPropertyId: 'inputGoals' } },
    { id: 'metricIds', name: 'Metrics / KPIs', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'inputGoalIds' } },
    { id: 'floorIds', name: 'Floors', type: 'relation', relationDatabaseId: 'db_floors', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'inputGoalIds' } },
    { id: 'projectIds', name: 'Projects', type: 'relation', relationDatabaseId: 'db_projects', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'inputGoalIds' } },
    { id: 'taskIds', name: 'Tasks', type: 'relation', relationDatabaseId: 'db_tasks', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'inputGoalIds' } },
    { id: 'habitIds', name: 'Habits', type: 'relation', relationDatabaseId: 'db_habits', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'inputGoalIds' } },
    { id: 'workflowStepIds', name: 'Workflow steps', type: 'multi_select', required: false, protected: false, options: [], config: {} },
    { id: 'progressMode', name: 'Progress calculation', type: 'select', required: true, protected: false, options: ['average_completion', 'sum_completion', 'lowest_completion'], config: {} },
    { id: 'sourceTargets', name: 'Source targets', type: 'formula', required: false, protected: true, options: [], config: {} },
    { id: 'startDate', name: 'Start date', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'deadline', name: 'Deadline', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'weight', name: 'Goal weight', type: 'number', required: false, protected: false, options: [], config: {} }
  ], 2),
  database('db_projects', 'Projects', 'projects', [
    ...common,
    { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
    { id: 'inputGoalIds', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'projectIds' } },
    { id: 'outcome', name: 'Outcome', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'deadline', name: 'Deadline', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'priority', name: 'Priority', type: 'select', required: true, protected: false, options: ['Primary', 'Maintenance', 'Backlog'], config: {} },
    { id: 'progress', name: 'Progress', type: 'progress', required: false, protected: false, options: [], config: {} },
    { id: 'bottleneck', name: 'Bottleneck', type: 'text', required: false, protected: false, options: [], config: {} }
  ], 3),
  database('db_tasks', 'Tasks', 'tasks', [
    ...common,
    { id: 'projectId', name: 'Project', type: 'relation', relationDatabaseId: 'db_projects', required: false, protected: false, options: [], config: {} },
    { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
    { id: 'inputGoalIds', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'taskIds' } },
    { id: 'successCondition', name: 'Success condition', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'estimateMinutes', name: 'Estimate', type: 'duration', required: true, protected: false, options: [], config: {} },
    { id: 'scheduledStart', name: 'Scheduled start', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'scheduledEnd', name: 'Scheduled end', type: 'date', required: false, protected: false, options: [], config: {} },
    { id: 'taskType', name: 'Type', type: 'select', required: true, protected: false, options: ['Deep Work', 'Output', 'Maintenance', 'Admin', 'Routine'], config: {} },
    { id: 'priority', name: 'Priority', type: 'select', required: false, protected: false, options: ['Low', 'Medium', 'High'], config: {} },
    { id: 'keyAction', name: 'Key action', type: 'boolean', required: false, protected: false, options: [], config: {} },
    { id: 'difficulty', name: 'Difficulty', type: 'select', required: false, protected: false, options: ['Trivial', 'Standard', 'Hard', 'Boss'], config: {} },
    { id: 'xpReward', name: 'XP reward', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'gemReward', name: 'Gem reward', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'metricId', name: 'Metric contribution', type: 'metric_reference', required: false, protected: false, options: [], config: {} },
    { id: 'metricIds', name: 'HUD output metrics', type: 'relation', relationDatabaseId: 'db_metrics', required: false, protected: false, options: [], config: { multiple: true } },
    { id: 'energyMode', name: 'Energy accounting', type: 'select', required: false, protected: false, options: ['primary', 'evidence_only', 'independent'], config: {} },
    { id: 'energyCostPerHour', name: 'Energy cost / hour', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'intensityZone', name: 'Intensity zone', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'completionEvidence', name: 'Completion evidence', type: 'text', required: false, protected: false, options: [], config: {} }
  ], 4),
  database('db_habits', 'Habits', 'habits', [
    ...common,
    { id: 'valueType', name: 'Value type', type: 'select', required: true, protected: false, options: ['boolean', 'count', 'duration', 'quantity', 'range'], config: {} },
    { id: 'scheduleType', name: 'Schedule', type: 'select', required: true, protected: false, options: ['daily', 'weekdays', 'weekly_quota', 'interval', 'custom'], config: {} },
    { id: 'minimum', name: 'Minimum', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'target', name: 'Target', type: 'number', required: false, protected: false, options: [], config: {} },
    { id: 'metricId', name: 'Metric', type: 'metric_reference', required: false, protected: false, options: [], config: {} },
    { id: 'goalId', name: 'Goal', type: 'relation', relationDatabaseId: 'db_goals', required: false, protected: false, options: [], config: { multiple: false } },
    { id: 'inputGoalIds', name: 'Input goals', type: 'relation', relationDatabaseId: 'db_input_goals', required: false, protected: false, options: [], config: { multiple: true, reciprocal: true, reciprocalPropertyId: 'habitIds' } },
    { id: 'contributesToFloor', name: 'Feeds floor', type: 'boolean', required: false, protected: false, options: [], config: {} }
    ,{ id: 'energyEffect', name: 'Energy effect', type: 'select', required: false, protected: false, options: ['neutral', 'drain', 'recovery'], config: {} }
    ,{ id: 'energyPoints', name: 'Energy points / completion', type: 'number', required: false, protected: false, options: [], config: {} }
  ], 5),
  database('db_beliefs', 'Beliefs', 'beliefs', [
    ...common,
    { id: 'currentBelief', name: 'Current belief', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'alignedBelief', name: 'Aligned belief', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'confidence', name: 'Confidence', type: 'progress', required: false, protected: false, options: [], config: {} }
  ], 5),
  database('db_experiments', 'Experiments', 'experiments', [
    ...common,
    { id: 'beliefId', name: 'Belief', type: 'relation', relationDatabaseId: 'db_beliefs', required: true, protected: false, options: [], config: {} },
    { id: 'prediction', name: 'Prediction', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'successCondition', name: 'Success condition', type: 'text', required: true, protected: false, options: [], config: {} },
    { id: 'evidence', name: 'Evidence', type: 'rich_text', required: false, protected: false, options: [], config: {} }
  ], 6)
]

const views: SavedView[] = [
  { id: 'view_projects_board', workspaceId, databaseId: 'db_projects', name: 'Project board', type: 'board', filters: [], sorts: [], groupBy: 'status', visibleProperties: ['outcome', 'priority', 'progress'], config: {}, sortOrder: 1 },
  { id: 'view_tasks_table', workspaceId, databaseId: 'db_tasks', name: 'Task table', type: 'table', filters: [], sorts: [{ property: 'scheduledStart', direction: 'asc' }], visibleProperties: ['projectId', 'status', 'scheduledStart', 'estimateMinutes', 'keyAction'], config: {}, sortOrder: 1 },
  { id: 'view_tasks_calendar', workspaceId, databaseId: 'db_tasks', name: 'Task calendar', type: 'calendar', filters: [], sorts: [], visibleProperties: ['projectId', 'status'], config: { dateProperty: 'scheduledStart' }, sortOrder: 2 },
  { id: 'view_habits_grid', workspaceId, databaseId: 'db_habits', name: 'Habit grid', type: 'habit_grid', filters: [], sorts: [], visibleProperties: ['target', 'metricId'], config: {}, sortOrder: 1 }
]

const dashboard: Dashboard = {
  id: 'dashboard_today',
  workspaceId,
  name: 'Today',
  isDefault: true,
  widgets: [
    { id: 'widget_oscillation', dashboardId: 'dashboard_today', type: 'oscillation', title: '90-day Oscillation Map', x: 0, y: 0, w: 8, h: 5, config: { rangeDays: 90 } },
    { id: 'widget_floor', dashboardId: 'dashboard_today', type: 'floor', title: 'Current Floor', x: 8, y: 0, w: 4, h: 2, config: {} },
    { id: 'widget_tasks', dashboardId: 'dashboard_today', type: 'task_list', title: 'Key Actions', x: 8, y: 2, w: 4, h: 3, config: { keyActionsOnly: true } },
    { id: 'widget_habits', dashboardId: 'dashboard_today', type: 'habit_grid', title: 'Daily Habits', x: 0, y: 5, w: 6, h: 3, config: {} },
    { id: 'widget_goals', dashboardId: 'dashboard_today', type: 'goal_progress', title: 'Active Goal', x: 6, y: 5, w: 6, h: 3, config: {} }
  ]
}

const generalTemplate: WorkspaceTemplate = {
    id: 'template_general',
    name: 'General Self-Transcendence',
    description: 'Goal, project, task, habit, belief, floor, and review system derived from the doctrine.',
    workspace: { id: workspaceId, name: 'My Transcendence OS', templateId: 'template_general', setupComplete: false, version: 2 },
    databases,
    views,
    dashboards: [dashboard],
    records: [
      {
        databaseId: 'db_goals',
        record: {
          id: 'goal_primary',
          title: 'Define your first measurable goal',
          status: 'Active',
          baseline: 0,
          target: 1,
          completionCriteria: 'Replace this with observable evidence that the goal is achieved.',
          whyChain: ''
        }
      },
      {
        databaseId: 'db_projects',
        record: {
          id: 'project_primary',
          title: 'Build the system that produces the goal',
          goalId: 'goal_primary',
          outcome: 'Define one measurable weekly outcome.',
          priority: 'Primary',
          status: 'Active',
          progress: 0
        }
      },
      {
        databaseId: 'db_tasks',
        record: {
          id: 'task_first_action',
          title: 'Define and schedule the first key action',
          projectId: 'project_primary',
          successCondition: 'The next physical action is scheduled on the calendar.',
          estimateMinutes: 30,
          taskType: 'Deep Work',
          keyAction: true,
          status: 'Ready'
        }
      }
    ]
}

export const workspaceTemplates: WorkspaceTemplate[] = [
  generalTemplate,
  ...([
    ['template_business', 'Business', 'Build a repeatable output and revenue floor.'],
    ['template_study', 'Study', 'Convert study time into retained knowledge and completed work.'],
    ['template_fitness', 'Fitness', 'Raise training consistency while protecting recovery.'],
    ['template_creative', 'Creative', 'Turn ideas into a reliable shipping cadence.'],
    ['template_ai_ofm', 'AI OFM', 'Preset for content, outreach, conversion, and delivery output.']
  ] as const).map(([id, name, description]) => ({
    id,
    name,
    description,
    workspace: { ...generalTemplate.workspace, templateId: id, name: `${name} Transcendence OS` },
    databases,
    views,
    dashboards: [dashboard],
    records: generalTemplate.records
  }))
]

export function getWorkspaceTemplate(id: string): WorkspaceTemplate {
  return workspaceTemplates.find((template) => template.id === id) ?? workspaceTemplates[0]!
}

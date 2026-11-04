import type { PresetPack } from './contracts.js'

export const defaultPreset: PresetPack = {
  schemaVersion: 1,
  id: 'preset_ai_ofm_operator',
  name: 'AI OFM Operator',
  description: 'A configurable content-to-subs-to-sales operating preset.',
  domains: [
    { id: 'business', name: 'Business', description: 'Output and sales engine', color: '#60a5fa', icon: 'briefcase', sortOrder: 1, active: true },
    { id: 'discipline', name: 'Discipline', description: 'Execution consistency', color: '#fbbf24', icon: 'shield', sortOrder: 2, active: true },
    { id: 'body', name: 'Body', description: 'Energy and physical capacity', color: '#34d399', icon: 'activity', sortOrder: 3, active: true },
    { id: 'money', name: 'Money', description: 'Cash, profit, and runway', color: '#a78bfa', icon: 'banknote', sortOrder: 4, active: true },
    { id: 'lifestyle', name: 'Lifestyle', description: 'Sleep and environment', color: '#f472b6', icon: 'moon', sortOrder: 5, active: true }
  ],
  metrics: [
    { id: 'revenue', domainId: 'business', name: 'Revenue', description: '', unit: 'USD', valueType: 'currency', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'profit', domainId: 'money', name: 'Profit', description: '', unit: 'USD', valueType: 'currency', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'new_subs', domainId: 'business', name: 'New subs', description: '', unit: 'subs', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'reels_posted', domainId: 'business', name: 'Reels posted', description: '', unit: 'reels', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: true, energyMode: 'evidence_only', energyCostPerUnit: 0, active: true },
    { id: 'trial_reels_posted', domainId: 'business', name: 'Trial reels posted', description: '', unit: 'reels', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'stories_posted', domainId: 'business', name: 'Stories posted', description: '', unit: 'stories', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'chats_checked', domainId: 'business', name: 'Chats checked', description: '', unit: 'yes/no', valueType: 'boolean', direction: 'higher_better', aggregation: 'percent_true', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'winner_review_done', domainId: 'business', name: 'Winner review done', description: '', unit: 'yes/no', valueType: 'boolean', direction: 'higher_better', aggregation: 'percent_true', inputFrequency: 'daily', requiredForDayClose: true, active: true },
    { id: 'focused_work_minutes', domainId: 'discipline', name: 'Focused work', description: '', unit: 'minutes', valueType: 'duration_minutes', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, energyMode: 'primary', energyCostPerUnit: 0.2, intensityZone: 4, active: true },
    { id: 'attack_blocks_completed', domainId: 'discipline', name: 'Attack blocks', description: '', unit: 'blocks', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'sleep_hours', domainId: 'body', name: 'Sleep', description: '', unit: 'hours', valueType: 'number', direction: 'target_range', aggregation: 'average', inputFrequency: 'daily', requiredForDayClose: true, targetMin: 7, targetMax: 9, active: true },
    { id: 'stress_score', domainId: 'body', name: 'Stress', description: '', unit: '/10', valueType: 'number', direction: 'lower_better', aggregation: 'average', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'workout_done', domainId: 'body', name: 'Workout done', description: '', unit: 'yes/no', valueType: 'boolean', direction: 'higher_better', aggregation: 'percent_true', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'cash_on_hand', domainId: 'money', name: 'Cash on hand', description: '', unit: 'USD', valueType: 'currency', direction: 'higher_better', aggregation: 'last', inputFrequency: 'weekly', requiredForDayClose: false, active: true },
    { id: 'sleep_protected', domainId: 'lifestyle', name: 'Sleep protected', description: '', unit: 'yes/no', valueType: 'boolean', direction: 'higher_better', aggregation: 'percent_true', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'strategy_switch_attempts', domainId: 'discipline', name: 'Strategy switch attempts', description: '', unit: 'attempts', valueType: 'number', direction: 'lower_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, active: true },
    { id: 'body_weight_kg', domainId: 'body', name: 'Weight', description: 'Daily body weight used by the deficit calculator.', unit: 'kg', valueType: 'number', direction: 'target_range', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'body_fat_percent', domainId: 'body', name: 'Body fat', description: 'Daily body-fat percentage for body-composition tracking.', unit: '%', valueType: 'percent', direction: 'target_range', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'shoulder_width_cm', domainId: 'body', name: 'Shoulder width', description: 'Straight-line shoulder width measured in centimeters for V-taper tracking.', unit: 'cm', valueType: 'number', direction: 'higher_better', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'waist_circumference_cm', domainId: 'body', name: 'Waist', description: 'Waist circumference measured in centimeters.', unit: 'cm', valueType: 'number', direction: 'target_range', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'shoulder_width_to_waist_ratio', domainId: 'body', name: 'V-taper ratio', description: 'Calculated automatically as shoulder width divided by waist measurement.', unit: 'ratio', valueType: 'number', direction: 'higher_better', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'fitness_steps', domainId: 'body', name: 'Steps', description: 'Daily steps. Fitness formula defaults NEAT to steps * 0.05 + 200.', unit: 'steps', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'calories_intake', domainId: 'body', name: 'Calories eaten', description: 'Food calories consumed today. Can be logged manually or estimated by AI.', unit: 'kcal', valueType: 'number', direction: 'target_range', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'calories_burned', domainId: 'body', name: 'Calories burned', description: 'Workout or activity calories burned outside the NEAT step estimate.', unit: 'kcal', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'protein_grams', domainId: 'body', name: 'Protein', description: 'Estimated or manually tracked daily protein.', unit: 'g', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'fitness_bmr', domainId: 'body', name: 'BMR', description: 'Derived from weight, height, age, and sex.', unit: 'kcal', valueType: 'number', direction: 'target_range', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'fitness_neat', domainId: 'body', name: 'NEAT', description: 'Derived from steps using the Fitness DB constants.', unit: 'kcal', valueType: 'number', direction: 'higher_better', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true },
    { id: 'calorie_deficit', domainId: 'body', name: 'Calorie deficit', description: 'BMR + NEAT + burned + thermic food estimate - calories eaten.', unit: 'kcal', valueType: 'number', direction: 'target_range', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, showInDailyScorecard: false, active: true }
  ],
  floors: [
    { id: 'floor_reels', metricId: 'reels_posted', name: 'Daily reels floor', cadence: 'daily', showOnDashboard: true, currentFloorMethod: 'percentile', percentile: 25, sampleWindowDays: 14, desiredFloor: 6, complianceOperator: '>=', ceilingMethod: 'percentile', ceilingPercentile: 90, flipRule: 'days_out_of_window', flipConsecutiveDays: 7, flipDaysRequired: 12, flipWindowDays: 14, minimumCoverage: 0.8, active: true },
    { id: 'floor_trial_reels', metricId: 'trial_reels_posted', name: 'Trial reels floor', cadence: 'daily', showOnDashboard: true, currentFloorMethod: 'percentile', percentile: 25, sampleWindowDays: 14, desiredFloor: 6, complianceOperator: '>=', ceilingMethod: 'percentile', ceilingPercentile: 90, flipRule: 'days_out_of_window', flipConsecutiveDays: 7, flipDaysRequired: 12, flipWindowDays: 14, minimumCoverage: 0.8, active: true },
    { id: 'floor_stories', metricId: 'stories_posted', name: 'Stories floor', cadence: 'daily', showOnDashboard: true, currentFloorMethod: 'percentile', percentile: 25, sampleWindowDays: 14, desiredFloor: 3, complianceOperator: '>=', ceilingMethod: 'percentile', ceilingPercentile: 90, flipRule: 'days_out_of_window', flipConsecutiveDays: 7, flipDaysRequired: 12, flipWindowDays: 14, minimumCoverage: 0.8, active: true },
    { id: 'floor_focus', metricId: 'focused_work_minutes', name: 'Focused work floor', cadence: 'daily', showOnDashboard: true, currentFloorMethod: 'rolling_average', percentile: 25, sampleWindowDays: 7, desiredFloor: 257, complianceOperator: '>=', ceilingMethod: 'max', ceilingPercentile: 90, flipRule: 'weekly_average', flipConsecutiveDays: 7, flipDaysRequired: 6, flipWindowDays: 7, minimumCoverage: 0.7, active: true },
    { id: 'floor_sleep', metricId: 'sleep_hours', name: 'Sleep floor', cadence: 'daily', showOnDashboard: true, currentFloorMethod: 'percentile', percentile: 25, sampleWindowDays: 7, desiredFloor: 7, desiredMax: 9, complianceOperator: 'between', ceilingMethod: 'percentile', ceilingPercentile: 90, flipRule: 'days_out_of_window', flipConsecutiveDays: 5, flipDaysRequired: 6, flipWindowDays: 7, minimumCoverage: 0.8, active: true }
  ],
  levels: [
    { id: 'level_0', levelNumber: 0, title: 'Unmapped', description: 'Collecting baseline evidence.', requiredConditions: [], unlocks: ['baseline'], active: true },
    { id: 'level_1', levelNumber: 1, title: 'Floor Keeper', description: 'Maintains the basic operating floor.', requiredConditions: [{ metricId: 'focused_work_minutes', operator: '>=', value: 1200, windowDays: 7, aggregation: 'sum' }], unlocks: ['attack missions'], active: true },
    { id: 'level_2', levelNumber: 2, title: 'Consistent Operator', description: 'Ships consistently across the week.', requiredConditions: [{ metricId: 'reels_posted', operator: '>=', value: 28, windowDays: 7, aggregation: 'sum' }, { metricId: 'sleep_hours', operator: '>=', value: 6.5, windowDays: 7, aggregation: 'average' }], unlocks: ['hard missions'], active: true },
    { id: 'level_3', levelNumber: 3, title: 'Floor Flipper', description: 'Produces at the next floor with recovery intact.', requiredConditions: [{ metricId: 'focused_work_minutes', operator: '>=', value: 1800, windowDays: 7, aggregation: 'sum' }, { metricId: 'reels_posted', operator: '>=', value: 42, windowDays: 7, aggregation: 'sum' }], unlocks: ['boss missions'], active: true }
  ],
  identityVotes: [
    { id: 'vote_ship', domainId: 'business', title: 'I shipped before optimizing', category: 'acquisition', linkedMetricId: 'reels_posted', evidenceType: 'metric', evidenceSourceId: 'reels_posted', metricIds: ['reels_posted'], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: [], evidenceRules: {}, required: true, weight: 3, active: true },
    { id: 'vote_attack', domainId: 'discipline', title: 'I completed the required attack block', category: 'keystone', evidenceType: 'workflow', evidenceSourceId: 'attack', metricIds: [], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: ['attack'], evidenceRules: {}, required: true, weight: 3, active: true },
    { id: 'vote_sleep', domainId: 'body', title: 'I protected recovery', category: 'body', linkedMetricId: 'sleep_hours', evidenceType: 'metric', evidenceSourceId: 'sleep_hours', metricIds: ['sleep_hours'], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: [], evidenceRules: {}, required: false, weight: 2, active: true },
    { id: 'vote_metrics', domainId: 'discipline', title: 'I faced the numbers', category: 'keystone', evidenceType: 'workflow', evidenceSourceId: 'metrics', metricIds: [], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: ['metrics'], evidenceRules: {}, required: true, weight: 2, active: true }
  ],
  missions: [
    { id: 'mission_content_floor', name: 'Content Floor Upgrade', domainId: 'business', triggerMetricId: 'reels_posted', triggerCondition: 'below desired floor', difficulty: 'hard', description: 'Schedule and ship the next content batch.', successCondition: 'The scheduled content block produces the configured floor.', estimatedMinutes: 120, active: true },
    { id: 'mission_focus_floor', name: 'Focused Work Upgrade', domainId: 'discipline', triggerMetricId: 'focused_work_minutes', triggerCondition: 'below desired floor', difficulty: 'medium', description: 'Add a protected focus block.', successCondition: 'Complete the scheduled focus block without blocked-site navigation.', estimatedMinutes: 90, active: true },
    { id: 'mission_sleep_floor', name: 'Recovery Floor Upgrade', domainId: 'body', triggerMetricId: 'sleep_hours', triggerCondition: 'below desired floor', difficulty: 'easy', description: 'Protect a realistic sleep window.', successCondition: 'Meet the configured sleep range.', estimatedMinutes: 30, active: true }
  ],
  standards: [
    { id: 'standard_ship_first', domainId: 'business', title: 'Ship before systems', minimumBehavior: 'Complete the daily content floor before optional coding.', breachCondition: 'Building systems while required output is unshipped.', breachPenalty: 'Log drift and return to the next shipping action.', active: true },
    { id: 'standard_strategy', domainId: 'discipline', title: 'Weekly strategy gate', minimumBehavior: 'Keep the active strategy unchanged until Weekly Floor Review.', breachCondition: 'Attempting a strategy switch outside weekly review.', breachPenalty: 'Quarantine the idea and log drift.', active: true },
    { id: 'standard_recovery', domainId: 'body', title: 'Recovery protects output', minimumBehavior: 'Follow the active recovery prescription.', breachCondition: 'Ignoring floor-only or full-recovery status.', breachPenalty: 'Reduce attack difficulty and record the override reason.', active: true }
  ],
  protocols: [
    { id: 'protocol_resistance', name: 'Resistance to Action', triggerTypes: ['fear', 'doubt', 'anxiety', 'procrastination', 'pain_avoidance'], steps: ['Write the exact thought.', 'Name the resistance type.', 'Reduce the task to a safe five-minute action.'], terminalAction: 'Start the five-minute action now.', active: true },
    { id: 'protocol_strategy_switch', name: 'Strategy Quarantine', triggerTypes: ['strategy_switch'], steps: ['Capture the idea.', 'Record the claimed upside.', 'Return to today’s scheduled mission.'], terminalAction: 'Review the idea during Weekly Floor Review.', active: true },
    { id: 'protocol_recovery', name: 'Recovery Safety', triggerTypes: ['recovery_debt'], steps: ['Check sleep, stress, and workload evidence.', 'Apply the prescribed intensity.', 'Keep the basic health and measurement floor.'], terminalAction: 'Execute the recovery-compatible next action.', active: true }
  ],
  rules: [
    { id: 'rule_strategy_drift', name: 'Strategy-switch drift', category: 'drift', condition: { kind: 'metric', metricId: 'strategy_switch_attempts', aggregation: 'sum', windowDays: 1, operator: '>', value: 0, missing: 'ignore' }, actionType: 'log_drift', actionConfig: { severity: 'high', type: 'strategy_switch' }, priority: 90, cooldownMinutes: 60, active: true },
    { id: 'rule_sleep_recovery', name: 'Low-sleep recovery', category: 'recovery', condition: { kind: 'metric', metricId: 'sleep_hours', aggregation: 'average', windowDays: 2, operator: '<', value: 6, missing: 'fail' }, actionType: 'recovery_mode', actionConfig: { prescription: 'floor_only' }, priority: 100, cooldownMinutes: 720, active: true },
    { id: 'rule_ship_reward', name: 'Shipping reward', category: 'reward', condition: { kind: 'metric', metricId: 'reels_posted', aggregation: 'sum', windowDays: 1, operator: '>=', value: 6, missing: 'fail' }, actionType: 'award_xp', actionConfig: { xp: 25 }, priority: 20, cooldownMinutes: 1440, active: true }
  ],
  browserRules: [
    ...['example.com', 'chatgpt.com', 'claude.ai', 'github.com'].map((pattern, index) => ({ id: `browser_allow_${index}`, pattern, behavior: 'allow' as const, mode: 'attack' as const, active: true })),
    ...['instagram.com', 'tiktok.com', 'youtube.com', 'reddit.com', 'x.com', 'twitter.com', 'web.telegram.org', 'facebook.com'].map((pattern, index) => ({ id: `browser_block_${index}`, pattern, behavior: 'block' as const, mode: 'attack' as const, active: true }))
  ],
  dashboardWidgets: [
    { id: 'widget_level', title: 'Current Level', type: 'level_card', config: {}, sortOrder: 1, active: true },
    { id: 'widget_floor_completion', title: 'Floor Completion', type: 'floor_card', floorId: 'floor_reels', config: {}, sortOrder: 2, active: true },
    { id: 'widget_attack_completion', title: 'Attack Completion', type: 'next_action', config: {}, sortOrder: 3, active: true },
    { id: 'widget_recovery', title: 'Recovery Debt', type: 'recovery', config: {}, sortOrder: 4, active: true },
    { id: 'widget_daily_score', title: 'Daily Score', type: 'metric_card', metricId: 'focused_work_minutes', config: {}, sortOrder: 5, active: true },
    { id: 'widget_floor_strip', title: 'Floor Mapper Current State', type: 'floor_strip', config: { limit: 6 }, sortOrder: 6, active: true },
    { id: 'widget_robot_mode', title: "Today's Robot Mode", type: 'robot_mode', config: {}, sortOrder: 7, active: true },
    { id: 'widget_calendar', title: "Today's Calendar", type: 'calendar', config: { limit: 8 }, sortOrder: 8, active: true },
    { id: 'widget_scorecard', title: 'Daily Scorecard', type: 'scorecard', config: { limit: 8 }, sortOrder: 9, active: true },
    { id: 'widget_identity', title: 'Identity Votes', type: 'identity_votes', config: {}, sortOrder: 10, active: true },
    { id: 'widget_resistance', title: 'Resistance Log', type: 'resistance', config: { limit: 5 }, sortOrder: 11, active: true },
    { id: 'widget_missions', title: 'Active Missions', type: 'mission', config: { limit: 5 }, sortOrder: 12, active: true },
    { id: 'widget_weekly', title: 'Weekly Floor Review', type: 'weekly_review', config: {}, sortOrder: 13, active: true },
    { id: 'widget_rules', title: 'System Rules', type: 'system_rules', config: {}, sortOrder: 14, active: true }
  ]
}

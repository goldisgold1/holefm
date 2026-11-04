import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import {
  Archive,
  BarChart3,
  BedDouble,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Clock3,
  CloudOff,
  Coins,
  Dumbbell,
  Edit3,
  Fingerprint,
  Flame,
  FolderKanban,
  Sunrise,
  Gauge,
  Gift,
  GripVertical,
  HeartPulse,
  Link2,
  Layers3,
  ListChecks,
  LockKeyhole,
  LogOut,
  Menu as MenuIcon,
  Map as MapIcon,
  Maximize2,
  Minimize2,
  Minus,
  Music2,
  Pause,
  Pin,
  PinOff,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  SkipBack,
  SkipForward,
  Sparkles,
  SlidersHorizontal,
  Square,
  Swords,
  Target,
  TriangleAlert,
  Trash2,
  Upload,
  Volume2,
  X
} from 'lucide-react'
import type { AccountingDashboard, AccountingMotivationSummary, EntityRecord, FocusCompletionResult, FocusStartOptions, HudCalendarEvent, HudKpi, HudPenaltySummary, HudProgressionSummary, HudRewardRate, HudSnapshot, RewardCatalogItem, SoundtrackState, TimeTrackingDashboard, TimeTrackingSettings } from '@shared/contracts'
import { groupHudKpisByInputGoal, hudDateKey, type HudKpiGoalGroup } from '@shared/hud'
import { companyAssignees } from '@shared/company'
import { matchesCalendarEventLink, timedCompanyEventReplacements } from '@shared/company-calendar-replacements'
import { dateValueKey, localDateKey } from '@shared/dates'
import { hudAgendaWindow } from '@shared/hud-day-window'
import { calculateOutcomeMetricProgress } from '@shared/outcome-metric'
import { goalOverlaps, planningYearForDate, planningYearStartDate, quarterInPlanningYear } from '@shared/planning-period'
import { projectStage } from '@shared/project-workflow'
import { rewardFinancialLockState } from '@shared/reward-financial-lock'
import { RESISTANCE_TYPES, resistanceTypeLabel, type ResistanceType } from '@shared/resistance'
import { resolveScheme, useUiStore, type GodModeTheme } from '../store'
import { hideHudSurface, openHudWarMap } from '@shared/hud-window-actions'
import './hud.css'
import { playRewardEarnedSound } from '../lib/reward-sound'
import { MorningRoutine } from '../components/MorningRoutine'
import { HudKpiOverview } from '../components/HudKpiOverview'
import { BusinessOneThing } from '../components/BusinessPanel'
import { ConquerHudPanel } from '../components/ConquerHudPanel'
import { holefmShell } from '../platform/web-transport'
import { CurrentWeekTasks } from '../components/CurrentWeekTasks'
import { planningOrder } from '@shared/planning-order'
import { AreaMasteryCards, AreaMasteryStrip } from '../components/AreaMasteryStrip'
import { ProjectQuickList, usePlanningSnapshot } from './TasksProjectsPage'
import { TimerProjectsPanel } from '../components/TimerProjectsPanel'

type HudTab = 'overview' | 'tracker' | 'accounting' | 'areas' | 'rewards' | 'settings'
type ResistancePrompt = { resistanceId: string; focusSessionId: string; expiresAt: number; twoMinuteAction: string }
type CalendarReminder = { key: string; current: HudCalendarEvent; next?: HudCalendarEvent; queued: boolean }
type HudProgressionEvent = NonNullable<HudProgressionSummary['lastEvent']>
type HudCalendarTaskPriority = 'mit' | 'secondary' | 'delegate'
type HudCalendarTask = HudCalendarEvent & { priority: HudCalendarTaskPriority; done: boolean; plannerTaskId?: string; dueOnly?: boolean }
type HudSleepDraft = { date: string; bedtime: string; wakeTime: string; awakeHours: string; sleepScore: string; remHours: string; deepHours: string; awakenings: string }

const HUD_INPUT_GOAL_LIMIT = 5
const HUD_WINDOW_SCALE_MIN = 0.85
const HUD_WINDOW_SCALE_MAX = 1.35
const HUD_FONT_SCALE_MIN = 0.8
const HUD_FONT_SCALE_MAX = 1.4
const HUD_SCALE_STEP = 0.05
const HUD_PROGRESSION_RAIL_HEIGHT = 24
const RESISTANCE_PROMPT_DURATION_MS = 30_000
const METRIC_RESISTANCE_PROMPT_DURATION_MS = 3 * 60_000
const HUD_HIDDEN_CALENDAR_TASKS_KEY = 'transcendence-hud-hidden-calendar-tasks-v1'
const HUD_CALENDAR_TASK_ORDER_KEY = 'transcendence-hud-calendar-task-order-v1'
const HUD_TIMER_NOTES_KEY = 'transcendence-hud-timer-notes-v1'
const FITNESS_TRACKER_METRIC_IDS = [
  'body_weight_kg',
  'body_fat_percent',
  'shoulder_width_cm',
  'waist_circumference_cm',
  'fitness_steps',
  'calories_intake',
  'calories_burned',
  'protein_grams'
] as const
const BUILT_IN_FITNESS_METRIC_IDS = new Set<string>([...FITNESS_TRACKER_METRIC_IDS, 'shoulder_width_to_waist_ratio', 'shoulder_to_waist_ratio', 'waist_to_height_ratio', 'workout_done'])

function clampPercent(value: number | null | undefined): number {
  return Math.max(0, Math.min(100, Number(value) || 0))
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.max(minimum, Math.min(maximum, value))
}

function hudProgression(snapshot: HudSnapshot | undefined): HudProgressionSummary | undefined {
  return snapshot?.progression
}

function progressionFeedbackLabel(event: HudProgressionEvent): string {
  const xp = event.xp === 0 ? '' : `${event.xp > 0 ? '+' : ''}${event.xp} XP`
  const coins = event.coins === 0 ? '' : `${event.coins > 0 ? '+' : ''}${event.coins} coins`
  const value = [xp, coins].filter(Boolean).join(' · ')
  if (event.source === 'resistance') return `RESISTANCE DEFEATED${value ? ` · ${value}` : ''}`
  if (event.kind === 'level_up') return `LEVEL UP${value ? ` · ${value}` : ''}`
  if (event.kind === 'penalty') return `PENALTY${value ? ` · ${value}` : ''}`
  return value || 'PROGRESS SAVED'
}

function HudProgressionRail({ progression, penalty, feedback, statusMessage, targetReward, financials, showHealth }: { progression: HudProgressionSummary; penalty: HudPenaltySummary; feedback?: HudProgressionEvent; statusMessage?: string; targetReward?: RewardCatalogItem; financials?: AccountingMotivationSummary; showHealth: boolean }) {
  const requiredXp = Math.max(1, Number(progression.requiredXp) || 1)
  const currentXp = clamp(Number(progression.currentLevelXp) || 0, 0, requiredXp)
  const progress = clamp((currentXp / requiredXp) * 100, 0, 100)
  const gainedProgress = feedback && feedback.xp > 0 ? Math.min(progress, (feedback.xp / requiredXp) * 100) : 0
  const gainedFrom = Math.max(0, progress - gainedProgress)
  const xpRemaining = Math.max(0, Number(progression.xpRemaining) || 0)
  const level = Math.max(1, Math.floor(Number(progression.level) || 1))
  const maxHealth = Math.max(1, Math.round(Number(penalty.character.maxHealth) || 100))
  const health = clamp(Math.round(Number(progression.health) || 0), 0, maxHealth)
  const healthProgress = clamp((health / maxHealth) * 100, 0, 100)
  const multiplier = Math.max(0, Number(progression.earningMultiplier) || 0)
  const debuffed = health < maxHealth || multiplier < 1
  const rewardLevel = Math.max(0, Math.floor(Number(targetReward?.requiredLevel) || 0))
  const rewardXpGap = rewardLevel > level
    ? Math.max(0, requiredXp - currentXp) + Math.max(0, rewardLevel - level - 1) * requiredXp
    : 0
  const rewardCoinGap = targetReward ? Math.max(0, targetReward.costCoins - progression.coins) : 0
  const rewardGoalReady = !targetReward?.goalRequirement || targetReward.goalRequirement.completed
  const rewardAreaReady = !targetReward?.areaRequirement || targetReward.areaRequirement.completed
  const rewardFinancial = targetReward ? rewardFinancialLockState(targetReward, financials) : undefined
  const rewardFinancialReady = rewardFinancial?.ready ?? true
  const rewardMarketReady = !targetReward || progression.rewardMarket.unlimited || targetReward.costCoins <= progression.rewardMarket.remainingThisMonth
  const rewardReady = Boolean(targetReward && rewardXpGap === 0 && rewardCoinGap === 0 && rewardGoalReady && rewardAreaReady && rewardFinancialReady && rewardMarketReady)
  const rewardRequirements = targetReward ? [
    ...(rewardLevel > 0 ? [{
      label: rewardXpGap > 0 ? `Reach Level ${rewardLevel} · ${rewardXpGap} XP left` : `Level ${rewardLevel} reached`,
      completed: rewardXpGap === 0,
      progress: clamp(level / rewardLevel, 0, 1)
    }] : []),
    ...(targetReward.costCoins > 0 ? [{
      label: rewardCoinGap > 0 ? `Earn ${rewardCoinGap} more coins` : `${targetReward.costCoins} coins earned`,
      completed: rewardCoinGap === 0,
      progress: clamp(progression.coins / targetReward.costCoins, 0, 1)
    }] : []),
    ...(targetReward.goalRequirement ? [{
      label: targetReward.goalRequirement.completed ? `${targetReward.goalRequirement.title} finished` : `Finish ${targetReward.goalRequirement.title}`,
      completed: targetReward.goalRequirement.completed,
      progress: targetReward.goalRequirement.completed ? 1 : 0
    }] : []),
    ...(targetReward.areaRequirement ? [{
      label: targetReward.areaRequirement.completed
        ? `${targetReward.areaRequirement.title} Level ${targetReward.areaRequirement.requiredLevel} reached`
        : `Reach ${targetReward.areaRequirement.title} Level ${targetReward.areaRequirement.requiredLevel}`,
      completed: targetReward.areaRequirement.completed,
      progress: clamp(targetReward.areaRequirement.level / Math.max(1, targetReward.areaRequirement.requiredLevel), 0, 1)
    }] : []),
    ...(rewardFinancial?.checks.map((check) => ({
      label: check.completed
        ? `${check.label} requirement reached`
        : `${compactAccountingMoney(check.gapMinor, rewardFinancial.currency)} ${check.label.toLowerCase()} short`,
      completed: check.completed,
      progress: clamp(check.currentMinor / Math.max(1, check.requiredMinor), 0, 1)
    })) ?? []),
    ...(!progression.rewardMarket.unlimited ? [{
      label: rewardMarketReady ? 'Monthly Reward Market available' : 'Monthly Reward Market limit reached',
      completed: rewardMarketReady,
      progress: rewardMarketReady ? 1 : 0
    }] : [])
  ] : []
  const rewardProgress = targetReward
    ? clamp((rewardRequirements.reduce((sum, requirement) => sum + requirement.progress, 0) / Math.max(1, rewardRequirements.length)) * 100, 0, 100)
    : 0
  const rewardRemaining = rewardRequirements.filter((requirement) => !requirement.completed)
  const rewardGate = rewardReady
    ? 'Ready to claim'
    : rewardRemaining.map((requirement) => requirement.label).join(' + ')
  const hoverCopy = `Level ${level} · ${currentXp}/${requiredXp} XP · ${progression.coins} coins · ${health} health · ${multiplier.toLocaleString(undefined, { maximumFractionDigits: 2 })}× earnings${targetReward ? ` · Target: ${targetReward.title} (${rewardGate})` : ''}`
  const latestDamage = penalty.character.recentHealthDamage[0]
  const healthCause = penalty.goals.pendingHealthDamage > 0
    ? `Risk −${penalty.goals.pendingHealthDamage} HP · ${penalty.goals.stalledGoals.map((goal) => goal.title).join(', ')}`
    : health < maxHealth && latestDamage
      ? `Last hit −${latestDamage.amount} HP · ${latestDamage.goalTitles.join(', ') || `failed week ${latestDamage.weekStart}`}`
      : health < maxHealth
        ? 'Health is below maximum'
        : 'Stable'

  return <div
    className={`hud-progression-rail${debuffed ? ' is-debuffed' : ''}${feedback?.kind === 'level_up' ? ' is-level-up' : ''}`}
    aria-label={hoverCopy}
    tabIndex={0}
    title={hoverCopy}
  >
    <div className="hud-progression-main" role="progressbar" aria-label={`Level ${level} XP`} aria-valuemin={0} aria-valuemax={requiredXp} aria-valuenow={currentXp}>
      <strong className="hud-progression-level">LV {level}</strong>
      <span className="hud-progression-track" aria-hidden="true"><i style={{ width: `${progress}%` }} />{gainedProgress > 0 && <b key={feedback?.id} className="hud-progression-gain" style={{ left: `${gainedFrom}%`, width: `${gainedProgress}%` }} />}</span>
      <span className="hud-progression-xp">{xpRemaining} XP</span>
      {targetReward && <span
        className={`hud-progression-reward${rewardReady ? ' is-ready' : ''}`}
        aria-label={`${targetReward.title}: ${rewardReady ? 'ready to claim' : `${Math.round(rewardProgress)} percent complete. ${rewardGate}`}`}
        tabIndex={0}
      >
        <b>Reward</b>
        <span className="hud-progression-reward-target">
          <span className="hud-progression-reward-name">{targetReward.title}</span>
          <span className="hud-progression-reward-track" aria-hidden="true"><i style={{ width: `${rewardProgress}%` }} /></span>
        </span>
        <small>{rewardReady ? 'Ready' : `${Math.round(rewardProgress)}%`}</small>
        <span className="hud-progression-reward-tooltip" role="tooltip">
          <strong>{targetReward.title}</strong>
          {rewardReady
            ? <span><Check size={8} /> Ready to claim</span>
            : rewardRemaining.map((requirement) => <span key={requirement.label}><Circle size={7} /> {requirement.label}</span>)}
        </span>
      </span>}
      {multiplier < 1 && <span className="hud-progression-debuff">{multiplier.toLocaleString(undefined, { maximumFractionDigits: 2 })}×</span>}
    </div>
    {showHealth && <div className={`hud-health-rail${health < maxHealth ? ' is-damaged' : ''}${penalty.goals.pendingHealthDamage > 0 ? ' is-at-risk' : ''}`} title={healthCause}>
      <strong><HeartPulse size={7} /> HP</strong>
      <span className="hud-health-track" aria-hidden="true"><i style={{ width: `${healthProgress}%` }} /></span>
      <span>{health}/{maxHealth}</span>
      <em>{healthCause}</em>
    </div>}
    {statusMessage
      ? <span className="hud-progression-feedback is-resistance" aria-live="polite"><ShieldAlert size={7} />{statusMessage}</span>
      : feedback && <span className={`hud-progression-feedback is-${feedback.source === 'resistance' ? 'resistance' : feedback.kind}`} aria-live="polite"><Sparkles size={7} />{progressionFeedbackLabel(feedback)}</span>}
    <span className="hud-progression-tooltip" role="tooltip">
      <b>Level {level}</b><span>{currentXp}/{requiredXp} XP</span><span>{progression.coins} coins</span><span>{health}/{maxHealth} health</span><span>{multiplier.toLocaleString(undefined, { maximumFractionDigits: 2 })}× earnings</span><em>{healthCause}</em>{targetReward && <em>{targetReward.title} · {rewardGate}</em>}
    </span>
  </div>
}

function clock(seconds: number): string {
  const value = Math.max(0, Math.floor(seconds))
  const hours = Math.floor(value / 3600)
  const minutes = Math.floor((value % 3600) / 60)
  const rest = value % 60
  return hours
    ? `${hours}:${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
    : `${minutes}:${String(rest).padStart(2, '0')}`
}

function LiveDuration({
  baseSeconds,
  observedAt,
  running,
  countdownSeconds
}: {
  baseSeconds: number
  observedAt: number
  running: boolean
  countdownSeconds?: number
}) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    let timer = 0
    const update = (): void => {
      const current = Date.now()
      setNow(current)
      if (!running) return
      // Align paints to this timer's actual elapsed-second boundary. A plain
      // 1000 ms interval can fire just before a boundary, repeat one value,
      // then appear to jump by two on its following late callback.
      const origin = Number.isFinite(observedAt) ? observedAt : current
      const elapsedInSecond = Math.max(0, current - origin) % 1_000
      const delay = Math.max(40, 1_000 - elapsedInSecond + 12)
      timer = window.setTimeout(update, delay)
    }
    update()
    return () => { if (timer) window.clearTimeout(timer) }
  }, [running, baseSeconds, observedAt])
  const delta = running && Number.isFinite(observedAt)
    ? Math.max(0, Math.floor((now - observedAt) / 1_000))
    : 0
  const elapsed = Math.max(0, Number(baseSeconds) || 0) + delta
  return <>{clock(countdownSeconds == null ? elapsed : Math.max(0, countdownSeconds - elapsed))}</>
}

function durationLabel(minutes: number): string {
  const value = Math.max(0, Math.round(Number(minutes) || 0))
  const hours = Math.floor(value / 60)
  const rest = value % 60
  if (hours && rest) return `${hours}h ${rest}m`
  if (hours) return `${hours}h`
  return `${rest}m`
}

function compactAccountingMoney(minor: number | undefined, currency = 'USD'): string {
  if (minor === undefined) return '—'
  const scale = currency === 'VND' ? 0 : currency === 'USDT' ? 6 : 2
  return new Intl.NumberFormat(currency === 'VND' ? 'vi-VN' : 'en-US', {
    style: 'currency',
    currency: currency === 'USDT' ? 'USD' : currency,
    notation: 'compact',
    maximumFractionDigits: 1
  }).format(minor / 10 ** scale).replace('$', currency === 'USDT' ? 'USDT ' : '$')
}

function hudLocalDateTime(value: string | Date): string {
  const date = value instanceof Date ? value : new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  const two = (part: number): string => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}T${two(date.getHours())}:${two(date.getMinutes())}`
}

function hudSleepDraft(sleep: HudSnapshot['sleep']): HudSleepDraft {
  if (sleep.current) return {
    date: sleep.current.date,
    bedtime: hudLocalDateTime(sleep.current.bedtime),
    wakeTime: hudLocalDateTime(sleep.current.wakeTime),
    awakeHours: String(Number((sleep.current.awakeMinutes / 60).toFixed(2))),
    sleepScore: sleep.current.sleepScore == null ? '' : String(sleep.current.sleepScore),
    remHours: sleep.current.remMinutes == null ? '' : String(Number((sleep.current.remMinutes / 60).toFixed(2))),
    deepHours: sleep.current.deepMinutes == null ? '' : String(Number((sleep.current.deepMinutes / 60).toFixed(2))),
    awakenings: sleep.current.awakenings == null ? '' : String(sleep.current.awakenings)
  }
  const wakeTime = new Date()
  const bedtime = new Date(wakeTime.getTime() - 8 * 60 * 60_000)
  return { date: sleep.date, bedtime: hudLocalDateTime(bedtime), wakeTime: hudLocalDateTime(wakeTime), awakeHours: '0', sleepScore: '', remHours: '', deepHours: '', awakenings: '' }
}

function trackedDurationLabel(seconds: number): string {
  const value = Math.max(0, Math.round(Number(seconds) || 0))
  if (value < 60) return `${value}s`
  return durationLabel(value / 60)
}

function scoreLabel(value: number | null): string {
  return value == null ? '—' : `${Math.round(value)}%`
}

function goalDaysLeftLabel(days: number | undefined): string | undefined {
  if (days === undefined) return undefined
  if (days < 0) return `${Math.abs(days)}d overdue`
  if (days === 0) return 'Due today'
  return `${days}d left`
}

function goalMomentumLabel(goal: HudSnapshot['goals'][number] | undefined): string | undefined {
  if (!goal) return undefined
  if (goal.momentumState === 'complete') return '✓ Breached'
  if (goal.todayProgressDelta > 0.05) return `↑ +${Math.abs(goal.todayProgressDelta).toLocaleString(undefined, { maximumFractionDigits: 1 })}%${goal.celebration ? ` ${goal.celebration}` : ''}`
  if (goal.todayProgressDelta < -0.05) return `↓ -${Math.abs(goal.todayProgressDelta).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`
  if (goal.momentumState === 'near_completion') return 'Almost there'
  if (goal.momentumState === 'neutral') return '0% today'
  return `${goal.momentumWarning ? '⚠ ' : ''}${goal.inactiveDays}d static`
}

function calendarTaskPriority(event: HudCalendarEvent): HudCalendarTaskPriority | undefined {
  // Google Calendar event colors: Tomato (11) / Flamingo (4), Tangerine (6), Banana (5).
  if (event.colorId === '11' || event.colorId === '4') return 'mit'
  if (event.colorId === '6') return 'secondary'
  if (event.colorId === '5') return 'delegate'
  return undefined
}

function calendarTaskKey(event: HudCalendarEvent): string {
  return `${event.calendarId}:${event.id}`
}

function calendarTaskBaseTitle(event: HudCalendarEvent): string {
  return event.title.replace(/\s+\(done\)\s*$/i, '').trim()
}

function loadHiddenCalendarTasks(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(HUD_HIDDEN_CALENDAR_TASKS_KEY) ?? '[]') as unknown
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string').slice(-500) : []
  } catch {
    return []
  }
}

function loadCalendarTaskOrder(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(HUD_CALENDAR_TASK_ORDER_KEY) ?? '[]') as unknown
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string').slice(-500) : []
  } catch {
    return []
  }
}

function loadHudTimerNotes(): string {
  try {
    return String(localStorage.getItem(HUD_TIMER_NOTES_KEY) ?? '').slice(0, 2_000)
  } catch {
    return ''
  }
}

function rewardValueLabel(rate: Pick<HudRewardRate, 'xp' | 'coins'>): string {
  return [`+${Math.max(0, rate.xp)} XP`, `+${Math.max(0, rate.coins)}c`].join(' · ')
}

function rewardShareLabel(rate: Pick<HudRewardRate, 'xp' | 'coins'>, totalShares: number): string {
  const divisor = Math.max(1, totalShares)
  return [`+${Math.round(Math.max(0, rate.xp) / divisor)} XP`, `+${Math.round(Math.max(0, rate.coins) / divisor)}c`].join(' · ')
}

function HudGodModeHorns({ inline = false }: { inline?: boolean }) {
  const horn = (side: 'left' | 'right') => <svg className={`hud-god-horn is-${side}`} viewBox="0 0 24 42" aria-hidden="true">
    <defs>
      <linearGradient id={`hud-horn-outer-${side}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#74132d" /><stop offset=".38" stopColor="#f01458" /><stop offset="1" stopColor="#9f1d3e" />
      </linearGradient>
      <linearGradient id={`hud-horn-mid-${side}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#ff234f" /><stop offset=".48" stopColor="#ff0aa7" /><stop offset="1" stopColor="#d71965" />
      </linearGradient>
      <linearGradient id={`hud-horn-core-${side}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#ff5de1" /><stop offset=".52" stopColor="#ffd6f2" /><stop offset="1" stopColor="#ff61bd" />
      </linearGradient>
    </defs>
    <path className="hud-god-horn-outer" fill={`url(#hud-horn-outer-${side})`} d="M3 41C1.8 35.2 4.1 31.1 8.2 27.1L5.4 27.8C9.2 23.1 11.2 20.2 9.2 15.8L13.3 18C14 13.7 12.1 8.8 8.7 5.5L14.2 8.1C12.5 5 11.4 2.7 10.4.7C19.4 6.5 21.3 14.7 17.9 23L21.2 20.9C20.2 26.5 16.7 29.2 18.1 33.2L21.2 30.8C21 35.7 18.9 39 17.5 41C13.1 37.2 8.1 37.1 3 41Z" />
    <path className="hud-god-horn-flame" fill={`url(#hud-horn-mid-${side})`} d="M6.4 38.4C5.4 33.4 10.8 29.8 10.2 25.1L7.9 27.1C10.1 21.9 14.9 19.6 12.1 13.7C17 17.6 17.2 23.9 14.8 28.3L18 25.9C18 31.8 14 34.2 15 38.2C12.2 35.9 9.1 36 6.4 38.4Z" />
    <path className="hud-god-horn-core" fill={`url(#hud-horn-core-${side})`} d="M9.5 35.5C8.8 31.2 13 28.3 12 22.9C16.2 26 15.3 30.3 13.2 32.5L15.6 31C15.4 34.1 13.9 35.5 13.6 36.6C12.4 35.2 11 34.9 9.5 35.5Z" />
  </svg>
  return <span className={`hud-god-horns${inline ? ' is-inline' : ''}`} role="img" aria-label="God Mode active" title="God Mode active" data-testid="hud-global-god-mode">
    {horn('left')}{horn('right')}
  </span>
}

function HudGodModeCatEars({ inline = false }: { inline?: boolean }) {
  const ear = (side: 'left' | 'right') => <svg className={`hud-god-cat-ear is-${side}`} viewBox="0 0 34 36" aria-hidden="true">
    <defs>
      <linearGradient id={`hud-cat-ear-outer-${side}`} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#201820" /><stop offset=".55" stopColor="#44333f" /><stop offset="1" stopColor="#5f4757" />
      </linearGradient>
      <linearGradient id={`hud-cat-ear-inner-${side}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#fff9ed" /><stop offset=".58" stopColor="#f2dfdc" /><stop offset="1" stopColor="#dcaebb" />
      </linearGradient>
    </defs>
    <path className="hud-god-cat-ear-outer" fill={`url(#hud-cat-ear-outer-${side})`} d="M3 35C4.2 25.1 6.4 13.1 12.6 2.2c7.6 5.2 13.8 16.2 18.6 32.8-8.7-4.2-19.1-4.2-28.2 0Z" />
    <path className="hud-god-cat-ear-inner" fill={`url(#hud-cat-ear-inner-${side})`} d="M8.1 29.7c1.3-7.7 2.9-14.3 5.3-20.2 4.9 5.2 8.8 11.6 11.9 20.1-5.7-2.3-11.5-2.3-17.2.1Z" />
    <path className="hud-god-cat-ear-tuft" fill="#fffaf0" d="M9.4 29.7c1.7-2.7 3.4-4.5 5.4-5.7l.4 3.8 3.4-4.5 1.2 4.3 3.3-2.2 1.1 4.2c-5.1-1.7-9.9-1.6-14.8.1Z" />
    <path className="hud-god-cat-ear-blush" fill="#e994c8" d="m13.1 16.1 2.2-2.1 2.2 2.1-2.2 2.2-2.2-2.2Z" />
  </svg>
  return <span className={`hud-god-cat-ears${inline ? ' is-inline' : ''}`} role="img" aria-label="God Mode active · Cat Ears" title="God Mode active · Cat Ears" data-testid="hud-global-god-mode">
    {ear('left')}{ear('right')}
  </span>
}

function HudGodModeAdornment({ inline = false, theme }: { inline?: boolean; theme: GodModeTheme }) {
  return theme === 'cat' ? <HudGodModeCatEars inline={inline} /> : <HudGodModeHorns inline={inline} />
}

function kpiTodayContribution(kpi: HudKpi): number | boolean {
  if (kpi.todayValue != null) return kpi.todayValue
  return kpi.valueType === 'boolean' ? false : 0
}

function usesCumulativeWeeklyEntry(kpi: HudKpi): boolean {
  return kpi.cadence === 'weekly' && kpi.aggregation === 'sum' && kpi.valueType !== 'boolean'
}

function kpiEditorValue(kpi: HudKpi): number | boolean {
  return usesCumulativeWeeklyEntry(kpi) ? kpi.periodValue : kpiTodayContribution(kpi)
}

function kpiDailyValueFromEditor(kpi: HudKpi, editorValue: number): number {
  if (!usesCumulativeWeeklyEntry(kpi)) return editorValue
  const today = Number(kpiTodayContribution(kpi)) || 0
  const totalBeforeToday = kpi.periodValue - today
  return editorValue - totalBeforeToday
}

function kpiValueLabel(kpi: HudKpi, value: number | boolean = kpi.periodValue): string {
  if (kpi.valueType === 'boolean' && kpi.cadence === 'daily') return value ? 'Done' : 'Not yet'
  const numeric = Number(value) || 0
  if (kpi.valueType === 'currency') return `$${numeric.toLocaleString(undefined, { maximumFractionDigits: 2 })}`
  if (kpi.valueType === 'percent') return `${numeric.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`
  if (kpi.valueType === 'duration_minutes') return durationLabel(numeric)
  const rendered = numeric.toLocaleString(undefined, { maximumFractionDigits: 2 })
  return kpi.unit ? `${rendered} ${kpi.unit}` : rendered
}

function eventTimeRange(event: HudCalendarEvent, timezone: string): string {
  if (event.allDay) return 'All day'
  const formatter = new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: timezone || undefined
  })
  return `${formatter.format(new Date(event.start))}–${formatter.format(new Date(event.end))}`
}

function addDateKeyDays(value: string, days: number): string {
  const [year = 1970, month = 1, day = 1] = value.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + days))
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}-${String(date.getUTCDate()).padStart(2, '0')}`
}

function eventDayLabel(event: HudCalendarEvent, timezone: string, now: number): string | undefined {
  const today = hudDateKey(new Date(now), timezone)
  const eventDate = event.allDay ? event.start : hudDateKey(new Date(event.start), timezone)
  if (eventDate === today) return undefined
  if (eventDate === addDateKeyDays(today, 1)) return 'Tomorrow'
  const eventInstant = event.allDay ? new Date(`${event.start}T12:00:00.000Z`) : new Date(event.start)
  return new Intl.DateTimeFormat(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    timeZone: timezone || undefined
  }).format(eventInstant)
}

function hudEventTimeLabel(event: HudCalendarEvent, timezone: string, now: number): string {
  const day = eventDayLabel(event, timezone, now)
  return `${day ? `${day} · ` : ''}${eventTimeRange(event, timezone)}`
}

function dayTimeLabel(value: string): string {
  const [rawHours, rawMinutes] = value.split(':')
  const hours = Number(rawHours)
  const minutes = Number(rawMinutes)
  if (!Number.isInteger(hours) || !Number.isInteger(minutes)) return value
  const suffix = hours >= 12 ? 'PM' : 'AM'
  return `${hours % 12 || 12}:${String(minutes).padStart(2, '0')} ${suffix}`
}

function agendaEventStatus(event: HudCalendarEvent, now: number): 'past' | 'current' | 'upcoming' | 'all-day' {
  if (event.allDay) return 'all-day'
  const start = Date.parse(event.start)
  const end = Date.parse(event.end)
  if (Number.isFinite(start) && Number.isFinite(end) && start <= now && now < end) return 'current'
  if (Number.isFinite(end) && end <= now) return 'past'
  return 'upcoming'
}

function AgendaPanel({
  calendar,
  dayStartTime,
  dayEndTime,
  now,
  onClose
}: {
  calendar: HudSnapshot['calendar']
  dayStartTime: string
  dayEndTime: string
  now: number
  onClose: () => void
}) {
  const agendaWindow = hudAgendaWindow(new Date(now), calendar.timezone, dayStartTime, dayEndTime)
  const date = new Intl.DateTimeFormat(undefined, {
    weekday: 'long',
    month: 'short',
    day: 'numeric',
    timeZone: calendar.timezone || undefined
  }).format(agendaWindow.start)
  const overnight = dayEndTime <= dayStartTime

  return <section className="hud-agenda-panel" role="dialog" aria-modal="false" aria-label="Today's agenda">
    <header className="hud-agenda-header">
      <div>
        <span><CalendarDays size={13} /> Today's agenda</span>
        <strong>{date}</strong>
      </div>
      <div className="hud-agenda-header-meta">
        <span>{dayTimeLabel(dayStartTime)}–{dayTimeLabel(dayEndTime)}{overnight ? ' · next day' : ''}</span>
        <small>{calendar.agenda.length} event{calendar.agenda.length === 1 ? '' : 's'}</small>
        <button type="button" aria-label="Close agenda" title="Close agenda" onClick={onClose}><X size={13} /></button>
      </div>
    </header>

    <div className="hud-agenda-timeline">
      <div className="hud-agenda-boundary is-start"><time>{dayTimeLabel(dayStartTime)}</time><i /><span>Start of day</span></div>
      {calendar.agenda.length > 0
        ? <div className="hud-agenda-events">{calendar.agenda.map((event) => {
          const status = agendaEventStatus(event, now)
          const calendarChoice = calendar.calendars.find((choice) => choice.id === event.calendarId)
          const isFree = event.transparency === 'transparent'
          return <article className={`hud-agenda-event is-${status}${isFree ? ' is-free' : ''}`} key={`${event.calendarId}:${event.id}:${event.start}`}>
            <time>{eventTimeRange(event, calendar.timezone)}</time>
            <div className="hud-agenda-rail"><i style={{ '--hud-calendar-color': calendarChoice?.color || '#a78bfa' } as CSSProperties} /></div>
            <div className="hud-agenda-event-copy">
              <div><strong title={event.title}>{event.title}</strong><span>{status === 'all-day' ? 'All day' : status === 'current' ? 'Now' : status === 'past' ? 'Finished' : 'Upcoming'}</span></div>
              <small>{event.calendarTitle || calendarChoice?.summary || 'Google Calendar'}{isFree ? ' · Free' : ''}</small>
            </div>
          </article>
        })}</div>
        : <div className="hud-agenda-empty"><CalendarDays size={18} /><strong>No events in this day window.</strong><span>Connected calendar events between your start and end times will appear here.</span></div>}
      <div className="hud-agenda-boundary is-end"><time>{dayTimeLabel(dayEndTime)}</time><i /><span>End of day{overnight ? ' · next day' : ''}</span></div>
    </div>
  </section>
}

function PriorityTasksPanel({
  tasks,
  timezone,
  busy,
  notice,
  rewardRates,
  showRewardValues,
  expanded = false,
  onToggle,
  onSelect,
  onHide,
  onMove,
  onCreate,
  onReconnect,
  onRefresh,
  onClose,
  companyTaskKeys,
  selectedTaskKey
}: {
  tasks: HudCalendarTask[]
  timezone: string
  busy: string
  notice: string
  rewardRates: Record<HudCalendarTaskPriority, HudRewardRate>
  showRewardValues: boolean
  expanded?: boolean
  onToggle: (task: HudCalendarTask) => void
  onSelect: (task: HudCalendarTask) => void
  onHide: (task: HudCalendarTask) => void
  onMove: (task: HudCalendarTask, priority: HudCalendarTaskPriority, before?: HudCalendarTask) => void
  onCreate: (title: string, priority: HudCalendarTaskPriority) => Promise<boolean>
  onReconnect: () => void
  onRefresh: () => void
  onClose: () => void
  companyTaskKeys?: Set<string>
  selectedTaskKey?: string
}) {
  const [creating, setCreating] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newPriority, setNewPriority] = useState<HudCalendarTaskPriority>('mit')
  const [draggedTaskKey, setDraggedTaskKey] = useState('')
  const groups: Array<{ priority: HudCalendarTaskPriority; label: string; hint: string }> = [
    { priority: 'mit', label: 'MITs', hint: 'Must move today' },
    { priority: 'secondary', label: 'Secondary', hint: 'Important after MITs' },
    { priority: 'delegate', label: 'Delegate / Delay', hint: 'Can move later' }
  ]
  const completeCount = tasks.filter((task) => task.done).length
  const draggedTask = tasks.find((task) => calendarTaskKey(task) === draggedTaskKey)

  async function submitNewTask(): Promise<void> {
    const title = newTitle.trim()
    if (!title || busy === 'calendar-create-task') return
    if (await onCreate(title, newPriority)) {
      setNewTitle('')
      setCreating(false)
    }
  }

  return <section className={`hud-priority-tasks-panel${expanded ? ' is-expanded' : ''}`} role="dialog" aria-modal="false" aria-label="Today's priority tasks">
    <header>
      <div><ListChecks size={13} /><span>Today's priorities</span></div>
      <small>{completeCount}/{tasks.length} done</small>
      <button type="button" className="hud-priority-task-add" aria-label="Add a priority task" title="Add task to Google Calendar" onClick={() => setCreating((current) => !current)}><Plus size={11} /></button>
      <button type="button" className="hud-priority-task-refresh" aria-label="Refresh today's priorities" title="Refresh from Google Calendar" disabled={busy === 'calendar-refresh'} onClick={onRefresh}><RefreshCw className={busy === 'calendar-refresh' ? 'is-spinning' : ''} size={11} /></button>
      <button type="button" aria-label="Close priority tasks" title="Close" onClick={onClose}><X size={12} /></button>
    </header>
    {notice && <div className="hud-priority-task-notice" role="alert"><span>{notice}</span>{/reconnect google calendar/i.test(notice) && <button type="button" disabled={busy === 'calendar-connect'} onClick={onReconnect}>{busy === 'calendar-connect' ? 'Connecting…' : 'Reconnect Calendar'}</button>}</div>}
    {creating && <form className="hud-priority-task-create" onSubmit={(event) => { event.preventDefault(); void submitNewTask() }}>
      <input autoFocus maxLength={240} aria-label="New priority task" placeholder="Add today's task…" value={newTitle} onChange={(event) => setNewTitle(event.target.value)} />
      <select aria-label="New task priority" value={newPriority} onChange={(event) => setNewPriority(event.target.value as HudCalendarTaskPriority)}><option value="mit">MIT</option><option value="secondary">Secondary</option><option value="delegate">Delegate / Delay</option></select>
      <button type="submit" disabled={!newTitle.trim() || busy === 'calendar-create-task'}>{busy === 'calendar-create-task' ? 'Adding…' : 'Add'}</button>
    </form>}
    {tasks.length > 0 || creating ? <div className="hud-priority-task-groups">{groups.map((group) => {
      const items = tasks.filter((task) => task.priority === group.priority)
      return <section
        className={`hud-priority-task-group is-${group.priority}${draggedTask ? ' is-drop-ready' : ''}`}
        key={group.priority}
        onDragOver={(event) => { if (draggedTask) event.preventDefault() }}
        onDrop={(event) => { event.preventDefault(); if (draggedTask) onMove(draggedTask, group.priority); setDraggedTaskKey('') }}
      >
        <header><strong>{group.label}</strong><span>{group.hint}</span><small>{items.filter((task) => task.done).length}/{items.length}</small></header>
        <div>{items.map((task) => {
          const taskBusy = busy === `calendar-task-${task.id}`
          const priorityBusy = busy === `calendar-priority-${task.id}`
          const rewardRate = rewardRates[task.priority]
          return <article
            className={`${task.done ? 'is-done' : ''}${draggedTaskKey === calendarTaskKey(task) ? ' is-dragging' : ''}`}
            draggable={!taskBusy && !priorityBusy}
            key={calendarTaskKey(task)}
            onDragStart={(event) => { setDraggedTaskKey(calendarTaskKey(task)); event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', calendarTaskKey(task)) }}
            onDragEnd={() => setDraggedTaskKey('')}
            onDragOver={(event) => { if (draggedTask && calendarTaskKey(draggedTask) !== calendarTaskKey(task)) event.preventDefault() }}
            onDrop={(event) => { event.preventDefault(); event.stopPropagation(); if (draggedTask && calendarTaskKey(draggedTask) !== calendarTaskKey(task)) onMove(draggedTask, group.priority, task); setDraggedTaskKey('') }}
          >
            <button
              type="button"
              className="hud-priority-task-check"
              aria-label={task.done ? `Mark ${task.title} not done` : `Mark ${task.title} done`}
              aria-pressed={task.done}
              aria-busy={taskBusy}
              disabled={taskBusy}
              onClick={() => onToggle(task)}
            >{task.done ? <CheckCircle2 size={15} /> : <Circle size={15} />}</button>
            <div><strong title={task.title}>{task.title.replace(/\s+\(done\)\s*$/i, '')}{companyTaskKeys?.has(calendarTaskKey(task)) && <span className="hud-scope-tag is-company">Company</span>}</strong><small>{task.dueOnly ? 'Due today' : eventTimeRange(task, timezone)}{showRewardValues && !task.plannerTaskId && rewardRate.enabled && !task.done ? <em>{rewardValueLabel(rewardRate)}</em> : null}</small></div>
            <button type="button" className="hud-priority-task-work" aria-label={`Work on ${task.title}`} aria-pressed={selectedTaskKey === calendarTaskKey(task)} title="Work on this task" onClick={() => onSelect(task)}><Play size={11} /></button>
            <GripVertical className="hud-priority-task-drag" size={12} aria-hidden="true" />
            <button type="button" className="hud-priority-task-hide" aria-label={`Hide ${task.title} from this HUD list`} title="Hide from this HUD list (keeps the task)" onClick={() => onHide(task)}><Trash2 size={12} /></button>
          </article>
        })}{items.length === 0 && <div className="hud-priority-task-drop-empty">Drop here</div>}</div>
      </section>
    })}</div> : <div className="hud-priority-tasks-empty"><ListChecks size={20} /><strong>No priority tasks today.</strong><span>Schedule a planner task today or color a Google Calendar event red, orange, or yellow.</span></div>}
    <footer><span>Drag to reorder or change priority</span><i className="is-mit" /> MIT <i className="is-secondary" /> Secondary <i className="is-delegate" /> Delegate</footer>
  </section>
}

function RewardsPanel({
  rewards,
  progression,
  financials,
  targetRewardId,
  busy,
  expanded = false,
  onClaim,
  onTarget
}: {
  rewards: RewardCatalogItem[]
  progression: HudProgressionSummary
  financials?: AccountingMotivationSummary
  targetRewardId: string
  busy: string
  expanded?: boolean
  onClaim: (reward: RewardCatalogItem) => void
  onTarget: (rewardId: string) => void
}) {
  const categories = [...new Set(rewards.map((reward) => reward.category?.trim() || 'Uncategorized'))].sort((left, right) => left.localeCompare(right))
  const [requestedCategory, setRequestedCategory] = useState('All')
  const selectedCategory = requestedCategory === 'All' || categories.includes(requestedCategory) ? requestedCategory : 'All'
  const visibleRewards = selectedCategory === 'All'
    ? rewards
    : rewards.filter((reward) => (reward.category?.trim() || 'Uncategorized') === selectedCategory)
  return <section className={`hud-rewards-panel${expanded ? ' is-expanded' : ''}`} role="dialog" aria-modal="false" aria-label="Pinned rewards">
    <header><div><Gift size={13} /><span>Rewards</span></div><strong><Coins size={12} /> {progression.coins} <em>{progression.rewardMarket.unlimited ? 'UNLIMITED' : `${progression.rewardMarket.spentThisMonth}/${progression.rewardMarket.monthlyCap} SPENT`}</em></strong></header>
    {rewards.length > 0 && expanded && <nav className="hud-reward-categories" aria-label="Pinned reward categories"><button type="button" className={selectedCategory === 'All' ? 'is-active' : ''} onClick={() => setRequestedCategory('All')}>All</button>{categories.map((category) => <button type="button" className={selectedCategory === category ? 'is-active' : ''} onClick={() => setRequestedCategory(category)} key={category}>{category}</button>)}</nav>}
    {rewards.length > 0 ? <div className="hud-rewards-list">{visibleRewards.map((reward) => {
      const levelReady = !reward.requiredLevel || progression.level >= reward.requiredLevel
      const coinReady = progression.coins >= reward.costCoins
      const goalReady = !reward.goalRequirement || reward.goalRequirement.completed
      const areaReady = !reward.areaRequirement || reward.areaRequirement.completed
      const financialLock = rewardFinancialLockState(reward, financials)
      const financialReady = financialLock.ready
      const blockedFinancial = financialLock.checks.find((check) => !check.completed)
      const marketReady = progression.rewardMarket.unlimited || reward.costCoins <= progression.rewardMarket.remainingThisMonth
      const ready = levelReady && coinReady && goalReady && areaReady && financialReady && marketReady
      const rewardBusy = busy === `claim-reward-${reward.id}`
      const targeted = targetRewardId === reward.id
      return <article className={`${ready ? 'is-ready' : ''}${targeted ? ' is-targeted' : ''}`} key={reward.id}>
        {reward.imageUrl && <img className="hud-reward-image" src={reward.imageUrl} alt="" />}
        <div><strong>{reward.title}</strong><small>{[reward.category?.trim(), reward.description || [reward.requiredLevel ? `LV ${reward.requiredLevel}` : '', reward.restoreHp ? `+${reward.restoreHp} HP` : '', reward.repeatable ? 'Repeatable' : 'One time'].filter(Boolean).join(' · '), reward.areaRequirement ? `${reward.areaRequirement.completed ? 'CLEARED' : 'LOCKED'} · ${reward.areaRequirement.title} LV ${reward.areaRequirement.requiredLevel}` : '', reward.goalRequirement ? `${reward.goalRequirement.completed ? 'CLEARED' : 'LOCKED'} · ${reward.goalRequirement.title}` : '', ...financialLock.checks.map((check) => `${check.completed ? 'CLEARED' : 'LOCKED'} · ${check.label} ${compactAccountingMoney(check.requiredMinor, financialLock.currency)}`)].filter(Boolean).join(' · ')}</small></div>
        <span><Coins size={10} /> {reward.costCoins}</span>
        <button type="button" className="hud-reward-target" aria-pressed={targeted} title={targeted ? 'Remove reward target' : 'Work toward this reward'} onClick={() => onTarget(targeted ? '' : reward.id)}>{targeted ? 'Targeting' : 'Target'}</button>
        <button type="button" disabled={!ready || rewardBusy} onClick={() => onClaim(reward)}>{rewardBusy ? 'Claiming…' : ready ? 'Claim' : !levelReady ? `LV ${reward.requiredLevel}` : !areaReady ? 'Area locked' : !goalReady ? 'Goal locked' : blockedFinancial ? `${compactAccountingMoney(blockedFinancial.gapMinor, financialLock.currency)} short` : !coinReady ? `${reward.costCoins - progression.coins}c short` : 'Market locked'}</button>
      </article>
    })}</div> : <div className="hud-rewards-empty"><Gift size={20} /><strong>No rewards pinned.</strong><span>Pin rewards in Expanded HUD → Settings.</span></div>}
    <footer><span>{progression.rewardMarket.unlimited ? 'Market breached' : 'Monthly Market'}</span><strong>{progression.rewardMarket.unlimited ? 'Unlimited' : `${progression.rewardMarket.remainingThisMonth}c left`}</strong><small>{progression.rewardMarket.unlimited ? progression.rewardMarket.unlockedByGoal?.title : `${progression.rewardMarket.spentThisMonth} of ${progression.rewardMarket.monthlyCap} spent`}</small></footer>
  </section>
}

function dateLabel(value?: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(date)
}

function KpiProgress({ kpi, dense = false }: { kpi: HudKpi; dense?: boolean }) {
  return <div className={`hud-kpi-progress${dense ? ' dense' : ''}${kpi.companyScope === 'company' ? ' is-company' : ' is-mine'}`}>
    <div className="hud-kpi-copy">
      <strong>{kpi.name}<span className={`hud-scope-tag ${kpi.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{kpi.companyScope === 'company' ? 'Company' : 'Mine'}</span></strong>
      <span>{kpiValueLabel(kpi)} / {kpiValueLabel(kpi, kpi.target)}</span>
    </div>
    <div className="hud-progress-track" aria-label={`${Math.round(kpi.completion)}% complete`}>
      <i style={{ width: `${clampPercent(kpi.completion)}%` }} />
    </div>
  </div>
}

function GoalDriverRows({ goal, compact = false }: { goal: HudSnapshot['goals'][number]; compact?: boolean }) {
  const drivers = compact ? goal.drivers.slice(0, 2) : goal.drivers
  if (drivers.length === 0) return null
  const value = (number: number): string => {
    const rounded = Math.round(number * 10) / 10
    return Number.isInteger(rounded) ? rounded.toLocaleString() : rounded.toFixed(1)
  }
  return <div className={`hud-goal-drivers${compact ? ' is-compact' : ''}`}>
    {drivers.map((driver) => <div className="hud-goal-driver" key={`${driver.kind}:${driver.id}`}>
      <strong title={driver.name}>{driver.name}</strong><span>{value(driver.current)}/{value(driver.target)}{driver.unit ? ` ${driver.unit}` : ''}</span>
    </div>)}
    {compact && goal.drivers.length > drivers.length && <small className="hud-goal-driver-more">+{goal.drivers.length - drivers.length} more</small>}
  </div>
}

function GlanceKpiProgress({
  kpi,
  rewardLabel,
  tracking,
  busy,
  draft,
  onDraftChange,
  onCommit,
  onIncrement
}: {
  kpi: HudKpi
  rewardLabel?: string
  tracking: boolean
  busy: boolean
  draft?: string
  onDraftChange: (value: string) => void
  onCommit: (value: number) => void
  onIncrement: (delta: number) => void
}) {
  const todayContribution = kpiTodayContribution(kpi)
  const editorValue = Number(kpiEditorValue(kpi)) || 0
  const cumulativeWeek = usesCumulativeWeeklyEntry(kpi)
  const completed = todayContribution === true || todayContribution === 1
  const step = Math.max(0.01, Number(kpi.step) || 1)

  return <div className={`hud-glance-kpi${tracking ? ' is-tracking' : ''}`}>
    <KpiProgress kpi={kpi} dense />
    {rewardLabel && <small className="hud-kpi-reward-share">Full target · {rewardLabel}</small>}
    {tracking && <div className="hud-glance-kpi-editor">
      <span>{cumulativeWeek ? 'Week total' : 'Today'}</span>
      {kpi.editable && kpi.valueType === 'boolean' && <button
        type="button"
        className={`hud-glance-boolean${completed ? ' is-done' : ''}`}
        aria-label={completed ? `Clear today's ${kpi.name}` : `Mark today's ${kpi.name}`}
        disabled={busy}
        onClick={() => onCommit(completed ? 0 : 1)}
      >{completed ? <CheckCircle2 size={11} /> : <Circle size={11} />}{completed ? 'Done' : 'Mark'}</button>}
      {kpi.editable && kpi.valueType !== 'boolean' && <div className="hud-glance-number-stepper">
        <button type="button" aria-label={`Decrease ${cumulativeWeek ? "this week's total" : "today's contribution"} for ${kpi.name}`} disabled={busy} onClick={() => onIncrement(-step)}><Minus size={10} /></button>
        <label>
          <input
            aria-label={cumulativeWeek ? `This week's ${kpi.name} total` : `Today's ${kpi.name} contribution`}
            type="number"
            step={step}
            value={draft ?? String(editorValue)}
            disabled={busy}
            onChange={(event) => onDraftChange(event.target.value)}
            onBlur={(event) => onCommit(Number(event.target.value))}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault()
                event.currentTarget.blur()
              }
            }}
          />
          {kpi.unit && <small>{kpi.unit}</small>}
        </label>
        <button type="button" aria-label={`Increase ${cumulativeWeek ? "this week's total" : "today's contribution"} for ${kpi.name}`} disabled={busy} onClick={() => onIncrement(step)}><Plus size={10} /></button>
      </div>}
      {!kpi.editable && <span className="hud-glance-auto">Automatic</span>}
    </div>}
  </div>
}

function GoalGroupedGlanceKpis({
  groups,
  rewardRate,
  rewardKpiCount,
  showRewardValues,
  tracking,
  busy,
  drafts,
  periodLabel,
  emptyCopy,
  onDraftChange,
  onCommit,
  onIncrement
}: {
  groups: HudKpiGoalGroup[]
  rewardRate: HudRewardRate
  rewardKpiCount?: number
  showRewardValues: boolean
  tracking: boolean
  busy: string
  drafts: Record<string, string>
  periodLabel: 'Today' | 'This week'
  emptyCopy: string
  onDraftChange: (kpi: HudKpi, value: string) => void
  onCommit: (kpi: HudKpi, value: number) => void
  onIncrement: (kpi: HudKpi, delta: number) => void
}) {
  if (!groups.length) return <p className="hud-glance-empty">{emptyCopy}</p>
  const totalKpis = rewardKpiCount ?? groups.reduce((sum, group) => sum + group.kpis.length, 0)

  return <div className="hud-kpi-goal-groups">
    {groups.map((group) => <section className={`hud-kpi-goal-group${group.unassigned ? ' is-unassigned' : ''}${group.companyScope === 'company' ? ' is-company' : ' is-mine'}`} key={group.id}>
      <header className="hud-kpi-goal-heading">
        <div><Target size={10} /><span>{group.unassigned ? 'Unassigned' : `Input goal · ${periodLabel}`}</span>{!group.unassigned && <b className={`hud-scope-tag ${group.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{group.companyScope === 'company' ? 'Company' : 'Mine'}</b>}</div>
        <div><strong title={group.title}>{group.title}</strong>{!group.unassigned && <em>{Math.round(group.periodCompletion)}%</em>}</div>
        {!group.unassigned && <div className="hud-kpi-goal-progress" aria-label={`${Math.round(group.periodCompletion)}% ${periodLabel.toLowerCase()} goal progress`}><i style={{ width: `${clampPercent(group.periodCompletion)}%` }} /></div>}
      </header>
      <div className="hud-kpi-goal-items">
        {group.kpis.map((kpi) => <GlanceKpiProgress
          key={kpi.sourceId ?? kpi.metricId}
          kpi={kpi}
          rewardLabel={showRewardValues && rewardRate.enabled ? rewardShareLabel(rewardRate, totalKpis) : undefined}
          tracking={tracking}
          busy={busy === `metric-${kpi.metricId}`}
          draft={drafts[kpi.metricId]}
          onDraftChange={(value) => onDraftChange(kpi, value)}
          onCommit={(value) => onCommit(kpi, value)}
          onIncrement={(delta) => onIncrement(kpi, delta)}
        />)}
      </div>
    </section>)}
  </div>
}

function CalendarPanel({
  calendar,
  now,
  busy,
  onImport,
  onConnect,
  onRefresh,
  onDisconnect,
  onSelectCalendars,
  onOpenAgenda
}: {
  calendar: HudSnapshot['calendar']
  now: number
  busy: string
  onImport: () => void
  onConnect: () => void
  onRefresh: () => void
  onDisconnect: () => void
  onSelectCalendars: (ids: string[]) => void
  onOpenAgenda: () => void
}) {
  const connected = ['connected', 'offline', 'reauthorization_required'].includes(calendar.status)
  const statusLabel = {
    not_configured: 'Setup required',
    disconnected: 'Disconnected',
    connecting: 'Connecting',
    connected: calendar.stale ? 'Connected · stale' : 'Connected',
    offline: 'Offline',
    reauthorization_required: 'Reconnect required'
  }[calendar.status]
  const selectedIds = calendar.calendars.filter((choice) => choice.selected).map((choice) => choice.id)

  function toggleCalendar(id: string, selected: boolean): void {
    onSelectCalendars(selected
      ? [...new Set([...selectedIds, id])]
      : selectedIds.filter((current) => current !== id))
  }

  return <section className="hud-card hud-calendar-card">
    <header className="hud-card-heading">
      <div><CalendarDays size={14} /><span>Calendar</span></div>
      <span className={`hud-status hud-status--${calendar.status}`}>{calendar.status === 'offline' ? <CloudOff size={10} /> : <i />}{statusLabel}</span>
    </header>

    {calendar.current
      ? <button type="button" className={`hud-calendar-event is-current${calendar.current.transparency === 'transparent' ? ' is-transparent' : ''}`} aria-label={`Open today's agenda, currently ${calendar.current.title}`} onClick={onOpenAgenda}>
        <small>Happening now{calendar.current.transparency === 'transparent' ? ' · free' : ''}</small>
        <strong>{calendar.current.title}</strong>
        <span>{eventTimeRange(calendar.current, calendar.timezone)}{calendar.current.calendarTitle ? ` · ${calendar.current.calendarTitle}` : ''}</span>
      </button>
      : <button type="button" className="hud-calendar-event is-empty" aria-label="Open today's agenda" onClick={onOpenAgenda}><small>Happening now</small><strong>No event in progress</strong><span>Open today's full agenda.</span></button>}

    {calendar.next && <button type="button" className={`hud-calendar-next${calendar.next.transparency === 'transparent' ? ' is-transparent' : ''}`} aria-label={`Open today's agenda, next ${calendar.next.title}`} onClick={onOpenAgenda}>
      <span>Next</span>
      <strong>{calendar.next.title}</strong>
      <time>{hudEventTimeLabel(calendar.next, calendar.timezone, now)}</time>
    </button>}

    {calendar.overlapCount > 0 && <div className="hud-calendar-warning">{calendar.overlapCount} overlapping event{calendar.overlapCount === 1 ? '' : 's'}</div>}
    {calendar.message && <p className="hud-calendar-message">{calendar.message}</p>}

    {calendar.status === 'not_configured' && (window.transcendence.runtime.kind === 'web' && !holefmShell()?.calendar
      ? <div className="hud-calendar-setup"><p>Open the latest hole.fm desktop app, then connect Google Calendar in Self → Settings.</p></div>
      : <div className="hud-calendar-setup">
        <p>Connect the Calendar on this computer, or import Google Desktop OAuth credentials.</p>
        <button type="button" disabled={Boolean(busy)} onClick={onConnect}><Link2 size={12} /> Connect this computer</button>
        <button type="button" disabled={Boolean(busy)} onClick={onImport}><Upload size={12} /> Import credentials</button>
      </div>)}

    {calendar.status === 'disconnected' && <div className="hud-calendar-setup hud-calendar-setup--row">
      <button type="button" disabled={Boolean(busy)} onClick={onImport}><Upload size={12} /> Replace credentials</button>
      <button type="button" className="primary" disabled={Boolean(busy)} onClick={onConnect}><Link2 size={12} /> Connect Google</button>
    </div>}

    {calendar.status === 'reauthorization_required' && <button type="button" className="hud-wide-action" disabled={Boolean(busy)} onClick={onConnect}><Link2 size={12} /> Reconnect Google Calendar</button>}

    {connected && calendar.calendars.length > 0 && <div className="hud-calendar-choices">
      <span>Visible calendars</span>
      <div>{calendar.calendars.map((choice) => <label key={choice.id}>
        <input type="checkbox" checked={choice.selected} onChange={(event) => toggleCalendar(choice.id, event.target.checked)} />
        <i style={{ background: choice.color || '#9b87f5' }} />
        <strong>{choice.summary}</strong>
        {choice.primary && <small>Primary</small>}
      </label>)}</div>
    </div>}

    {connected && <footer className="hud-calendar-actions">
      <span>{calendar.lastSyncedAt ? `Synced ${new Date(calendar.lastSyncedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}` : 'Not synced yet'}</span>
      <button type="button" aria-label="Refresh Google Calendar" disabled={Boolean(busy)} onClick={onRefresh}><RefreshCw size={12} /></button>
      <button type="button" aria-label="Disconnect Google Calendar" disabled={Boolean(busy)} onClick={onDisconnect}><LogOut size={12} /></button>
    </footer>}
  </section>
}

export function FocusHudPage() {
  const standaloneTimer = new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('standaloneTimer') === '1'
  const uiTheme = resolveScheme(useUiStore((state) => state.scheme))
  const godModeTheme = useUiStore((state) => state.godModeTheme)
  const hudRootRef = useRef<HTMLDivElement>(null)
  const loadInFlightRef = useRef<Promise<void> | null>(null)
  const trackingLoadInFlightRef = useRef<Promise<void> | null>(null)
  const identityRepCountsRef = useRef<Record<string, number>>({})
  const progressionEventIdRef = useRef('')
  const pendingCalendarReminderRef = useRef<CalendarReminder | undefined>(undefined)
  const presentedCalendarReminderKeysRef = useRef(new Set<string>())
  const dismissedCalendarReminderKeysRef = useRef(new Set<string>())
  const [snapshot, setSnapshot] = useState<HudSnapshot>()
  const [identityRepToast, setIdentityRepToast] = useState<{ title: string; gained: number }>()
  const [progressionFeedback, setProgressionFeedback] = useState<HudProgressionEvent>()
  const [resistanceVerificationMessage, setResistanceVerificationMessage] = useState('')
  const [tab, setTab] = useState<HudTab>('overview')
  const [companyDeviceId, setCompanyDeviceId] = useState('')
  useEffect(() => {
    let active = true
    void window.transcendence.company.status().then((status) => {
      if (active) setCompanyDeviceId(status.deviceId)
    }).catch(() => {})
    return () => { active = false }
  }, [])
  const [priorityTasksOpen, setPriorityTasksOpen] = useState(false)
  const [timerProjectsOpen, setTimerProjectsOpen] = useState(false)
  const planningDate = localDateKey()
  const planning = usePlanningSnapshot(planningDate, Boolean(snapshot && (snapshot.preferences.mode === 'goals' || standaloneTimer || priorityTasksOpen || timerProjectsOpen)), !standaloneTimer)
  const quarterlyOutputGoals = useMemo(() => {
    const data = planning.data
    if (!data) return { label: '', goals: [] as Array<{ goal: EntityRecord; progress: ReturnType<typeof calculateOutcomeMetricProgress> | undefined }> }
    const { month: startMonth, day: startDay } = planningYearStartDate(data.planningYearStartDate)
    const year = planningYearForDate(planningDate, startMonth, startDay)
    const quarterNumber = [1, 2, 3, 4].find((number) => {
      const range = quarterInPlanningYear(year, number, startMonth, startDay)
      return planningDate >= range.start && planningDate <= range.end
    }) ?? 1
    const quarter = quarterInPlanningYear(year, quarterNumber, startMonth, startDay)
    const goals = data.outcomeGoals.filter((goal) => goal.status !== 'Archived' && goalOverlaps(goal, quarter.start, quarter.end))
      .map((goal) => {
        const metricId = Array.isArray(goal.metricId) ? String(goal.metricId[0] ?? '') : String(goal.metricId ?? '')
        const metric = data.metrics.find((item) => item.id === metricId)
        return { goal, progress: metric && (goal.companyScope !== 'company' || metric.companyScope === 'company')
          ? calculateOutcomeMetricProgress(goal, metric, data.observations, planningDate) : undefined }
      })
    return { label: quarter.label, goals }
  }, [planning.data, planningDate])
  const companyHudVisible = !standaloneTimer && Boolean(snapshot && (
    snapshot.preferences.mode === 'goals' || snapshot.preferences.mode === 'compact'
    || snapshot.preferences.mode === 'expanded' && ['overview', 'goals', 'kpis'].includes(tab)
  ))
  useEffect(() => {
    if (!companyHudVisible) return
    void window.transcendence.company.openSync().catch(() => {})
  }, [companyHudVisible])
  const [accountingDashboard, setAccountingDashboard] = useState<AccountingDashboard>()
  const [accountingLoading, setAccountingLoading] = useState(false)
  const [accountingError, setAccountingError] = useState('')
  const [quickAccountingKind, setQuickAccountingKind] = useState<'income' | 'expense'>('income')
  const [quickAccountingDraft, setQuickAccountingDraft] = useState({ accountId: '', categoryId: '', description: '', amount: '' })
  const [metricDrafts, setMetricDrafts] = useState<Record<string, string>>({})
  const [sleepEditorOpen, setSleepEditorOpen] = useState(false)
  const [sleepDraft, setSleepDraft] = useState<HudSleepDraft>()
  const [focusTitle, setFocusTitle] = useState('')
  const [focusLabelId, setFocusLabelId] = useState('')
  const [focusTarget, setFocusTarget] = useState('50')
  const [completionMetricIds, setCompletionMetricIds] = useState<string[]>([])
  const [completionReviewValues, setCompletionReviewValues] = useState<Record<string, string | boolean>>({})
  const [selectedPriorityTaskKey, setSelectedPriorityTaskKey] = useState('')
  const [selectedPlanningTaskId, setSelectedPlanningTaskId] = useState('')
  const [focusGodMode, setFocusGodMode] = useState(false)
  const [timeTracking, setTimeTracking] = useState<TimeTrackingDashboard>()
  const [timeTrackingSettings, setTimeTrackingSettings] = useState<TimeTrackingSettings>()
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState('')
  const [trackingGlanceKpis, setTrackingGlanceKpis] = useState(false)
  const [requestedKpiSummaryView, setKpiSummaryView] = useState<'overview' | 'details'>(() => {
    try { return localStorage.getItem('hud-kpi-summary-view-v1') === 'details' ? 'details' : 'overview' }
    catch { return 'overview' }
  })
  const kpiSummaryView = trackingGlanceKpis ? 'details' : requestedKpiSummaryView
  const [agendaOpen, setAgendaOpen] = useState(false)
  const [timerNotesOpen, setTimerNotesOpen] = useState(false)
  const [timerNotes, setTimerNotes] = useState(loadHudTimerNotes)
  const [hiddenCalendarTaskKeys, setHiddenCalendarTaskKeys] = useState<string[]>(loadHiddenCalendarTasks)
  const [calendarTaskOrder, setCalendarTaskOrder] = useState<string[]>(loadCalendarTaskOrder)
  useEffect(() => {
    const refresh = (event: StorageEvent) => {
      if (event.key === HUD_CALENDAR_TASK_ORDER_KEY) setCalendarTaskOrder(loadCalendarTaskOrder())
    }
    window.addEventListener('storage', refresh)
    return () => window.removeEventListener('storage', refresh)
  }, [])
  const [calendarTaskDoneOverrides, setCalendarTaskDoneOverrides] = useState<Record<string, boolean>>({})
  const [calendarTaskPriorityOverrides, setCalendarTaskPriorityOverrides] = useState<Record<string, HudCalendarTaskPriority>>({})
  const [agendaReturnMode, setAgendaReturnMode] = useState<Exclude<HudSnapshot['preferences']['mode'], 'expanded'> | null>(null)
  const [resistanceOpen, setResistanceOpen] = useState(false)
  const [resistanceReturnMode, setResistanceReturnMode] = useState<HudSnapshot['preferences']['mode'] | null>(null)
  const [resistanceThought, setResistanceThought] = useState('')
  const [resistanceType, setResistanceType] = useState<ResistanceType>('uncertainty')
  const [resistanceWhatNeedsDone, setResistanceWhatNeedsDone] = useState('')
  const [resistanceGoalId, setResistanceGoalId] = useState('')
  const [resistanceMetricIds, setResistanceMetricIds] = useState<string[]>([])
  const [resistanceTwoMinuteAction, setResistanceTwoMinuteAction] = useState('')
  const [resistanceError, setResistanceError] = useState('')
  const [resistancePrompt, setResistancePrompt] = useState<ResistancePrompt>()
  const [identityOpen, setIdentityOpen] = useState(false)
  const [whyOpen, setWhyOpen] = useState(false)
  const [morningOpen, setMorningOpen] = useState(false)
  const [penaltyOpen, setPenaltyOpen] = useState(false)
  const [financeOpen, setFinanceOpen] = useState(false)
  const [conquerOpen, setConquerOpen] = useState(false)
  const [calendarReminder, setCalendarReminder] = useState<CalendarReminder>()
  const [timerMenuOpen, setTimerMenuOpen] = useState(false)
  const [focusKindMenuOpen, setFocusKindMenuOpen] = useState(false)
  const [timerMenuMode, setTimerMenuMode] = useState<'countdown' | 'stopwatch'>('countdown')
  const [customTimerMinutes, setCustomTimerMinutes] = useState('60')
  const [soundtrack, setSoundtrack] = useState<SoundtrackState>()
  const [soundtrackError, setSoundtrackError] = useState('')
  const soundtrackAudioRef = useRef<HTMLAudioElement | null>(null)
  const soundtrackTrackIdRef = useRef<string | null>(null)
  const [tick, setTick] = useState(() => Date.now())
  const [trackingObservedAt, setTrackingObservedAt] = useState(() => Date.now())
  useEffect(() => {
    if (tab !== 'accounting' || !snapshot?.accounting?.bookId) return
    let cancelled = false
    queueMicrotask(() => {
      if (!cancelled) {
        setAccountingLoading(true)
        setAccountingError('')
      }
    })
    void window.transcendence.accounting.dashboard(snapshot.accounting.bookId).then((dashboard) => {
      if (cancelled) return
      setAccountingDashboard(dashboard)
      setQuickAccountingDraft((current) => ({
        ...current,
        accountId: dashboard.accounts.some((account) => account.id === current.accountId) ? current.accountId : dashboard.accounts[0]?.id ?? '',
        categoryId: dashboard.categories.some((category) => category.id === current.categoryId && category.kind === 'income' && !category.systemKey)
          ? current.categoryId
          : dashboard.categories.find((category) => category.kind === 'income' && !category.systemKey)?.id ?? ''
      }))
    }).catch((error) => {
      if (!cancelled) setAccountingError(error instanceof Error ? error.message : 'Accounting could not load.')
    }).finally(() => {
      if (!cancelled) setAccountingLoading(false)
    })
    return () => { cancelled = true }
  }, [snapshot?.accounting?.bookId, tab])

  useEffect(() => {
    if (!snapshot) return
    const nextCounts = Object.fromEntries(snapshot.identities.map((identity) => [identity.id, identity.todayReps]))
    const previous = identityRepCountsRef.current
    identityRepCountsRef.current = nextCounts
    if (!Object.keys(previous).length) return
    const winner = snapshot.identities.map((identity) => ({ identity, gained: identity.todayReps - (previous[identity.id] ?? 0) }))
      .sort((left, right) => right.gained - left.gained)[0]
    if (winner && winner.gained > 0) setIdentityRepToast({ title: winner.identity.title, gained: winner.gained })
  }, [snapshot])

  useEffect(() => {
    if (!identityRepToast) return
    const timer = window.setTimeout(() => setIdentityRepToast(undefined), 3500)
    return () => window.clearTimeout(timer)
  }, [identityRepToast])

  useEffect(() => {
    const event = hudProgression(snapshot)?.lastEvent
    if (!event || progressionEventIdRef.current === event.id) return
    const firstObservation = progressionEventIdRef.current === ''
    progressionEventIdRef.current = event.id
    const occurredAt = Date.parse(event.occurredAt)
    if (firstObservation && (!Number.isFinite(occurredAt) || Date.now() - occurredAt > 10_000)) return
    if (snapshot?.preferences.rewardSoundsEnabled !== false
      && (event.kind === 'earned' || event.kind === 'level_up')
      && (event.xp > 0 || event.coins > 0)) {
      playRewardEarnedSound()
    }
    setProgressionFeedback(event)
  }, [snapshot])

  useEffect(() => {
    if (!progressionFeedback) return
    const timer = window.setTimeout(() => setProgressionFeedback(undefined), 3600)
    return () => window.clearTimeout(timer)
  }, [progressionFeedback])

  useEffect(() => {
    if (!resistanceVerificationMessage) return
    const timer = window.setTimeout(() => setResistanceVerificationMessage(''), 3600)
    return () => window.clearTimeout(timer)
  }, [resistanceVerificationMessage])

  useEffect(() => {
    const pending = snapshot?.focus.pendingCompletionReview
    let cancelled = false
    queueMicrotask(() => {
      if (cancelled) return
      if (!pending) {
        setCompletionReviewValues({})
        return
      }
      const metricIds = [...new Set([
        ...(Array.isArray(pending.completionMetricIds) ? pending.completionMetricIds : []),
        pending.completionMetricId
      ].map((value) => String(value ?? '').trim()).filter(Boolean))]
      setCompletionReviewValues((current) => {
        const next: Record<string, string | boolean> = {}
        for (const metricId of metricIds) {
          const kpi = snapshot?.availableKpis.find((candidate) => candidate.metricId === metricId)
          next[metricId] = current[metricId] ?? (kpi?.valueType === 'boolean' ? false : '')
        }
        return next
      })
    })
    return () => { cancelled = true }
  }, [snapshot?.availableKpis, snapshot?.focus.pendingCompletionReview])

  useEffect(() => {
    const onStorage = (event: StorageEvent): void => {
      if (event.key === 'transcendence-god-mode-theme' && ['flame', 'cat'].includes(event.newValue ?? '')) {
        useUiStore.setState({ godModeTheme: event.newValue as GodModeTheme })
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const loadTracking = useCallback((): Promise<void> => {
    if (trackingLoadInFlightRef.current) return trackingLoadInFlightRef.current
    const request = (async () => {
      const [tracking, trackingSettings] = await Promise.all([
        window.transcendence.timeTracking.dashboard().catch(() => undefined),
        window.transcendence.timeTracking.getSettings().catch(() => undefined)
      ])
      const observedAt = Date.now()
      if (tracking) setTimeTracking(tracking)
      if (trackingSettings) setTimeTrackingSettings(trackingSettings)
      setTrackingObservedAt(observedAt)
      setTick(observedAt)
    })()
    trackingLoadInFlightRef.current = request
    void request.finally(() => { if (trackingLoadInFlightRef.current === request) trackingLoadInFlightRef.current = null })
    return request
  }, [])

  const load = useCallback((): Promise<void> => {
    if (loadInFlightRef.current) return loadInFlightRef.current
    const request = (async () => {
      // Paint the HUD snapshot before asking the main process to build the
      // heavier time-tracking dashboard. Promise.all would still wait for it.
      const next = await window.transcendence.hud.getSnapshot()
      setSnapshot(next)
      setFocusLabelId((current) => current || String(next.focus.active?.labelId ?? ''))
      void loadTracking().catch(() => undefined)
    })()
    loadInFlightRef.current = request
    void request.finally(() => { if (loadInFlightRef.current === request) loadInFlightRef.current = null })
    return request
  }, [loadTracking])

  useEffect(() => {
    let active = true
    const safeLoad = (): void => { void load().catch((error: unknown) => active && setNotice(error instanceof Error ? error.message : 'Could not load the HUD.')) }
    const safeTrackingLoad = (): void => { void loadTracking().catch(() => undefined) }
    let fullRefreshTimer = 0
    let trackingRefreshTimer = 0
    let lastTrackingRefreshAt = 0
    const scheduleFullLoad = (): void => {
      // A full HUD load already refreshes time tracking. Cancel a separately
      // queued tracking refresh so one reveal cannot run the expensive
      // dashboard query twice.
      if (trackingRefreshTimer) {
        window.clearTimeout(trackingRefreshTimer)
        trackingRefreshTimer = 0
      }
      if (fullRefreshTimer) return
      fullRefreshTimer = window.setTimeout(() => { fullRefreshTimer = 0; safeLoad() }, 120)
    }
    const scheduleTrackingLoad = (): void => {
      if (trackingRefreshTimer) return
      const delay = Math.max(0, 10_000 - (Date.now() - lastTrackingRefreshAt))
      trackingRefreshTimer = window.setTimeout(() => {
        trackingRefreshTimer = 0
        lastTrackingRefreshAt = Date.now()
        safeTrackingLoad()
      }, delay)
    }
    safeLoad()
    lastTrackingRefreshAt = Date.now()
    const unsubscribeHud = window.transcendence.hud.onChanged(scheduleFullLoad)
    const unsubscribeGoogle = window.transcendence.googleCalendar.onChanged(scheduleFullLoad)
    const unsubscribeFocus = window.transcendence.focus.onChanged(scheduleFullLoad)
    const unsubscribeTracking = window.transcendence.timeTracking.onChanged(scheduleTrackingLoad)
    const unsubscribeClickThrough = window.transcendence.focus.onClickThrough((enabled) => setSnapshot((current) => current ? { ...current, clickThrough: enabled } : current))
    return () => {
      active = false
      unsubscribeHud()
      unsubscribeGoogle()
      unsubscribeFocus()
      unsubscribeTracking()
      unsubscribeClickThrough()
      if (fullRefreshTimer) window.clearTimeout(fullRefreshTimer)
      if (trackingRefreshTimer) window.clearTimeout(trackingRefreshTimer)
    }
  }, [load, loadTracking])

  const resistanceClockActive = Boolean(resistancePrompt)
  const calendarClockActive = Boolean(snapshot?.calendar.current || snapshot?.calendar.next || calendarReminder || agendaOpen)

  useEffect(() => {
    const syncVisibleClock = (): void => { setTick(Date.now()) }
    document.addEventListener('visibilitychange', syncVisibleClock)
    window.addEventListener('focus', syncVisibleClock)
    // The live timer digits own their one-second repaint. The full HUD only
    // needs a one-second cadence for a resistance prompt, or a light calendar
    // refresh otherwise. Keeping this clock separate from data subscriptions
    // prevents a loaded snapshot from resubscribing and loading itself again.
    const tickInterval = resistanceClockActive ? 1_000 : calendarClockActive ? 30_000 : 0
    const timer = tickInterval ? window.setInterval(syncVisibleClock, tickInterval) : 0
    return () => {
      document.removeEventListener('visibilitychange', syncVisibleClock)
      window.removeEventListener('focus', syncVisibleClock)
      if (timer) window.clearInterval(timer)
    }
  }, [calendarClockActive, resistanceClockActive])

  useEffect(() => {
    if (!timeTrackingSettings?.watcherEnabled || timeTrackingSettings.trackingPaused) return
    // Live changes are event-driven. This is only a safety refresh for legacy
    // paths, and hidden HUDs should perform no expensive background rebuilds.
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load().catch(() => undefined)
    }, 90_000)
    return () => window.clearInterval(timer)
  }, [load, timeTrackingSettings?.trackingPaused, timeTrackingSettings?.watcherEnabled])

  const observedProgressionEnabled = hudProgression(snapshot)?.enabled
  const observedShowProgressionRail = snapshot?.preferences.showProgressionRail

  useLayoutEffect(() => {
    const root = hudRootRef.current
    const mode = standaloneTimer ? 'timer' : snapshot?.preferences.mode
    if (!root || !mode) return

    let animationFrame = 0
    let lastReport = ''
    let disposed = false

    const reportSize = (): void => {
      animationFrame = 0
      if (disposed || !root.isConnected) return

      const rootRect = root.getBoundingClientRect()
      const scrollBody = mode === 'expanded'
        ? root.querySelector<HTMLElement>('.hud-content')
        : mode === 'goals'
          ? root.querySelector<HTMLElement>('.hud-goals-glance-list')
          : mode === 'kpis'
            ? root.querySelector<HTMLElement>('.hud-kpis-glance-body')
            : undefined
      const hiddenOverflow = scrollBody ? Math.max(0, scrollBody.scrollHeight - scrollBody.clientHeight) : 0
      const windowScale = standaloneTimer ? 1 : clamp(Number(snapshot?.preferences.windowScale) || 1, HUD_WINDOW_SCALE_MIN, HUD_WINDOW_SCALE_MAX)
      // Width is user-controlled. Feeding scrollWidth back into the native
      // window created a positive resize loop: a one-pixel overflow widened
      // the viewport, which produced another one-pixel overflow on refresh.
      const width = Math.max(1, Math.ceil(rootRect.width / windowScale))
      const measuredHeight = mode === 'compact' || mode === 'timer'
        ? Math.max(rootRect.height, root.scrollHeight * windowScale)
        : rootRect.height + hiddenOverflow * windowScale
      const height = Math.max(1, Math.ceil(measuredHeight / windowScale))
      const reportKey = `${mode}:${width}:${height}`
      if (reportKey === lastReport) return
      lastReport = reportKey
      void window.transcendence.hud.fitContent({ mode, windowScale, width, height }).catch(() => {
        // Window fitting is progressive enhancement; the HUD remains fully usable at its current size.
      })
    }

    const scheduleReport = (): void => {
      if (animationFrame) window.cancelAnimationFrame(animationFrame)
      animationFrame = window.requestAnimationFrame(reportSize)
    }

    const resizeObserver = new ResizeObserver(scheduleReport)
    // A detail view can change scrollHeight without resizing a screen-capped
    // viewport. Observe content changes, not a polling loop or style mutations.
    const contentObserver = new MutationObserver(scheduleReport)
    const kpiBody = root.querySelector('.hud-kpis-glance-body')
    if (kpiBody) contentObserver.observe(kpiBody, { childList: true, subtree: true, characterData: true })
    resizeObserver.observe(root)
    root.querySelectorAll<HTMLElement>('.hud-content, .hud-goals-glance-list, .hud-kpis-glance-body, .hud-kpis-glance-grid, .hud-kpi-overview, .hud-kpi-overview-detail, .hud-resistance-panel, .hud-resistance-continue-panel, .hud-identity-panel, .morning-routine, .morning-scroll, .hud-why-panel, .hud-penalty-panel, .hud-finance-history-panel, .hud-priority-tasks-panel, .hud-timer-projects-panel, .hud-rewards-panel, .hud-areas-panel, .hud-calendar-reminder, .hud-timer-context-menu, .hud-mini-context, .hud-completion-review').forEach((element) => resizeObserver.observe(element))
    window.addEventListener('resize', scheduleReport)
    void document.fonts?.ready.then(scheduleReport)
    scheduleReport()

    return () => {
      disposed = true
      if (animationFrame) window.cancelAnimationFrame(animationFrame)
      resizeObserver.disconnect()
      contentObserver.disconnect()
      window.removeEventListener('resize', scheduleReport)
    }
  }, [agendaOpen, calendarReminder?.key, conquerOpen, financeOpen, identityOpen, notice, observedProgressionEnabled, observedShowProgressionRail, penaltyOpen, priorityTasksOpen, resistanceError, resistanceOpen, resistancePrompt?.resistanceId, sleepEditorOpen, snapshot?.focus.active?.priorityTaskKey, snapshot?.focus.pendingCompletionReview?.id, snapshot?.preferences.fontScale, snapshot?.preferences.mode, snapshot?.preferences.pinnedRewardIds.length, snapshot?.preferences.showHealthRail, snapshot?.preferences.windowScale, snapshot?.rewards.length, standaloneTimer, tab, timerMenuOpen, timerNotes, timerNotesOpen, timerProjectsOpen, trackingGlanceKpis, whyOpen, morningOpen, kpiSummaryView])

  const perform = useCallback(async (key: string, action: () => Promise<unknown>): Promise<void> => {
    setBusy(key)
    setNotice('')
    try {
      await action()
      await load()
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'That action did not complete.')
    } finally {
      setBusy('')
    }
  }, [load])

  const dismissAgenda = useCallback((): void => {
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    if (agendaReturnMode) void perform(`mode-${agendaReturnMode}`, () => window.transcendence.hud.setMode(agendaReturnMode))
  }, [agendaReturnMode, perform])

  const dismissResistance = useCallback((): void => {
    const returnMode = resistanceReturnMode
    setResistanceOpen(false)
    setResistanceReturnMode(null)
    setResistanceError('')
    if (returnMode && returnMode !== 'compact') {
      void perform(`mode-${returnMode}`, () => window.transcendence.hud.setMode(returnMode))
    }
  }, [perform, resistanceReturnMode])

  const visibleResistancePrompt = resistancePrompt
    && snapshot?.focus.active?.id === resistancePrompt.focusSessionId
    ? resistancePrompt
    : undefined

  useEffect(() => {
    if (!agendaOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      dismissAgenda()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [agendaOpen, dismissAgenda])

  useEffect(() => {
    if (!resistanceOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      dismissResistance()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [dismissResistance, resistanceOpen])

  useEffect(() => {
    if (!identityOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setIdentityOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [identityOpen])

  useEffect(() => {
    if (!whyOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setWhyOpen(false)
    setMorningOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [whyOpen])

  useEffect(() => {
    if (!penaltyOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setPenaltyOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [penaltyOpen])

  useEffect(() => {
    if (!priorityTasksOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setPriorityTasksOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [priorityTasksOpen])

  useEffect(() => {
    if (!timerProjectsOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setTimerProjectsOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [timerProjectsOpen])

  useEffect(() => {
    if (!financeOpen) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setFinanceOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [financeOpen])

  useEffect(() => {
    if (!snapshot) return
    let cancelled = false
    const updateCalendarReminder = (next: Parameters<typeof setCalendarReminder>[0]): void => {
      queueMicrotask(() => {
        if (!cancelled) setCalendarReminder(next)
      })
    }
    const trackingState = timeTracking?.trackingStatus.state
    const working = snapshot.focus.active != null || trackingState === 'auto_tracking' || trackingState === 'detecting'
    const current = snapshot.calendar.current

    if (!current || current.allDay) {
      if (!working) {
        pendingCalendarReminderRef.current = undefined
        updateCalendarReminder((visible) => visible && visible.current.id !== current?.id ? undefined : visible)
      }
      return () => { cancelled = true }
    }

    const key = `${current.id}:${current.start}`
    const next = snapshot.calendar.next?.id !== current.id
      ? snapshot.calendar.next ?? undefined
      : snapshot.calendar.agenda
        .filter((event) => event.id !== current.id && Date.parse(event.start) >= Date.parse(current.end))
        .sort((left, right) => Date.parse(left.start) - Date.parse(right.start))[0]
    const reminder: CalendarReminder = { key, current, next, queued: false }

    if (working) {
      if (!dismissedCalendarReminderKeysRef.current.has(key)) pendingCalendarReminderRef.current = reminder
      updateCalendarReminder((visible) => {
        if (!visible) return visible
        if (visible.key === key) pendingCalendarReminderRef.current = { ...visible, queued: true }
        return undefined
      })
      return () => { cancelled = true }
    }

    const pending = pendingCalendarReminderRef.current
    pendingCalendarReminderRef.current = undefined
    if (pending?.key === key && !dismissedCalendarReminderKeysRef.current.has(key)) {
      presentedCalendarReminderKeysRef.current.add(key)
      updateCalendarReminder({ ...pending, current, next, queued: true })
      return () => { cancelled = true }
    }
    if (dismissedCalendarReminderKeysRef.current.has(key) || presentedCalendarReminderKeysRef.current.has(key)) return () => { cancelled = true }
    presentedCalendarReminderKeysRef.current.add(key)
    updateCalendarReminder(reminder)
    return () => { cancelled = true }
  }, [snapshot, timeTracking?.trackingStatus.state])

  useEffect(() => {
    if (!calendarReminder) return
    const key = calendarReminder.key
    const timeout = window.setTimeout(() => {
      dismissedCalendarReminderKeysRef.current.add(key)
      setCalendarReminder((visible) => visible?.key === key ? undefined : visible)
    }, 30_000)
    return () => window.clearTimeout(timeout)
  }, [calendarReminder])

  useEffect(() => {
    if (!visibleResistancePrompt) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setResistancePrompt(undefined)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [visibleResistancePrompt])

  useEffect(() => {
    if (!timerMenuOpen) return
    const dismiss = (event: PointerEvent): void => {
      const target = event.target
      if (target instanceof Element && target.closest('.hud-timer-context-menu, .hud-compact-focus, .hud-mini-timer')) return
      setTimerMenuOpen(false)
    }
    const dismissOnEscape = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') setTimerMenuOpen(false)
    }
    window.addEventListener('pointerdown', dismiss)
    window.addEventListener('keydown', dismissOnEscape)
    return () => {
      window.removeEventListener('pointerdown', dismiss)
      window.removeEventListener('keydown', dismissOnEscape)
    }
  }, [timerMenuOpen])

  useEffect(() => {
    if (!standaloneTimer) return
    const audio = new Audio()
    audio.preload = 'metadata'
    soundtrackAudioRef.current = audio
    const handleEnded = (): void => { void window.transcendence.soundtrack.next() }
    const handleError = (): void => {
      if (!soundtrackTrackIdRef.current) return
      setSoundtrackError('This MP3 could not be played. Re-add it if the file moved.')
      void window.transcendence.soundtrack.setPlaying(false)
    }
    audio.addEventListener('ended', handleEnded)
    audio.addEventListener('error', handleError)
    void window.transcendence.soundtrack.state().then(setSoundtrack)
    const unsubscribe = window.transcendence.soundtrack.onChanged((state) => {
      setSoundtrack(state)
      setSoundtrackError('')
    })
    return () => {
      unsubscribe()
      audio.pause()
      audio.removeAttribute('src')
      audio.load()
      audio.removeEventListener('ended', handleEnded)
      audio.removeEventListener('error', handleError)
      soundtrackAudioRef.current = null
      soundtrackTrackIdRef.current = null
    }
  }, [standaloneTimer])

  useEffect(() => {
    if (!standaloneTimer || !soundtrackAudioRef.current || !soundtrack) return
    const audio = soundtrackAudioRef.current
    const track = soundtrack.tracks.find((item) => item.id === soundtrack.currentTrackId)
    audio.volume = soundtrack.volume
    if (!track || !track.available) {
      audio.pause()
      return
    }
    if (soundtrackTrackIdRef.current !== track.id) {
      audio.pause()
      soundtrackTrackIdRef.current = track.id
      audio.src = track.streamUrl
      audio.load()
    }
    if (soundtrack.playing) {
      void audio.play().catch(() => {
        setSoundtrackError('Playback was blocked. Press play once more.')
        void window.transcendence.soundtrack.setPlaying(false)
      })
    } else {
      audio.pause()
    }
  }, [soundtrack, standaloneTimer])

  if (!snapshot) return <div ref={hudRootRef} data-hud-content-root data-ui-theme={uiTheme} data-god-mode-theme={godModeTheme} className="focus-hud focus-hud--loading"><span>Transcendence</span><strong>{notice || 'Loading HUD…'}</strong></div>

  const hudSnapshot = standaloneTimer
    ? { ...snapshot, clickThrough: false, preferences: { ...snapshot.preferences, mode: 'timer' as const, windowScale: 1 } }
    : snapshot
  const preferences = hudSnapshot.preferences
  const sleepPreviewMinutes = sleepDraft ? (() => {
    const elapsed = Math.round((new Date(sleepDraft.wakeTime).getTime() - new Date(sleepDraft.bedtime).getTime()) / 60_000)
    const awake = Math.round((Number(sleepDraft.awakeHours) || 0) * 60)
    return Number.isFinite(elapsed) && elapsed > awake ? elapsed - awake : null
  })() : null
  const selectedTimerArea = snapshot.areas.find((area) => area.id === preferences.timerAreaId) ?? snapshot.areas.find((area) => area.kind === 'work') ?? snapshot.areas[0]
  const selectedAreaMetricIds = new Set(selectedTimerArea?.metricIds ?? [])
  const selectedAreaMetrics = snapshot.availableKpis.filter((kpi) => selectedAreaMetricIds.has(kpi.metricId) && kpi.editable)
  const otherCompletionMetrics = snapshot.availableKpis.filter((kpi) => kpi.editable && !selectedAreaMetricIds.has(kpi.metricId))
  const pendingCompletionReview = snapshot.focus.pendingCompletionReview
  const pendingCompletionMetricIds = pendingCompletionReview ? [...new Set([
    ...(Array.isArray(pendingCompletionReview.completionMetricIds) ? pendingCompletionReview.completionMetricIds : []),
    pendingCompletionReview.completionMetricId
  ].map((value) => String(value ?? '').trim()).filter(Boolean))] : []
  const pendingCompletionMetrics = pendingCompletionMetricIds
    .map((metricId) => snapshot.availableKpis.find((kpi) => kpi.metricId === metricId))
    .filter((kpi): kpi is HudKpi => Boolean(kpi))
  const workArea = snapshot.areas.find((area) => area.kind === 'work')
  const progression = hudProgression(snapshot)
  const showProgressionRail = preferences.showProgressionRail !== false
  const showHealthRail = preferences.showHealthRail !== false
  const rewardSoundsEnabled = preferences.rewardSoundsEnabled !== false
  const progressionRailVisible = Boolean(showProgressionRail && progression?.enabled)
  const fontScale = clamp(Number(preferences.fontScale) || 1, HUD_FONT_SCALE_MIN, HUD_FONT_SCALE_MAX)
  const windowScale = clamp(Number(preferences.windowScale) || 1, HUD_WINDOW_SCALE_MIN, HUD_WINDOW_SCALE_MAX)
  const activeFocus = snapshot.focus.active
  const activeTimerArea = activeFocus
    ? snapshot.areas.find((area) => area.id === String(activeFocus.areaId ?? 'area_work'))
    : undefined
  const activeIsNonWorkArea = Boolean(activeTimerArea && activeTimerArea.kind !== 'work')
  const activeIsGodMode = activeFocus?.godMode === true
  const universalGodModeActive = snapshot.universalGodMode?.active === true
  const godModeActive = activeIsGodMode || universalGodModeActive
  const activeIsAutomatic = activeFocus?.automatic === true
  const activeIsManual = activeFocus != null && !activeIsAutomatic
  const activeStatus = String(activeFocus?.status ?? 'idle')
  const compactActionsRestricted = activeStatus === 'running'
  const generatedAt = Date.parse(snapshot.generatedAt)
  const elapsedBaseSeconds = Number(activeFocus?.elapsedSeconds ?? 0)
  const targetMinutes = Number(activeFocus?.targetMinutes ?? 0)
  const activeTimerStyle = activeFocus?.timerStyle === 'countdown' || activeFocus?.timerStyle === 'stopwatch'
    ? activeFocus.timerStyle
    : preferences.timerMode === 'production' ? 'countdown' : 'stopwatch'
  const trackingState = timeTracking?.trackingStatus.state
  const detectionSeconds = Number(timeTracking?.trackingStatus.detectionSeconds ?? 0)
  const activeTimerProps = {
    baseSeconds: elapsedBaseSeconds,
    observedAt: generatedAt,
    running: activeStatus === 'running',
    countdownSeconds: activeTimerStyle === 'countdown' && targetMinutes ? targetMinutes * 60 : undefined
  }
  const compactTimerProps = !activeFocus && trackingState === 'detecting'
    ? { baseSeconds: detectionSeconds, observedAt: trackingObservedAt, running: true }
    : activeTimerProps
  const focusLabel = activeStatus === 'running' ? 'Tracking' : activeStatus === 'paused' ? 'Paused' : 'Ready'
  const currentEvent = snapshot.calendar.current ?? snapshot.calendar.next
  const currentEventKind = snapshot.calendar.current ? 'Now' : snapshot.calendar.next ? 'Next' : 'Calendar'
  const inputGoalsById = new Map(snapshot.goals.map((goal) => [goal.id, goal]))
  const selectedInputGoalIds = preferences.pinnedInputGoalIds.filter((id) => inputGoalsById.has(id)).slice(0, HUD_INPUT_GOAL_LIMIT)
  const visibleGoals = preferences.pinnedInputGoalIds.length
    ? preferences.pinnedInputGoalIds
      .map((id) => inputGoalsById.get(id))
      .filter((goal): goal is HudSnapshot['goals'][number] => goal != null)
      .slice(0, HUD_INPUT_GOAL_LIMIT)
    : snapshot.goals.slice(0, 5)
  const visibleGoalIds = new Set(visibleGoals.map((goal) => goal.id))
  const automaticInputGoalIds = snapshot.goals.slice(0, HUD_INPUT_GOAL_LIMIT).map((goal) => goal.id)
  const inputGoalOptions = [
    ...visibleGoals,
    ...snapshot.goals.filter((goal) => !visibleGoalIds.has(goal.id))
  ]
  const resistanceGoal = snapshot.goals.find((goal) => goal.id === resistanceGoalId)
  const resistanceGoalMetrics = resistanceGoal?.drivers.filter((driver) => driver.kind === 'metric') ?? []
  const primaryInputGoal = visibleGoals[0]
  const identityOptions = snapshot.identities ?? []
  const pinnedIdentityVoteIds = preferences.pinnedIdentityVoteIds ?? []
  const identityById = new Map(identityOptions.map((identity) => [identity.id, identity]))
  const automaticIdentityVoteIds = identityOptions.slice(0, 3).map((identity) => identity.id)
  const selectedIdentityVoteIds = pinnedIdentityVoteIds.filter((id) => identityById.has(id))
  const visibleIdentities = pinnedIdentityVoteIds.length
    ? selectedIdentityVoteIds.map((id) => identityById.get(id)).filter((identity): identity is HudSnapshot['identities'][number] => identity != null)
    : identityOptions.slice(0, 3)
  const visibleIdentityIds = new Set(visibleIdentities.map((identity) => identity.id))
  const rewardOptions = snapshot.rewards ?? []
  const rewardById = new Map(rewardOptions.map((reward) => [reward.id, reward]))
  const pinnedRewards = (preferences.pinnedRewardIds ?? [])
    .map((id) => rewardById.get(id))
    .filter((reward): reward is RewardCatalogItem => reward != null)
  const targetReward = preferences.targetRewardId ? rewardById.get(preferences.targetRewardId) : undefined
  const showRewardValues = preferences.showRewardValues !== false
  const hiddenCalendarTaskKeySet = new Set(hiddenCalendarTaskKeys)
  const calendarTaskOrderIndex = new Map(calendarTaskOrder.map((key, index) => [key, index]))
  const allCalendarPriorityTasks = (snapshot.calendar.priorities ?? snapshot.calendar.agenda)
    .map((event): HudCalendarTask | undefined => {
      const priority = calendarTaskPriorityOverrides[calendarTaskKey(event)] ?? calendarTaskPriority(event)
      const remoteDone = /\s+\(done\)\s*$/i.test(event.title)
      const optimisticDone = calendarTaskDoneOverrides[calendarTaskKey(event)]
      return priority ? { ...event, priority, done: optimisticDone ?? remoteDone } : undefined
    })
    .filter((event): event is HudCalendarTask => Boolean(event))
  const timedReplacements = timedCompanyEventReplacements(allCalendarPriorityTasks,
    planning.data?.workBlocks ?? [], planning.data?.tasks ?? [], companyDeviceId)
  const calendarPriorityTasks = allCalendarPriorityTasks.filter((event) => !timedReplacements.some(({ block }) =>
    matchesCalendarEventLink(event, block.calendarId, block.calendarEventId)))
  const taskForCalendar = (event: HudCalendarTask): EntityRecord | undefined => {
    if (event.plannerTaskId) return planning.data?.tasks.find((task) => task.id === event.plannerTaskId)
    const replacement = timedReplacements.find((item) => item.event.id === event.id && item.event.calendarId === event.calendarId)
    const block = replacement?.block ?? planning.data?.workBlocks.find((item) =>
      matchesCalendarEventLink(event, item.calendarId, item.calendarEventId))
    return planning.data?.tasks.find((task) => task.id === block?.taskId
      || matchesCalendarEventLink(event, task.calendarId, task.calendarEventId) || task.calendarEventKey === event.id)
  }
  const todayKey = localDateKey()
  const plannerPriorityTasks: HudCalendarTask[] = (planning.data?.tasks ?? []).flatMap((task) => {
    if (['Cancelled', 'Archived'].includes(String(task.status ?? ''))) return []
    const project = planning.data?.projects.find((item) => item.id === task.projectId)
    if (task.companyScope === 'company' && (!companyDeviceId || !companyAssignees(task, project).includes(companyDeviceId))) return []
    const scheduledValue = String(task.scheduledStart ?? '')
    const scheduledDay = scheduledValue.includes('T') ? localDateKey(new Date(scheduledValue)) : dateValueKey(scheduledValue)
    const dueToday = dateValueKey(task.deadline) === todayKey
    const block = task.companyScope === 'company' ? planning.data?.workBlocks.find((item) => item.taskId === task.id
      && item.assigneeDeviceId === companyDeviceId && localDateKey(new Date(String(item.start))) === todayKey) : undefined
    if (scheduledDay !== todayKey && !dueToday && !block) return []
    if (calendarPriorityTasks.some((event) => taskForCalendar(event)?.id === task.id)) return []
    const priority = ['mit', 'secondary', 'delegate'].includes(String(task.priority ?? '').toLowerCase())
      ? String(task.priority).toLowerCase() as HudCalendarTaskPriority : 'secondary'
    const start = block ? String(block.start) : scheduledDay === todayKey ? scheduledValue : todayKey
    const end = block ? String(block.end) : scheduledDay === todayKey ? String(task.scheduledEnd ?? addDateKeyDays(todayKey, 1)) : addDateKeyDays(todayKey, 1)
    const dueOnly = !block && scheduledDay !== todayKey
    const done = task.companyScope === 'company' && task.completionMode === 'everyone'
      ? Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(companyDeviceId)
      : task.status === 'Done'
    const event: HudCalendarTask = { id: task.id, calendarId: 'planner', title: String(task.title ?? ''), start, end, allDay: dueOnly || !start.includes('T'), priority, done: calendarTaskDoneOverrides[`planner:${task.id}`] ?? done, plannerTaskId: task.id, dueOnly }
    event.priority = calendarTaskPriorityOverrides[`planner:${task.id}`] ?? priority
    return [event]
  })
  const priorityTasks = [...calendarPriorityTasks, ...plannerPriorityTasks]
    .filter((event) => !hiddenCalendarTaskKeySet.has(calendarTaskKey(event)))
    .sort((left, right) => {
      const leftRank = planningOrder(taskForCalendar(left), `day:${todayKey}`)
      const rightRank = planningOrder(taskForCalendar(right), `day:${todayKey}`)
      if (leftRank !== undefined || rightRank !== undefined) return (leftRank ?? Number.MAX_SAFE_INTEGER) - (rightRank ?? Number.MAX_SAFE_INTEGER)
      const leftOrder = calendarTaskOrderIndex.get(calendarTaskKey(left))
      const rightOrder = calendarTaskOrderIndex.get(calendarTaskKey(right))
      if (leftOrder !== undefined || rightOrder !== undefined) return (leftOrder ?? Number.MAX_SAFE_INTEGER) - (rightOrder ?? Number.MAX_SAFE_INTEGER)
      return Date.parse(left.start) - Date.parse(right.start)
    })
  const selectablePriorityTasks = priorityTasks.filter((task) => !task.done)
  const selectedPriorityTask = selectablePriorityTasks.find((task) => calendarTaskKey(task) === selectedPriorityTaskKey)
  const selectedPriorityTaskTitle = selectedPriorityTask ? calendarTaskBaseTitle(selectedPriorityTask) : ''
  const selectedPlanningTask = planning.data?.tasks.find((task) => task.id === selectedPlanningTaskId)
  const companyPriorityTaskKeys = new Set(priorityTasks.filter((task) => taskForCalendar(task)?.companyScope === 'company').map(calendarTaskKey))
  const localPlannerTasks = (planning.data?.tasks ?? []).filter((task) =>
    !priorityTasks.some((event) => taskForCalendar(event)?.id === task.id)
    && (task.companyScope !== 'company' || Boolean(companyDeviceId && companyAssignees(task, planning.data?.projects.find((project) => project.id === task.projectId)).includes(companyDeviceId)))
    && (!['Done', 'Cancelled', 'Archived'].includes(String(task.status ?? '')) || task.id === selectedPlanningTaskId)
  ).slice(0, 80)
  const activePriorityTaskKey = String(activeFocus?.priorityTaskKey ?? '')
  const activePriorityTask = priorityTasks.find((task) => calendarTaskKey(task) === activePriorityTaskKey)
  const displayedPriorityTask = activeFocus ? activePriorityTask : selectedPriorityTask
  const displayedPlanningTask = activeFocus
    ? planning.data?.tasks.find((task) => task.id === String(activeFocus.taskId ?? ''))
    : selectedPlanningTask ?? (selectedPriorityTask ? taskForCalendar(selectedPriorityTask) : undefined)
  const displayedCompanyTask = displayedPlanningTask?.companyScope === 'company'
    || Boolean(displayedPriorityTask && taskForCalendar(displayedPriorityTask)?.companyScope === 'company')
  const displayedProject = planning.data?.projects.find((project) => project.id === String(displayedPlanningTask?.projectId ?? ''))
  const displayedPriorityTaskTitle = activeFocus
    ? String(activeFocus.priorityTaskTitle ?? '').trim() || (activePriorityTask ? calendarTaskBaseTitle(activePriorityTask) : '') || String(displayedPlanningTask?.title ?? '')
    : selectedPriorityTaskTitle || String(selectedPlanningTask?.title ?? '')
  const pickerPriorityTaskKey = activeFocus ? activePriorityTaskKey || (activeFocus.taskId ? `planner:${activeFocus.taskId}` : '') : selectedPriorityTask ? selectedPriorityTaskKey : selectedPlanningTask ? `planner:${selectedPlanningTask.id}` : ''
  const pickerPriorityTasks = activePriorityTask?.done
    ? [activePriorityTask, ...selectablePriorityTasks.filter((task) => calendarTaskKey(task) !== activePriorityTaskKey)]
    : selectablePriorityTasks
  const openPriorityTaskCount = priorityTasks.filter((task) => !task.done).length
  const compactMainBaseHeight = !resistanceOpen && !visibleResistancePrompt && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !priorityTasksOpen && preferences.showGoalMetrics && primaryInputGoal?.drivers.length
    ? 66
    : currentEvent
      ? 56
      : 44
  const progressionRailHeight = showHealthRail ? HUD_PROGRESSION_RAIL_HEIGHT : 12
  const compactStripBaseHeight = compactMainBaseHeight + (progressionRailVisible ? progressionRailHeight : 0)
  const hudStyle = {
    '--hud-font-scale': String(fontScale),
    '--hud-window-scale': String(windowScale),
    '--hud-compact-strip-height': `${Math.ceil(compactStripBaseHeight * Math.max(1, fontScale))}px`,
    '--hud-progression-rail-height': progressionRailVisible ? `${progressionRailHeight}px` : '0px',
    width: `${100 / windowScale}vw`,
    maxHeight: `${100 / windowScale}vh`,
    zoom: windowScale
  } as CSSProperties
  const availableKpisById = new Map(snapshot.availableKpis.map((kpi) => [kpi.metricId, kpi]))
  // Today/This week must come from the Output snapshot. Never fall back to the
  // full trackable pool; Tracker has its own independent allowlist below.
  const dailyPinned = snapshot.dailyKpis
  const weeklyPinned = snapshot.weeklyKpis
  const dailyKpiGroups = groupHudKpisByInputGoal(dailyPinned, snapshot.goals)
  const weeklyKpiGroups = groupHudKpisByInputGoal(weeklyPinned, snapshot.goals)
  const trackerKpis = snapshot.preferences.trackerMetricIds
    .map((id) => availableKpisById.get(id))
    .filter((kpi): kpi is HudKpi => kpi?.editable === true)
  const fitnessTrackerKpis = FITNESS_TRACKER_METRIC_IDS
    .map((id) => availableKpisById.get(id))
    .filter((kpi): kpi is HudKpi => kpi?.editable === true)
  const workoutKpi = availableKpisById.get('workout_done')
  const settingKpis = [...new Map(snapshot.availableKpis.filter((kpi) => kpi.editable && !BUILT_IN_FITNESS_METRIC_IDS.has(kpi.metricId)).map((kpi) => [kpi.metricId, kpi])).values()]
    .sort((a, b) => a.name.localeCompare(b.name))
  const workMetricOptions = [...new Map(snapshot.availableKpis
    .filter((kpi) => kpi.editable && ['number', 'duration_minutes'].includes(kpi.valueType))
    .map((kpi) => [kpi.metricId, kpi])).values()]
    .sort((a, b) => a.name.localeCompare(b.name))
  const hasEditableGlanceKpis = [...dailyPinned, ...weeklyPinned].some((kpi) => kpi.editable)
  const driveVacuum = snapshot.resistance.driveVacuum
  const driveWhyLines = (driveVacuum?.whyLines ?? []).map((line) => line.trim()).filter(Boolean)
  const resistanceWhyLines = [...driveWhyLines]
  if (!resistanceWhyLines.length && driveVacuum?.identityAtStake?.trim()) resistanceWhyLines.push(driveVacuum.identityAtStake.trim())
  if (!resistanceWhyLines.length && driveVacuum?.painIfUnchanged?.trim()) resistanceWhyLines.push(driveVacuum.painIfUnchanged.trim())
  const resistanceWhy = resistanceWhyLines.length ? resistanceWhyLines : ['Set your Why / Drive Vacuum in Transcendence OS.']
  const hudWhy = driveWhyLines.length ? driveWhyLines : ['Set your Why / Drive Vacuum in Transcendence OS.']
  const resistanceAnalytics = snapshot.resistance.analytics

  function setMode(mode: HudSnapshot['preferences']['mode']): void {
    setConquerOpen(false)
    if (standaloneTimer) {
      setTimerMenuOpen(false)
      setTimerProjectsOpen(false)
      void perform(`mode-${mode}`, async () => {
        const next = await window.transcendence.hud.setMode(mode)
        await window.transcendence.focus.showHud()
        return next
      })
      return
    }
    setIdentityOpen(false)
    setWhyOpen(false)
    setMorningOpen(false)
    setPenaltyOpen(false)
    setFinanceOpen(false)
    setPriorityTasksOpen(false)
    setTimerProjectsOpen(false)
    if (mode !== 'expanded') {
      setAgendaOpen(false)
      setAgendaReturnMode(null)
    }
    if (mode !== 'kpis') setTrackingGlanceKpis(false)
    void perform(`mode-${mode}`, () => window.transcendence.hud.setMode(mode))
  }

  function toggleConquerPanel(): void {
    setConquerOpen((open) => !open)
    setResistanceOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setMorningOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setTimerProjectsOpen(false)
    setAgendaOpen(false)
    setFinanceOpen(false)
    setTimerMenuOpen(false)
    setTimerNotesOpen(false)
  }

  function toggleResistanceLogger(): void {
    setConquerOpen(false)
    setMorningOpen(false)
    setFinanceOpen(false)
    if (resistanceOpen) {
      dismissResistance()
      return
    }
    setResistanceReturnMode(preferences.mode)
    setNotice('')
    setResistanceError('')
    setResistanceOpen(true)
    setResistancePrompt(undefined)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    if (preferences.mode !== 'compact') setMode('compact')
  }

  function defeatResistance(): void {
    const thought = resistanceThought.trim()
    if (!thought) {
      setResistanceError('Name the exact thought first.')
      return
    }
    if (!resistanceWhatNeedsDone.trim()) {
      setResistanceError('Write what needs to be done.')
      return
    }
    if (!resistanceGoalId) {
      setResistanceError('Choose the Input Goal this serves.')
      return
    }
    if (resistanceGoalMetrics.length && !resistanceMetricIds.length) {
      setResistanceError('Choose at least one linked metric.')
      return
    }
    if (!resistanceTwoMinuteAction.trim()) {
      setResistanceError('Break it down to a two-minute action you can start now.')
      return
    }
    const startOptions: FocusStartOptions | undefined = activeFocus ? undefined : {
      title: selectedPriorityTaskTitle || focusTitle.trim() || undefined,
      taskId: selectedPlanningTask?.id,
      priorityTaskKey: selectedPriorityTask ? calendarTaskKey(selectedPriorityTask) : undefined,
      priorityTaskTitle: selectedPriorityTaskTitle || undefined,
      labelId: focusLabelId || undefined,
      targetMinutes: Number(focusTarget) || undefined,
      mode: preferences.timerMode,
      areaId: selectedTimerArea?.id,
      timerStyle: timerMenuMode,
      completionMetricIds: completionMetricIds.length ? completionMetricIds : undefined,
      godMode: focusGodMode
    }
    if (startOptions?.godMode && (!timeTrackingSettings?.watcherEnabled || (timeTrackingSettings.nonFocusLabelIds?.length ?? 0) === 0)) {
      setResistanceError('God Mode needs activity tracking and a Non-Focus Category.')
      return
    }
    if (startOptions?.godMode && !window.confirm('Start GOD MODE? Every Non-Focus Category is blocked immediately. There is no pause, snooze, or allow; only Stop or Complete ends it.')) return

    const returnMode = resistanceReturnMode
    setBusy('resistance')
    setResistanceError('')
    void (async () => {
      try {
        const result = await window.transcendence.hud.defeatResistance({
          thought,
          resistanceType,
          whatNeedsDone: resistanceWhatNeedsDone.trim(),
          inputGoalId: resistanceGoalId,
          metricIds: resistanceMetricIds,
          twoMinuteAction: resistanceTwoMinuteAction.trim(),
          startOptions,
          mutationId: crypto.randomUUID()
        })
        const openedAt = Date.now()
        setSnapshot(result.snapshot)
        setTick(openedAt)
        setResistancePrompt({
          resistanceId: result.resistanceId,
          focusSessionId: result.focusSessionId,
          expiresAt: openedAt + (resistanceMetricIds.length ? METRIC_RESISTANCE_PROMPT_DURATION_MS : RESISTANCE_PROMPT_DURATION_MS),
          twoMinuteAction: result.twoMinuteAction
        })
        setResistanceThought('')
        setResistanceWhatNeedsDone('')
        setResistanceGoalId('')
        setResistanceMetricIds([])
        setResistanceTwoMinuteAction('')
        setResistanceOpen(false)
        setResistanceReturnMode(null)
        setFocusGodMode(false)
        if (returnMode && returnMode !== 'compact') setResistanceReturnMode(returnMode)
      } catch (error) {
        setResistanceError(error instanceof Error ? error.message : 'Could not start the resistance rep.')
      } finally {
        setBusy('')
      }
    })()
  }

  function feelResistance(): void {
    if (!activeFocus || activeStatus !== 'running' || busy) return
    setBusy('resistance-felt')
    setNotice('')
    setResistanceError('')
    setResistanceOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    void (async () => {
      try {
        const result = await window.transcendence.hud.feelResistance({ mutationId: crypto.randomUUID() })
        const openedAt = Date.now()
        setSnapshot(result.snapshot)
        setTick(openedAt)
        setResistancePrompt({
          resistanceId: result.resistanceId,
          focusSessionId: result.focusSessionId,
          expiresAt: openedAt + RESISTANCE_PROMPT_DURATION_MS,
          twoMinuteAction: result.twoMinuteAction
        })
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'Could not record this resistance encounter.')
      } finally {
        setBusy('')
      }
    })()
  }

  function continueAfterResistance(): void {
    if (!visibleResistancePrompt || busy) return
    const returnMode = resistanceReturnMode
    setBusy('resistance-continue')
    setNotice('')
    void (async () => {
      try {
        const next = await window.transcendence.hud.continueResistance({
          resistanceId: visibleResistancePrompt.resistanceId,
          mutationId: crypto.randomUUID()
        })
        setSnapshot(next)
        setResistancePrompt(undefined)
        setResistanceVerificationMessage('PROVING · KEEP WORKING')
        setResistanceReturnMode(null)
        if (returnMode && returnMode !== 'compact') await window.transcendence.hud.setMode(returnMode)
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'Could not complete this resistance rep.')
      } finally {
        setBusy('')
      }
    })()
  }

  function giveUpResistance(): void {
    if (!visibleResistancePrompt || busy) return
    const returnMode = resistanceReturnMode
    setBusy('resistance-give-up')
    setNotice('')
    void (async () => {
      try {
        const next = await window.transcendence.hud.failResistance({
          resistanceId: visibleResistancePrompt.resistanceId,
          mutationId: crypto.randomUUID()
        })
        setSnapshot(next)
        setResistancePrompt(undefined)
        setResistanceReturnMode(null)
        if (returnMode && returnMode !== 'compact') await window.transcendence.hud.setMode(returnMode)
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'Could not mark this resistance failed.')
      } finally {
        setBusy('')
      }
    })()
  }

  function openAgenda(): void {
    setConquerOpen(false)
    setFinanceOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(true)
    setTab('overview')
    if (preferences.mode !== 'expanded') {
      setAgendaReturnMode(preferences.mode)
      void perform('mode-expanded', () => window.transcendence.hud.setMode('expanded'))
    }
  }

  function openTab(nextTab: HudTab): void {
    setFinanceOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTab(nextTab)
  }

  function dismissCalendarReminder(): void {
    if (calendarReminder) dismissedCalendarReminderKeysRef.current.add(calendarReminder.key)
    setCalendarReminder(undefined)
  }

  function openCalendarReminderAgenda(): void {
    dismissCalendarReminder()
    openAgenda()
  }

  function setPreference(patch: Partial<HudSnapshot['preferences']>): void {
    // Window scale is applied natively first so the renderer never measures a new zoom inside old bounds.
    if (patch.windowScale === undefined) {
      setSnapshot((current) => current ? { ...current, preferences: { ...current.preferences, ...patch } } : current)
    }
    void perform('preferences', () => window.transcendence.hud.setPreferences(patch))
  }

  function selectFocusKind(areaId: string, mode: 'focus' | 'production'): void {
    setCompletionMetricIds([])
    const nextArea = hudSnapshot.areas.find((area) => area.id === areaId)
    if (nextArea?.kind !== 'work') {
      setSelectedPriorityTaskKey('')
      setSelectedPlanningTaskId('')
    }
    setPreference({ timerAreaId: areaId, timerMode: mode })
    setFocusKindMenuOpen(false)
  }

  function selectPriorityTask(taskKey: string): void {
    if (taskKey.startsWith('planner:')) {
      const task = planning.data?.tasks.find((candidate) => candidate.id === taskKey.slice('planner:'.length))
      setSelectedPriorityTaskKey('')
      setSelectedPlanningTaskId(task?.id ?? '')
      if (task) setFocusTitle(String(task.title))
      return
    }
    setSelectedPriorityTaskKey(taskKey)
    const task = selectablePriorityTasks.find((candidate) => calendarTaskKey(candidate) === taskKey)
    setSelectedPlanningTaskId(task ? taskForCalendar(task)?.id ?? '' : '')
    if (task) setFocusTitle(calendarTaskBaseTitle(task))
  }

  function assignPriorityTask(taskKey: string): void {
    if (!activeFocus) {
      selectPriorityTask(taskKey)
      return
    }
    if (taskKey.startsWith('planner:')) {
      const task = planning.data?.tasks.find((candidate) => candidate.id === taskKey.slice('planner:'.length))
      void perform('focus-priority', async () => {
        const state = await window.transcendence.focus.assignTask(task?.id)
        await window.transcendence.focus.assignPriorityTask(undefined, undefined)
        setSelectedPriorityTaskKey('')
        setSelectedPlanningTaskId(task?.id ?? '')
        return state
      })
      return
    }
    const task = priorityTasks.find((candidate) => calendarTaskKey(candidate) === taskKey)
    const linked = task ? taskForCalendar(task) : undefined
    void perform('focus-priority', async () => {
      await window.transcendence.focus.assignTask(linked?.id)
      const state = await window.transcendence.focus.assignPriorityTask(
        task ? calendarTaskKey(task) : undefined,
        task ? calendarTaskBaseTitle(task) : undefined
      )
      setSelectedPriorityTaskKey(taskKey)
      setSelectedPlanningTaskId(linked?.id ?? '')
      return state
    })
  }

  function updateTimerNotes(value: string): void {
    const next = value.slice(0, 2_000)
    setTimerNotes(next)
    try { localStorage.setItem(HUD_TIMER_NOTES_KEY, next) } catch { /* Persistent notes remain usable for this window. */ }
  }

  function setDisplayScale(key: 'windowScale' | 'fontScale', value: number): void {
    const minimum = key === 'windowScale' ? HUD_WINDOW_SCALE_MIN : HUD_FONT_SCALE_MIN
    const maximum = key === 'windowScale' ? HUD_WINDOW_SCALE_MAX : HUD_FONT_SCALE_MAX
    setPreference({ [key]: Math.round(clamp(value, minimum, maximum) * 100) / 100 })
  }

  function toggleTimer(): void {
    if (!activeFocus) {
      const options: FocusStartOptions = {
        title: selectedPriorityTaskTitle || focusTitle.trim() || undefined,
        taskId: selectedPlanningTask?.id,
        priorityTaskKey: selectedPriorityTask ? calendarTaskKey(selectedPriorityTask) : undefined,
        priorityTaskTitle: selectedPriorityTaskTitle || undefined,
        labelId: focusLabelId || undefined,
        targetMinutes: Number(focusTarget) || undefined,
        mode: preferences.timerMode,
        areaId: selectedTimerArea?.id,
        ...(selectedTimerArea?.kind !== 'work' ? { timerStyle: timerMenuMode } : {}),
        completionMetricIds: completionMetricIds.length ? completionMetricIds : undefined,
        godMode: focusGodMode
      }
      startManualFocus(options)
    } else if (activeFocus.godMode) {
      setNotice('GOD MODE cannot be paused. Use Stop or Complete.')
    } else if (activeStatus === 'running') {
      void perform('focus', () => window.transcendence.focus.pause())
    } else {
      void perform('focus', () => window.transcendence.focus.resume())
    }
  }

  function startHudTimer(timerStyle: 'stopwatch' | 'countdown', minutes?: number): void {
    const timedMinutes = minutes == null ? undefined : Math.round(clamp(Number(minutes) || 0, 1, 24 * 60))
    if (minutes != null && !timedMinutes) {
      setNotice('Choose a timer between 1 minute and 24 hours.')
      return
    }
    setTimerMenuOpen(false)
    if (timedMinutes) setFocusTarget(String(timedMinutes))
    startManualFocus({
      title: selectedPriorityTaskTitle || focusTitle.trim() || undefined,
      taskId: selectedPlanningTask?.id,
      priorityTaskKey: selectedPriorityTask ? calendarTaskKey(selectedPriorityTask) : undefined,
      priorityTaskTitle: selectedPriorityTaskTitle || undefined,
      labelId: focusLabelId || undefined,
      targetMinutes: timedMinutes,
      mode: preferences.timerMode,
      areaId: selectedTimerArea?.id,
      completionMetricIds: completionMetricIds.length ? completionMetricIds : undefined,
      timerStyle,
      godMode: focusGodMode
    })
  }

  function extendCountdown(minutes: 5 | 10): void {
    void perform(`focus-extend-${minutes}`, () => window.transcendence.focus.extend(minutes))
  }

  function saveDetectingDelay(value: number): void {
    if (!timeTrackingSettings) return
    const seconds = Math.round(clamp(Number(value) || 1, 1, 1800))
    setTimeTrackingSettings((current) => current ? { ...current, autoStartThresholdSeconds: seconds } : current)
    void perform('detecting-delay', async () => {
      const updated = await window.transcendence.timeTracking.setSettings({ autoStartThresholdSeconds: seconds })
      setTimeTrackingSettings(updated)
      await loadTracking()
    })
  }

  function saveAutomaticCountdown(patch: Pick<Partial<TimeTrackingSettings>, 'automaticCountdownEnabled' | 'automaticCountdownMinutes'>): void {
    if (!timeTrackingSettings) return
    const normalized = {
      ...patch,
      ...(patch.automaticCountdownMinutes === undefined ? {} : { automaticCountdownMinutes: Math.round(clamp(Number(patch.automaticCountdownMinutes) || 1, 1, 1440)) })
    }
    setTimeTrackingSettings((current) => current ? { ...current, ...normalized } : current)
    void perform('automatic-countdown', async () => {
      const updated = await window.transcendence.timeTracking.setSettings(normalized)
      setTimeTrackingSettings(updated)
      await loadTracking()
    })
  }

  function startManualFocus(options: FocusStartOptions): void {
    if (options.godMode && (!timeTrackingSettings?.watcherEnabled || (timeTrackingSettings.nonFocusLabelIds?.length ?? 0) === 0)) {
      setNotice('God Mode needs activity tracking and at least one Non-Focus Category.')
      return
    }
    if (options.godMode && !window.confirm('Start GOD MODE? Every Non-Focus Category is blocked immediately. There is no pause, snooze, or allow; only Stop or Complete ends it.')) return
    void perform('focus', async () => { await window.transcendence.focus.start(options); setFocusGodMode(false); setFocusTitle('') })
  }

  function toggleGlobalTracking(): void {
    if (!timeTrackingSettings) return
    void perform('tracking-state', () => window.transcendence.timeTracking.setSettings({ trackingPaused: !timeTrackingSettings.trackingPaused }))
  }

  function setMetric(kpi: HudKpi, value: number): void {
    const safeValue = Number.isFinite(value) ? value : 0
    setMetricDrafts((current) => ({ ...current, [kpi.metricId]: String(safeValue) }))
    void perform(`metric-${kpi.metricId}`, async () => {
      await window.transcendence.hud.setMetric({ metricId: kpi.metricId, operation: 'set', value: kpiDailyValueFromEditor(kpi, safeValue), mutationId: crypto.randomUUID() })
      setMetricDrafts((current) => {
        const next = { ...current }
        delete next[kpi.metricId]
        return next
      })
    })
  }

  function incrementMetric(kpi: HudKpi, delta: number): void {
    void perform(`metric-${kpi.metricId}`, () => window.transcendence.hud.setMetric({
      metricId: kpi.metricId,
      operation: 'increment',
      value: delta,
      mutationId: crypto.randomUUID()
    }))
  }

  function openSleepEditor(): void {
    if (!snapshot) return
    setSleepDraft(hudSleepDraft(snapshot.sleep))
    setSleepEditorOpen(true)
  }

  function setSleepField(key: keyof HudSleepDraft, value: string): void {
    setSleepDraft((current) => current ? { ...current, [key]: value } : current)
  }

  function saveHudSleep(): void {
    if (!sleepDraft) return
    const optional = (value: string): number | null => value.trim() === '' ? null : Number(value)
    void perform('sleep-save', async () => {
      await window.transcendence.sleep.save({
        id: snapshot?.sleep.current?.date === sleepDraft.date ? snapshot.sleep.current.id : undefined,
        date: sleepDraft.date,
        bedtime: sleepDraft.bedtime,
        wakeTime: sleepDraft.wakeTime,
        awakeMinutes: optional(sleepDraft.awakeHours) == null ? null : Number(sleepDraft.awakeHours) * 60,
        sleepScore: optional(sleepDraft.sleepScore),
        remMinutes: optional(sleepDraft.remHours) == null ? null : Number(sleepDraft.remHours) * 60,
        deepMinutes: optional(sleepDraft.deepHours) == null ? null : Number(sleepDraft.deepHours) * 60,
        awakenings: optional(sleepDraft.awakenings),
        notes: snapshot?.sleep.current?.date === sleepDraft.date ? snapshot.sleep.current.notes : ''
      })
      setSleepEditorOpen(false)
      setSleepDraft(undefined)
    })
  }

  function toggleTrackerMetric(kpi: HudKpi): void {
    const current = preferences.trackerMetricIds
    setPreference({ trackerMetricIds: current.includes(kpi.metricId)
      ? current.filter((id) => id !== kpi.metricId)
      : [...current, kpi.metricId] })
  }

  function endExecutionWeek(): void {
    if (!window.confirm('End and freeze this execution week now? It will be saved even below 100%.')) return
    void perform('end-week', () => window.transcendence.performance.endWeek())
  }

  function toggleInputGoal(goalId: string): void {
    const current = preferences.pinnedInputGoalIds.length ? selectedInputGoalIds : automaticInputGoalIds
    if (current.includes(goalId)) {
      const next = current.filter((id) => id !== goalId)
      setPreference({ pinnedInputGoalIds: next })
      return
    }
    if (current.length >= HUD_INPUT_GOAL_LIMIT) {
      setNotice(`Choose up to ${HUD_INPUT_GOAL_LIMIT} Input Goals. Hide one before adding another.`)
      return
    }
    setPreference({ pinnedInputGoalIds: [...current, goalId] })
  }

  function toggleIdentity(identityId: string): void {
    const current = pinnedIdentityVoteIds.length ? selectedIdentityVoteIds : automaticIdentityVoteIds
    setPreference({ pinnedIdentityVoteIds: current.includes(identityId)
      ? current.filter((id) => id !== identityId)
      : [...current, identityId] })
  }

  function toggleIdentityPanel(): void {
    setConquerOpen(false)
    setMorningOpen(false)
    setFinanceOpen(false)
    setIdentityOpen((current) => !current)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    if (resistanceOpen) dismissResistance()
  }

  function toggleWhyPanel(): void {
    setConquerOpen(false)
    setMorningOpen(false)
    setFinanceOpen(false)
    setWhyOpen((current) => !current)
    setIdentityOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    if (resistanceOpen) dismissResistance()
  }

  function toggleMorningPanel(): void {
    setConquerOpen(false)
    setMorningOpen((current) => !current)
    setFinanceOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    if (resistanceOpen) dismissResistance()
  }

  function togglePenaltyPanel(): void {
    setConquerOpen(false)
    setMorningOpen(false)
    setFinanceOpen(false)
    setPenaltyOpen((current) => !current)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    if (resistanceOpen) dismissResistance()
  }

  function togglePriorityTasksPanel(): void {
    setConquerOpen(false)
    setMorningOpen(false)
    setFinanceOpen(false)
    setPriorityTasksOpen((current) => !current)
    setTimerProjectsOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    setTimerMenuOpen(false)
    setTimerNotesOpen(false)
    if (resistanceOpen) dismissResistance()
  }

  function toggleTimerProjectsPanel(): void {
    setConquerOpen(false)
    setTimerProjectsOpen((current) => !current)
    setPriorityTasksOpen(false)
    setTimerNotesOpen(false)
    setTimerMenuOpen(false)
  }

  function openTimerTaskInMap(task: EntityRecord): void {
    try { localStorage.setItem('hud-map-open-task-v1', JSON.stringify({ id: task.id, at: Date.now() })) }
    catch { /* The Map still opens when storage is unavailable. */ }
    openHudWarMap()
  }

  function toggleFinancePanel(): void {
    setConquerOpen(false)
    setFinanceOpen((current) => !current)
    setMorningOpen(false)
    setIdentityOpen(false)
    setWhyOpen(false)
    setPenaltyOpen(false)
    setPriorityTasksOpen(false)
    setAgendaOpen(false)
    setAgendaReturnMode(null)
    setTrackingGlanceKpis(false)
    setTimerMenuOpen(false)
    if (resistanceOpen) dismissResistance()
  }

  function selectQuickAccountingKind(kind: 'income' | 'expense'): void {
    setQuickAccountingKind(kind)
    const categories = accountingDashboard?.categories.filter((category) => category.kind === kind && !category.systemKey) ?? []
    const fallback = categories.length ? categories : accountingDashboard?.categories.filter((category) => category.kind === kind) ?? []
    setQuickAccountingDraft((current) => ({ ...current, categoryId: fallback[0]?.id ?? '' }))
    setAccountingError('')
  }

  async function postQuickAccounting(): Promise<void> {
    if (!accountingDashboard) return
    const book = accountingDashboard.books.find((item) => item.id === accountingDashboard.selectedBookId)
    const account = accountingDashboard.accounts.find((item) => item.id === quickAccountingDraft.accountId)
    const normalizedAmount = quickAccountingDraft.amount.replaceAll(',', '').trim()
    if (!book || !account || !quickAccountingDraft.categoryId || !(Number(normalizedAmount) > 0)) {
      setAccountingError('Choose an account and category, then enter an amount above zero.')
      return
    }
    setBusy('quick-accounting')
    setAccountingError('')
    try {
      let sourceRateToBase: string | undefined
      if (account.currency !== book.baseCurrency) {
        if (new Set([account.currency, book.baseCurrency]).size === 2 && [account.currency, book.baseCurrency].every((currency) => currency === 'USD' || currency === 'USDT')) {
          sourceRateToBase = '1'
        } else if ([account.currency, book.baseCurrency].every((currency) => currency === 'USD' || currency === 'VND')) {
          const quote = await window.transcendence.accounting.latestUsdVnd(false)
          const usdToVnd = Number(quote.rate)
          sourceRateToBase = account.currency === 'USD' ? String(usdToVnd) : String(1 / usdToVnd)
        } else {
          throw new Error(`Open Accounting to enter the ${account.currency} → ${book.baseCurrency} rate.`)
        }
      }
      await window.transcendence.accounting.post({
        kind: quickAccountingKind,
        bookId: accountingDashboard.selectedBookId,
        occurredAt: new Date().toISOString(),
        description: quickAccountingDraft.description.trim() || (quickAccountingKind === 'income' ? 'Quick income' : 'Quick expense'),
        status: 'posted',
        accountId: account.id,
        categoryId: quickAccountingDraft.categoryId,
        amount: normalizedAmount,
        sourceRateToBase,
        rateAsOf: new Date().toISOString()
      })
      const updated = await window.transcendence.accounting.dashboard(accountingDashboard.selectedBookId)
      setAccountingDashboard(updated)
      setQuickAccountingDraft((current) => ({ ...current, description: '', amount: '' }))
      setNotice(`${quickAccountingKind === 'income' ? 'Income' : 'Expense'} posted to ${account.name}.`)
      await load()
    } catch (error) {
      setAccountingError(error instanceof Error ? error.message : 'Transaction could not be posted.')
    } finally {
      setBusy('')
    }
  }

  function togglePriorityTask(task: HudCalendarTask): void {
    const taskKey = calendarTaskKey(task)
    const nextDone = !task.done
    setCalendarTaskDoneOverrides((current) => ({ ...current, [taskKey]: nextDone }))
    setBusy(`calendar-task-${task.id}`)
    setNotice('')
    void (async () => {
      try {
        const record = taskForCalendar(task)
        if (record) {
          await window.transcendence.planning.saveTask({ id: record.id, status: nextDone ? 'Done' : 'Scheduled' })
          await planning.refetch()
          await load()
        } else {
          if (task.plannerTaskId) throw new Error('Task is unavailable. Reopen the priority list.')
          await window.transcendence.googleCalendar.setEventDone(task.calendarId, task.id, nextDone, task.priority)
          await load()
        }
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'That task did not update.')
      } finally {
        setCalendarTaskDoneOverrides((current) => {
          const next = { ...current }
          delete next[taskKey]
          return next
        })
        setBusy('')
      }
    })()
  }

  function hidePriorityTask(task: HudCalendarTask): void {
    setHiddenCalendarTaskKeys((current) => {
      const next = [...new Set([...current, calendarTaskKey(task)])].slice(-500)
      localStorage.setItem(HUD_HIDDEN_CALENDAR_TASKS_KEY, JSON.stringify(next))
      return next
    })
  }

  function movePriorityTask(task: HudCalendarTask, priority: HudCalendarTaskPriority, before?: HudCalendarTask): void {
    const taskKey = calendarTaskKey(task)
    const beforeKey = before ? calendarTaskKey(before) : undefined
    const nextOrder = priorityTasks.map(calendarTaskKey).filter((key) => key !== taskKey)
    let insertAt = beforeKey ? nextOrder.indexOf(beforeKey) : -1
    if (insertAt < 0) {
      const lastTargetKey = [...priorityTasks]
        .reverse()
        .find((candidate) => candidate.priority === priority && calendarTaskKey(candidate) !== taskKey)
      insertAt = lastTargetKey ? nextOrder.indexOf(calendarTaskKey(lastTargetKey)) + 1 : nextOrder.length
    }
    nextOrder.splice(Math.max(0, insertAt), 0, taskKey)
    setCalendarTaskOrder(nextOrder)
    localStorage.setItem(HUD_CALENDAR_TASK_ORDER_KEY, JSON.stringify(nextOrder))
    if (task.priority !== priority) setCalendarTaskPriorityOverrides((current) => ({ ...current, [taskKey]: priority }))
    setBusy(`calendar-priority-${task.id}`)
    setNotice('')
    void (async () => {
      try {
        const records = nextOrder.map((key) => priorityTasks.find((candidate) => calendarTaskKey(candidate) === key))
          .map((event) => event ? taskForCalendar(event)?.id : undefined).filter((id): id is string => Boolean(id))
        if (records.length) await window.transcendence.planning.reorder('db_tasks', `day:${todayKey}`, [...new Set(records)])
        const record = taskForCalendar(task)
        if (record && task.priority !== priority) {
          await window.transcendence.planning.saveTask({ id: record.id, priority })
        } else if (!record && task.priority !== priority) {
          await window.transcendence.googleCalendar.setEventPriority(task.calendarId, task.id, priority)
          await load()
        }
        await planning.refetch()
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'That task priority did not update.')
      } finally {
        setCalendarTaskPriorityOverrides((current) => {
          const next = { ...current }
          delete next[taskKey]
          return next
        })
        setBusy('')
      }
    })()
  }

  async function createPriorityTask(title: string, priority: HudCalendarTaskPriority): Promise<boolean> {
    setBusy('calendar-create-task')
    setNotice('')
    try {
      await window.transcendence.googleCalendar.createPriorityTask({ title, priority })
      await load()
      return true
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not add that Calendar task.')
      return false
    } finally {
      setBusy('')
    }
  }

  function claimHudReward(reward: RewardCatalogItem): void {
    void perform(`claim-reward-${reward.id}`, () => window.transcendence.progression.claimReward({ rewardId: reward.id, mutationId: crypto.randomUUID() }))
  }

  function selectTargetReward(rewardId: string): void {
    setPreference({ targetRewardId: rewardId })
  }

  function togglePinnedReward(rewardId: string): void {
    const current = preferences.pinnedRewardIds ?? []
    const removing = current.includes(rewardId)
    setPreference({
      pinnedRewardIds: removing ? current.filter((id) => id !== rewardId) : [...current, rewardId],
      ...(removing && preferences.targetRewardId === rewardId ? { targetRewardId: '' } : {})
    })
  }

  function makePrimaryInputGoal(goalId: string): void {
    const current = preferences.pinnedInputGoalIds.length ? selectedInputGoalIds : automaticInputGoalIds
    if (!current.includes(goalId)) return
    setPreference({ pinnedInputGoalIds: [goalId, ...current.filter((id) => id !== goalId)] })
  }

  function calendarAction(key: string, action: () => Promise<unknown>): void {
    void perform(`calendar-${key}`, action)
  }

  function renderResistancePanel() {
    return <section className="hud-resistance-panel" role="dialog" aria-label="Resistance logger">
      <div className={`hud-resistance-why${resistanceError ? ' is-error' : ''}`} title={resistanceError || resistanceWhy.join('\n')}>
        <ShieldAlert size={11} />
        <span>{resistanceError ? 'Check' : 'Why'}</span>
        <div className="hud-resistance-why-copy">{resistanceError
          ? <p>{resistanceError}</p>
          : resistanceWhy.map((line, index) => <p key={`${index}:${line}`}>{line}</p>)}</div>
        <button type="button" aria-label="Close resistance logger" title="Close" onClick={dismissResistance}><X size={11} /></button>
      </div>
      <div className="hud-resistance-motivation" aria-label="Resistance progress">
        <span><small>Today</small><strong>{resistanceAnalytics.loggedToday}</strong></span>
        <span><small>This week</small><strong>{resistanceAnalytics.loggedWeek}</strong></span>
        <span><small>Won / failed</small><strong>{resistanceAnalytics.overcameToday}/{resistanceAnalytics.failedToday}</strong><em>{Math.round(resistanceAnalytics.overcomeRate)}%</em></span>
        <span><small>Avg work after</small><strong>{resistanceAnalytics.workAfterResistanceSamples ? trackedDurationLabel(resistanceAnalytics.averageWorkAfterResistanceSeconds) : '—'}</strong></span>
      </div>
      <form className="hud-resistance-form" onSubmit={(event) => { event.preventDefault(); defeatResistance() }}>
        <div className="hud-resistance-form-row hud-resistance-form-row--thought">
          <input aria-label="Exact resistance thought" autoFocus maxLength={180} placeholder="What is resistance saying?" value={resistanceThought} onChange={(event) => { setResistanceThought(event.target.value); if (resistanceError) setResistanceError('') }} />
          <select aria-label="Resistance type" value={resistanceType} onChange={(event) => setResistanceType(event.target.value as ResistanceType)}>
            {RESISTANCE_TYPES.map((type) => <option key={type} value={type}>{resistanceTypeLabel(type)}</option>)}
          </select>
        </div>
        <input aria-label="What needs to be done" maxLength={220} placeholder="What needs to be done?" value={resistanceWhatNeedsDone} onChange={(event) => { setResistanceWhatNeedsDone(event.target.value); if (resistanceError) setResistanceError('') }} />
        <div className="hud-resistance-goal-picker">
          <span>Serves</span>
          <select aria-label="Resistance Input Goal" value={resistanceGoalId} onChange={(event) => { setResistanceGoalId(event.target.value); setResistanceMetricIds([]); if (resistanceError) setResistanceError('') }}>
            <option value="">Choose Input Goal…</option>
            {hudSnapshot.goals.map((goal) => <option key={goal.id} value={goal.id}>{goal.title}</option>)}
          </select>
        </div>
        {resistanceGoal && <div className="hud-resistance-metric-picker" aria-label="Linked goal metrics">
          <span>{resistanceGoalMetrics.length ? 'Move' : 'No metric linked — action can still start'}</span>
          {resistanceGoalMetrics.map((metric) => <label className={resistanceMetricIds.includes(metric.id) ? 'is-selected' : ''} key={metric.id}>
            <input type="checkbox" checked={resistanceMetricIds.includes(metric.id)} onChange={(event) => setResistanceMetricIds((current) => event.target.checked ? [...new Set([...current, metric.id])] : current.filter((id) => id !== metric.id))} />
            <b>{metric.name}</b><small>{metric.current.toLocaleString()}/{metric.target.toLocaleString()} {metric.unit}</small>
          </label>)}
        </div>}
        <div className="hud-resistance-action-row">
          <input aria-label="Two-minute action" maxLength={220} placeholder="Break it down: what can you start in 2 minutes?" value={resistanceTwoMinuteAction} onChange={(event) => { setResistanceTwoMinuteAction(event.target.value); if (resistanceError) setResistanceError('') }} />
          <button type="submit" className="hud-resistance-start" disabled={busy === 'resistance' || !resistanceThought.trim() || !resistanceWhatNeedsDone.trim() || !resistanceGoalId || !resistanceTwoMinuteAction.trim()}><Play size={10} />{busy === 'resistance' ? 'Starting…' : 'Start 2-min rep'}</button>
        </div>
      </form>
    </section>
  }

  function renderResistanceContinuePanel() {
    if (!visibleResistancePrompt) return null
    const secondsLeft = Math.max(0, Math.ceil((visibleResistancePrompt.expiresAt - tick) / 1000))
    return <section className="hud-resistance-continue-panel" role="dialog" aria-label="Resistance felt — keep going">
      <header><div><ShieldAlert size={12} /><span>Do the rep now</span></div><time>{secondsLeft ? `${secondsLeft}s` : 'NOW'}</time></header>
      <div className="hud-resistance-continue-why" title={resistanceWhy.join('\n')}>{resistanceWhy.map((line, index) => <p key={`${index}:${line}`}>{line}</p>)}</div>
      <div className="hud-resistance-two-minute"><span>2-MINUTE ACTION</span><strong>{visibleResistancePrompt.twoMinuteAction}</strong></div>
      <div className="hud-resistance-commit-actions">
        <button type="button" className="hud-resistance-give-up" disabled={Boolean(busy)} onClick={giveUpResistance}>GIVE UP</button>
        <button type="button" className="hud-resistance-continue" disabled={busy === 'resistance-continue'} onClick={continueAfterResistance}><CheckCircle2 size={11} />{busy === 'resistance-continue' ? 'Saving…' : 'Mark done'}</button>
      </div>
    </section>
  }

  function renderIdentityPanel(expanded = false) {
    return <section className={'hud-identity-panel' + (expanded ? ' is-expanded' : '')} aria-label="Identity adoption progress">
      <header>
        <div><Fingerprint size={12} /><span>Identity adoption</span></div>
        <small>{visibleIdentities.length} shown · {identityOptions.length} active</small>
        <button type="button" aria-label="Close identity adoption" title="Close" onClick={() => setIdentityOpen(false)}><X size={11} /></button>
      </header>
      <div className="hud-identity-list">{visibleIdentities.map((identity) => <details className="hud-identity-detail" key={identity.id}>
        <summary aria-label={'Show rep inputs for ' + identity.title}>
          <ChevronRight size={12} className="hud-identity-chevron" />
          <div className="hud-identity-copy"><strong>{identity.title}</strong>
            <span>{identity.category} · {identity.todayReps} reps today · {identity.weekReps ?? 0} this week{identity.daysLeft !== undefined ? ' · ' + (identity.daysLeft < 0 ? 'ended' : identity.daysLeft + 'd left') : ''}</span>
          </div>
          <div className="hud-identity-progress"><i style={{ width: clampPercent(identity.completion) + '%' }} /></div>
          <div className="hud-identity-reps"><strong>{identity.reps}</strong><span>{identity.adopted ? 'Adopted' : '/ ' + identity.target}</span></div>
        </summary>
        <div className="hud-identity-inputs">
          {!!identity.statement && <p>{identity.statement}</p>}
          {identity.nextRepThreshold !== undefined && <p>Next rep · {identity.nextRepCurrent ?? 0}/{identity.nextRepThreshold} {identity.nextRepUnit ?? 'units'} · {identity.nextRepRemaining === 0 ? 'Daily cap reached' : Math.ceil(identity.nextRepRemaining ?? 0) + ' to next'}</p>}
          {(identity.inputs ?? []).map((input) => <div className="hud-identity-input" key={input.id}>
            <div><strong>{input.title}</strong><small>{input.rule} · cap {input.dailyCap}/day</small></div>
            <span>{input.current} {input.unit} today</span>
            <span>{input.todayReps} reps today · {input.weekReps} this week</span>
          </div>)}
          {!identity.inputs?.length && <p>No active metric inputs linked. Reps may come from manual or other linked evidence.</p>}
        </div>
      </details>)}
      {visibleIdentities.length === 0 && <p className="hud-glance-empty">No active identities yet. Configure Identity Adoption in Transcendence OS.</p>}</div>
    </section>
  }

  function renderAccountTracker() {
    if (accountingLoading && !accountingDashboard) return <div className="hud-accounting-panel"><p className="hud-glance-empty">Loading Accounting…</p></div>
    if (!accountingDashboard) return <div className="hud-accounting-panel"><p className="hud-glance-empty">{accountingError || 'Accounting is unavailable.'}</p></div>
    const book = accountingDashboard.books.find((item) => item.id === accountingDashboard.selectedBookId)
    const account = accountingDashboard.accounts.find((item) => item.id === quickAccountingDraft.accountId)
    const customCategories = accountingDashboard.categories.filter((category) => category.kind === quickAccountingKind && !category.systemKey)
    const categories = customCategories.length ? customCategories : accountingDashboard.categories.filter((category) => category.kind === quickAccountingKind)
    const recent = accountingDashboard.entries.filter((entry) => entry.status === 'posted' && (entry.kind === 'income' || entry.kind === 'expense')).slice(0, 5)
    return <div className="hud-accounting-panel">
      <header className="hud-section-intro"><div><span>Account tracker</span><strong>Post money movement without leaving your command HUD.</strong></div><small>Local post · syncs next Accounting window</small></header>
      <div className="hud-accounting-scoreboard">
        <div><span>Balance</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.currentBalanceMinor, hudSnapshot.accounting?.currency)}</strong></div>
        <div><span>Income this month</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.currentMonthRevenueMinor, hudSnapshot.accounting?.currency)}</strong></div>
        <div><span>Average / month</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.averageMonthlyRevenueMinor, hudSnapshot.accounting?.currency)}</strong></div>
      </div>
      <section className={`hud-quick-accounting is-${quickAccountingKind}`}>
        <div className="hud-accounting-kind-switch">
          <button type="button" className={quickAccountingKind === 'income' ? 'is-active' : ''} onClick={() => selectQuickAccountingKind('income')}><Plus size={11} /> Income</button>
          <button type="button" className={quickAccountingKind === 'expense' ? 'is-active' : ''} onClick={() => selectQuickAccountingKind('expense')}><Minus size={11} /> Expense</button>
        </div>
        <div className="hud-accounting-form">
          <label><span>Account</span><select value={quickAccountingDraft.accountId} onChange={(event) => setQuickAccountingDraft((current) => ({ ...current, accountId: event.target.value }))}><option value="">Choose account</option>{accountingDashboard.accounts.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.currency}</option>)}</select></label>
          <label><span>Category</span><select value={quickAccountingDraft.categoryId} onChange={(event) => setQuickAccountingDraft((current) => ({ ...current, categoryId: event.target.value }))}><option value="">Choose category</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label>
          <label><span>Description</span><input value={quickAccountingDraft.description} placeholder={quickAccountingKind === 'income' ? 'What paid us?' : 'What did we spend on?'} onChange={(event) => setQuickAccountingDraft((current) => ({ ...current, description: event.target.value }))} /></label>
          <label><span>Amount · {account?.currency ?? book?.baseCurrency ?? 'USD'}</span><input inputMode="decimal" value={quickAccountingDraft.amount} placeholder="0" onChange={(event) => setQuickAccountingDraft((current) => ({ ...current, amount: event.target.value }))} /></label>
        </div>
        {accountingError && <p className="hud-accounting-error">{accountingError}</p>}
        <button type="button" className="hud-accounting-post" disabled={busy === 'quick-accounting'} onClick={() => void postQuickAccounting()}>{busy === 'quick-accounting' ? 'Posting…' : `Post ${quickAccountingKind}`}</button>
      </section>
      <section className="hud-accounting-recent">
        <header><span>Recent</span><small>{book?.name}</small></header>
        {recent.map((entry) => <article key={entry.id}><div><strong>{entry.description}</strong><small>{entry.lines.filter((line) => line.accountId).map((line) => line.accountName).filter(Boolean).join(' → ') || 'Account'}</small></div><span className={`is-${entry.kind}`}>{entry.kind === 'expense' ? '−' : '+'}{compactAccountingMoney(entry.displayAmountMinor, entry.displayCurrency)}</span></article>)}
        {!recent.length && <p>No posted income or expenses yet.</p>}
      </section>
    </div>
  }

  function renderFinanceHistoryPanel() {
    const financials = hudSnapshot.accounting
    const year = new Date().getFullYear()
    const revenueByMonth = new Map((financials?.monthlyRevenue ?? []).map((month) => [month.month, month.revenueMinor]))
    const months = Array.from({ length: 12 }, (_, index) => {
      const key = `${year}-${String(index + 1).padStart(2, '0')}`
      return { month: key, revenueMinor: revenueByMonth.get(key) ?? 0 }
    })
    const peak = Math.max(1, ...months.map((month) => Math.max(0, month.revenueMinor)))
    return <section className="hud-finance-history-panel" role="dialog" aria-label="Monthly income history">
      <header>
        <div><Coins size={12} /><span>{year} monthly income</span></div>
        <small>Gross Business income</small>
        <button type="button" aria-label="Close income history" title="Close" onClick={() => setFinanceOpen(false)}><X size={11} /></button>
      </header>
      <div className="hud-finance-history-list">
        {months.map((month) => <article key={month.month}>
          <time>{new Date(`${month.month}-01T00:00:00`).toLocaleDateString(undefined, { month: 'long' })}</time>
          <i><b style={{ width: `${Math.max(0, month.revenueMinor) / peak * 100}%` }} /></i>
          <strong>{compactAccountingMoney(month.revenueMinor, financials?.currency)}</strong>
        </article>)}
      </div>
      <footer>Right-click the green money capsule to close</footer>
    </section>
  }

  function renderWhyPanel(expanded = false) {
    return <section className={`hud-why-panel${expanded ? ' is-expanded' : ''}`} aria-label="My Why / Drive Vacuum">
      <header>
        <div><Flame size={12} /><span>My Why</span></div>
        <small>Drive Vacuum</small>
        <button type="button" aria-label="Close My Why" title="Close" onClick={() => setWhyOpen(false)}><X size={11} /></button>
      </header>
      <div className="hud-why-lines">
        {hudWhy.map((line, index) => <article key={`${index}:${line}`}>
          <span>{String(index + 1).padStart(2, '0')}</span>
          <p>{line}</p>
        </article>)}
      </div>
    </section>
  }

  function renderPenaltyPanel(expanded = false) {
    const penalty = hudSnapshot.penalties
    const weekProgress = penalty.week.eligible
      ? clampPercent((penalty.week.score / Math.max(1, penalty.week.passScore)) * 100)
      : 100
    const healthProgress = clampPercent((penalty.character.health / Math.max(1, penalty.character.maxHealth)) * 100)
    const statusLabel = penalty.status === 'active'
      ? 'Penalty active'
      : penalty.week.failing
        ? penalty.week.daysLeft === 0 ? 'Locks today' : 'Forecast'
        : 'Clear'
    const primaryReason = penalty.reasons[0]
    const healthDamageLog = penalty.character.recentHealthDamage.slice(0, expanded ? 6 : 3)
    return <section className={`hud-penalty-panel is-${penalty.status}${expanded ? ' is-expanded' : ''}`} aria-label="Penalty progress dashboard">
      <header>
        <div><TriangleAlert size={12} /><span>Penalty progress</span></div>
        <small>{statusLabel}</small>
        <button type="button" aria-label="Close penalty progress" title="Close" onClick={() => setPenaltyOpen(false)}><X size={11} /></button>
      </header>
      <div className="hud-penalty-grid">
        <article className={penalty.week.failing ? 'is-at-risk' : 'is-safe'}>
          <div><span>Week threshold</span><strong>{penalty.week.eligible ? `${penalty.week.score}%` : 'No score'}<em>{penalty.week.eligible ? ` / ${penalty.week.passScore}%` : ' · no penalty'}</em></strong></div>
          <i><b style={{ width: `${weekProgress}%` }} /></i>
          <small>Day {penalty.week.day} of 7 · {penalty.week.daysLeft === 0 ? 'closes today' : `${penalty.week.daysLeft}d to recover`}</small>
        </article>
        <article className={penalty.goals.pendingHealthDamage > 0 ? 'is-at-risk' : 'is-safe'}>
          <div><span>Character health</span><strong>{penalty.character.health}<em> / {penalty.character.maxHealth} HP</em></strong></div>
          <i><b style={{ width: `${healthProgress}%` }} /></i>
          <small>{penalty.goals.stalled ? `Projected ${penalty.character.projectedHealth}/${penalty.character.maxHealth} HP · ${penalty.goals.stalled} stalled goal${penalty.goals.stalled === 1 ? '' : 's'}` : `Stable · ${penalty.character.health}/${penalty.character.maxHealth} HP`}</small>
        </article>
        <article className={penalty.week.pendingCoinLoss > 0 ? 'is-at-risk' : 'is-safe'}>
          <div><span>Coin stake</span><strong>{penalty.week.pendingCoinLoss ? `−${penalty.week.pendingCoinLoss}` : '0'}<em> coins</em></strong></div>
          <small>{penalty.week.pendingCoinLoss ? `25% of ${penalty.week.coinsEarned} earned this week` : 'No Coin loss projected'}</small>
        </article>
        <article className={penalty.identity.pendingDebt > 0 || penalty.identity.outstandingDebt > 0 ? 'is-at-risk' : 'is-safe'}>
          <div><span>Rep debt</span><strong>{penalty.identity.outstandingDebt}<em> active</em></strong></div>
          <small>{penalty.identity.pendingDebt ? `+${penalty.identity.pendingDebt} projected at close` : 'No new Rep Debt projected'}</small>
        </article>
      </div>
      {(penalty.character.earningMultiplier < 1 || !penalty.character.alive) && <div className="hud-penalty-debuff"><ShieldAlert size={11} /><strong>{Math.round(penalty.character.earningMultiplier * 100)}% earnings</strong><span>{penalty.character.alive ? 'Pass the week to clear this debuff.' : 'Complete the safe consequence to revive.'}</span></div>}
      {penalty.reasons.length > 0 && <section className="hud-penalty-reasons" aria-label="Why this penalty is showing">
        <header><TriangleAlert size={10} /><strong>{penalty.status === 'active' ? 'Why penalty is active' : 'What is creating risk'}</strong></header>
        <div>{penalty.reasons.map((reason, index) => <article key={`${reason.kind}:${index}:${reason.title}`} className={`is-${reason.kind}`}>
          <i />
          <div><strong>{reason.title}</strong><span>{reason.detail}</span></div>
        </article>)}</div>
      </section>}
      {healthDamageLog.length > 0 && <section className="hud-health-damage-log" aria-label="Health deduction log">
        <header><HeartPulse size={10} /><strong>Health deductions</strong><span>{healthDamageLog.length} recent</span></header>
        <div>{healthDamageLog.map((entry) => <article key={entry.id}>
          <time>{dateLabel(`${entry.weekEnd}T12:00:00`)}</time>
          <strong>−{entry.amount} HP</strong>
          <span title={entry.goalTitles.join(', ')}>{entry.goalTitles.length ? entry.goalTitles.join(' · ') : `Failed week · ${entry.score}%`}</span>
        </article>)}</div>
      </section>}
      <footer className={penalty.alert ? 'is-alert' : ''}>
        {penalty.alert
          ? penalty.character.deathRisk
            ? '0 HP risk — character death triggers if this forecast locks.'
            : primaryReason ? `${primaryReason.title} — ${primaryReason.detail}` : 'A penalty is active.'
          : penalty.week.failing
            ? primaryReason ? `${primaryReason.title} — ${primaryReason.detail}` : 'Forecast only. Raise the week to 80% before close.'
            : 'Nothing is currently moving toward a penalty.'}
      </footer>
    </section>
  }

  function renderCalendarReminder() {
    if (!calendarReminder) return null
    return <aside className="hud-calendar-reminder" aria-live="polite" aria-label="Calendar event reminder">
      <div className="hud-calendar-reminder-mark"><CalendarDays size={15} /><span>{calendarReminder.queued ? 'Back from focus' : 'Happening now'}</span></div>
      <button type="button" className="hud-calendar-reminder-event is-current" onClick={openCalendarReminderAgenda}>
        <span>Now</span>
        <strong>{calendarReminder.current.title}</strong>
        <time>{hudEventTimeLabel(calendarReminder.current, hudSnapshot.calendar.timezone, tick)}</time>
      </button>
      <ChevronRight className="hud-calendar-reminder-arrow" size={14} />
      <button type="button" className="hud-calendar-reminder-event is-next" disabled={!calendarReminder.next} onClick={openCalendarReminderAgenda}>
        <span>Next</span>
        <strong>{calendarReminder.next?.title ?? 'Nothing scheduled after this'}</strong>
        <time>{calendarReminder.next ? hudEventTimeLabel(calendarReminder.next, hudSnapshot.calendar.timezone, tick) : 'Clear runway'}</time>
      </button>
      <button type="button" className="hud-calendar-reminder-close" aria-label="Dismiss calendar reminder" title="Dismiss" onClick={dismissCalendarReminder}><X size={11} /></button>
    </aside>
  }

  function renderCompletionMetricPicker(className = '') {
    const selectedMetrics = completionMetricIds
      .map((metricId) => hudSnapshot.availableKpis.find((kpi) => kpi.metricId === metricId))
      .filter((kpi): kpi is HudKpi => Boolean(kpi))
    const selectableAreaMetrics = selectedAreaMetrics.filter((kpi) => !completionMetricIds.includes(kpi.metricId))
    const selectableOtherMetrics = otherCompletionMetrics.filter((kpi) => !completionMetricIds.includes(kpi.metricId))
    return <div className={`hud-focus-completion-metric${className ? ` ${className}` : ''}`}>
      <select aria-label="Add completion metric" title="Choose one or more KPIs to update after this timer ends" value="" onChange={(event) => { const metricId = event.target.value; if (metricId) setCompletionMetricIds((current) => current.includes(metricId) ? current : [...current, metricId]) }}>
        <option value="">{selectedMetrics.length ? '+ Add another KPI' : '+ Ask for KPI after session'}</option>
        {selectableAreaMetrics.length > 0 && <optgroup label={`${selectedTimerArea?.title ?? 'Area'} metrics`}>{selectableAreaMetrics.map((kpi) => <option value={kpi.metricId} key={kpi.metricId}>{kpi.name}</option>)}</optgroup>}
        {selectableOtherMetrics.length > 0 && <optgroup label={selectableAreaMetrics.length ? 'Other trackable metrics' : 'Trackable metrics'}>{selectableOtherMetrics.map((kpi) => <option value={kpi.metricId} key={kpi.metricId}>{kpi.name}</option>)}</optgroup>}
      </select>
      {selectedMetrics.length > 0 && <div className="hud-completion-picks">{selectedMetrics.map((kpi) => <span className="hud-completion-pick" key={kpi.metricId}>{kpi.name}<button type="button" aria-label={`Remove ${kpi.name}`} onClick={() => setCompletionMetricIds((current) => current.filter((metricId) => metricId !== kpi.metricId))}><X size={9} /></button></span>)}</div>}
    </div>
  }

  function renderCompletionReview() {
    if (!pendingCompletionReview || pendingCompletionMetrics.length === 0) return null
    const submit = (): void => {
      const results = pendingCompletionMetrics.flatMap<FocusCompletionResult>((kpi) => {
        const value = completionReviewValues[kpi.metricId]
        if (kpi.valueType === 'boolean') return value === true ? [{ metricId: kpi.metricId, booleanValue: true }] : []
        const numericValue = typeof value === 'string' && value.trim() !== '' ? Number(value) : Number.NaN
        return Number.isFinite(numericValue) ? [{ metricId: kpi.metricId, numericValue }] : []
      })
      void perform('completion-review', () => window.transcendence.focus.completeReview(pendingCompletionReview.id, results))
    }
    return <section className="hud-completion-review" role="dialog" aria-label="Log completed session results">
      <header><div><CheckCircle2 size={14} /><span>Session complete</span><strong>What did you finish?</strong></div><small>Updates Today + This Week automatically</small></header>
      <div className="hud-completion-review-grid">{pendingCompletionMetrics.map((kpi) => <label key={kpi.metricId} className={kpi.valueType === 'boolean' ? 'is-boolean' : ''}>
        <span>{kpi.name}</span>
        {kpi.valueType === 'boolean'
          ? <button type="button" className={completionReviewValues[kpi.metricId] === true ? 'is-done' : ''} onClick={() => setCompletionReviewValues((current) => ({ ...current, [kpi.metricId]: current[kpi.metricId] !== true }))}><Check size={11} />{completionReviewValues[kpi.metricId] === true ? 'Done' : 'Mark done'}</button>
          : <div><input aria-label={`${kpi.name} completed`} autoFocus={pendingCompletionMetrics[0]?.metricId === kpi.metricId} type="number" step={kpi.step || 'any'} placeholder="0" value={String(completionReviewValues[kpi.metricId] ?? '')} onChange={(event) => setCompletionReviewValues((current) => ({ ...current, [kpi.metricId]: event.target.value }))} /><small>{kpi.unit}</small></div>}
      </label>)}</div>
      <footer><button type="button" disabled={busy === 'completion-review'} onClick={() => void perform('completion-review', () => window.transcendence.focus.completeReview(pendingCompletionReview.id, []))}>Skip</button><button type="button" className="is-primary" disabled={busy === 'completion-review'} onClick={submit}><Check size={11} /> Log stats</button></footer>
    </section>
  }

  function renderPriorityTaskPicker(className = '') {
    const projectForCalendar = (task: HudCalendarTask) => taskForCalendar(task)?.projectId
    const ungroupedCalendar = pickerPriorityTasks.filter((task) => !projectForCalendar(task))
    const ungroupedLocal = localPlannerTasks.filter((task) => !task.projectId)
    const calendarOption = (task: HudCalendarTask) => <option key={calendarTaskKey(task)} value={calendarTaskKey(task)}>{taskForCalendar(task)?.companyScope === 'company' ? '[Company] ' : ''}{task.priority === 'mit' ? 'MIT' : task.priority === 'secondary' ? 'Secondary' : 'Delegate'} · {calendarTaskBaseTitle(task)}{task.done ? ' · Done' : ''}</option>
    const localOption = (task: EntityRecord) => <option key={task.id} value={`planner:${task.id}`}>{task.companyScope === 'company' ? '[Company] ' : ''}{String(task.title)}{task.status === 'Done' ? ' · Done' : ''}</option>
    return <select className={`hud-focus-priority-select${className ? ` ${className}` : ''}`} aria-label="Task for this timer" title="Optional task for this timer" value={pickerPriorityTaskKey} disabled={busy === 'focus-priority'} onChange={(event) => assignPriorityTask(event.target.value)}>
      <option value="">No task</option>
      {ungroupedCalendar.length > 0 && <optgroup label="Today's priorities">{ungroupedCalendar.map(calendarOption)}</optgroup>}
      {(planning.data?.projects ?? []).map((project) => {
        const calendarTasks = pickerPriorityTasks.filter((task) => projectForCalendar(task) === project.id)
        const projectTasks = localPlannerTasks.filter((task) => task.projectId === project.id)
        return calendarTasks.length || projectTasks.length ? <optgroup key={project.id} label={String(project.title)}>{calendarTasks.map(calendarOption)}{projectTasks.map(localOption)}</optgroup> : null
      })}
      {ungroupedLocal.length > 0 && <optgroup label="Other tasks">{ungroupedLocal.map(localOption)}</optgroup>}
    </select>
  }

  function renderCompactTimerMenu() {
    const customMinutes = Math.round(clamp(Number(customTimerMinutes) || 1, 1, 24 * 60))
    const currentStyle = activeTimerStyle === 'countdown' ? 'Countdown' : 'Stopwatch'
    return <section className="hud-timer-context-menu" role="dialog" aria-label="Timer options">
      <header>
        <div><Clock3 size={12} /><span>{activeTimerArea?.title ?? selectedTimerArea?.title ?? 'Work'} timer</span></div>
        <small>{activeFocus ? `${activeIsAutomatic ? 'Automatic · ' : ''}${currentStyle}${targetMinutes ? ` · ${targetMinutes} min` : ''}` : 'Choose how time moves'}</small>
        <button type="button" aria-label="Close timer options" onClick={() => setTimerMenuOpen(false)}><X size={11} /></button>
      </header>
      {activeFocus ? <div className="hud-timer-running-menu">
        <div><span>{activeStatus === 'running' ? 'Running now' : 'Timer paused'}</span><strong><LiveDuration {...activeTimerProps} /></strong></div>
        <label className="hud-timer-active-priority"><span>Task</span>{renderPriorityTaskPicker('is-context')}</label>
        {activeIsManual && <button type="button" disabled={busy === 'focus' || activeIsGodMode} onClick={toggleTimer}>{activeStatus === 'running' ? <Pause size={11} /> : <Play size={11} />}{activeStatus === 'running' ? 'Pause' : 'Resume'}</button>}
        {activeTimerStyle === 'countdown' && targetMinutes > 0 && <>
          <button type="button" data-testid="hud-mini-extend-5" disabled={busy.startsWith('focus-extend')} onClick={() => extendCountdown(5)}><Plus size={10} />5 min</button>
          <button type="button" data-testid="hud-mini-extend-10" disabled={busy.startsWith('focus-extend')} onClick={() => extendCountdown(10)}><Plus size={10} />10 min</button>
        </>}
        <button type="button" disabled={busy === 'focus'} onClick={() => { setTimerMenuOpen(false); void perform('focus', () => window.transcendence.focus.stop(false)) }}><Square size={10} /> Stop</button>
        <button type="button" className="is-complete" disabled={busy === 'focus'} onClick={() => { setTimerMenuOpen(false); void perform('focus', () => window.transcendence.focus.stop(true)) }}><Check size={11} /> Complete</button>
      </div> : <>
        <div className="hud-timer-setup-fields">
          <label><span>Timer</span><select aria-label="Timer type and Area" value={`${selectedTimerArea?.id ?? workArea?.id ?? 'area_work'}|${selectedTimerArea?.kind === 'work' ? preferences.timerMode : 'focus'}`} onChange={(event) => { const [areaId, mode] = event.target.value.split('|'); selectFocusKind(areaId!, mode === 'production' ? 'production' : 'focus') }}>
            {workArea && <><option value={`${workArea.id}|focus`}>Focus · {workArea.title}</option><option value={`${workArea.id}|production`}>Produce · {workArea.title}</option></>}
            {hudSnapshot.areas.filter((area) => area.kind !== 'work').map((area) => <option key={area.id} value={`${area.id}|focus`}>{area.title} · {area.kind === 'custom' ? 'Custom' : area.kind}</option>)}
          </select></label>
          <label><span>Task</span>{renderPriorityTaskPicker('is-context')}</label>
          <label className="hud-timer-completion-field"><span>On complete</span>{renderCompletionMetricPicker('is-context')}</label>
        </div>
        <div className="hud-timer-mode-picker" role="group" aria-label="Timer direction">
          <button type="button" className={timerMenuMode === 'countdown' ? 'is-active' : ''} aria-pressed={timerMenuMode === 'countdown'} onClick={() => setTimerMenuMode('countdown')}><span>Countdown</span><small>60:00 → 0:00</small></button>
          <button type="button" className={timerMenuMode === 'stopwatch' ? 'is-active' : ''} aria-pressed={timerMenuMode === 'stopwatch'} onClick={() => setTimerMenuMode('stopwatch')}><span>Stopwatch</span><small>0:00 → target</small></button>
        </div>
        <div className="hud-timer-presets" aria-label="Timer presets">
          <button type="button" aria-label={`Start 5 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 5)}>5m</button>
          <button type="button" aria-label={`Start 10 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 10)}>10m</button>
          <button type="button" aria-label={`Start 15 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 15)}>15m</button>
          <button type="button" aria-label={`Start 20 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 20)}>20m</button>
          <button type="button" aria-label={`Start 25 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 25)}>25m</button>
          <button type="button" aria-label={`Start 30 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 30)}>30m</button>
          <button type="button" aria-label={`Start 45 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 45)}>45m</button>
          <button type="button" aria-label={`Start 50 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 50)}>50m</button>
          <button type="button" aria-label={`Start 60 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 60)}>1h</button>
          <button type="button" aria-label={`Start 90 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 90)}>1h 30m</button>
          <button type="button" aria-label={`Start 120 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 120)}>2h</button>
          <button type="button" aria-label={`Start 150 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 150)}>2h 30m</button>
          <button type="button" aria-label={`Start 180 minute ${timerMenuMode}`} onClick={() => startHudTimer(timerMenuMode, 180)}>3h</button>
          <button type="button" className="is-stopwatch" onClick={() => startHudTimer('stopwatch')}><Clock3 size={10} /> Open</button>
        </div>
        <form className="hud-timer-custom" onSubmit={(event) => { event.preventDefault(); startHudTimer(timerMenuMode, customMinutes) }}>
          <label><span>Custom</span><input aria-label="Custom timer minutes" type="number" min="1" max={24 * 60} step="1" value={customTimerMinutes} onChange={(event) => setCustomTimerMinutes(event.target.value)} /><em>minutes</em></label>
          <button type="submit"><Play size={10} /> Start</button>
        </form>
      </>}
      {standaloneTimer && <section className="hud-soundtrack-player" aria-label="Work soundtrack player">
        <header><div><Music2 size={11} /><span>Soundtrack</span></div><small>{soundtrack?.tracks.length ? 'Local MP3 · auto-next' : 'Add MP3s in Settings'}</small></header>
        {soundtrack?.tracks.length ? <>
          <select aria-label="Choose soundtrack" value={soundtrack.currentTrackId ?? ''} onChange={(event) => void window.transcendence.soundtrack.select(event.target.value, true)}>
            {soundtrack.tracks.map((track) => <option key={track.id} value={track.id} disabled={!track.available}>{track.title}{track.available ? '' : ' · missing'}</option>)}
          </select>
          <div className="hud-soundtrack-controls">
            <button type="button" aria-label="Previous soundtrack" title="Previous" onClick={() => void window.transcendence.soundtrack.previous()}><SkipBack size={11} /></button>
            <button type="button" className="is-play" aria-label={soundtrack.playing ? 'Pause soundtrack' : 'Play soundtrack'} onClick={() => void window.transcendence.soundtrack.setPlaying(!soundtrack.playing)}>{soundtrack.playing ? <Pause size={11} /> : <Play size={11} />}</button>
            <button type="button" aria-label="Next soundtrack" title="Next" onClick={() => void window.transcendence.soundtrack.next()}><SkipForward size={11} /></button>
            <label title={`Volume ${Math.round(soundtrack.volume * 100)}%`}><Volume2 size={10} /><input aria-label="Soundtrack volume" type="range" min="0" max="1" step="0.05" value={soundtrack.volume} onChange={(event) => void window.transcendence.soundtrack.setVolume(Number(event.target.value))} /></label>
          </div>
        </> : <p>Settings → Local MP3 playlist</p>}
        {soundtrackError && <em>{soundtrackError}</em>}
      </section>}
      <footer className="hud-timer-menu-footer-actions">
        <button type="button" onClick={() => { setTimerMenuOpen(false); setMode('expanded') }}><Maximize2 size={10} /> Open HUD</button>
        <button type="button" onClick={() => hideHudSurface()}><X size={10} /> Hide widget</button>
      </footer>
    </section>
  }

  function renderMiniTimer() {
    const timerArea = activeTimerArea ?? selectedTimerArea
    const timerStyle = activeFocus ? activeTimerStyle : timerMenuMode
    const timerProps = activeFocus ? activeTimerProps : {
      baseSeconds: 0,
      observedAt: generatedAt,
      running: false,
      countdownSeconds: timerMenuMode === 'countdown' ? Math.max(1, Number(focusTarget) || 50) * 60 : undefined
    }
    const primaryDisabled = busy === 'focus' || activeIsGodMode || Boolean(activeFocus && activeIsAutomatic && !timeTrackingSettings)
    const sessionProgress = targetMinutes > 0
      ? clampPercent((elapsedBaseSeconds / (targetMinutes * 60)) * 100)
      : 0
    const runPrimaryAction = (): void => {
      if (!activeFocus) {
        startHudTimer(timerMenuMode, timerMenuMode === 'countdown' ? Math.max(1, Number(focusTarget) || 50) : undefined)
      } else if (activeIsManual) {
        toggleTimer()
      } else {
        toggleGlobalTracking()
      }
    }
    return <section className={`hud-mini-timer is-${activeStatus}${activeFocus ? ' has-session' : ''}`} aria-label="Timer widget" onContextMenu={(event) => { event.preventDefault(); if (!activeIsGodMode) { setConquerOpen(false); setTimerProjectsOpen(false); setTimerMenuOpen((open) => !open) } }}>
      <button type="button" data-testid="hud-mini-primary" className="hud-mini-primary" disabled={primaryDisabled} aria-label={!activeFocus ? 'Start timer' : activeStatus === 'running' ? 'Pause timer' : 'Resume timer'} onClick={runPrimaryAction}>
        <i style={{ '--hud-mini-session-progress': `${sessionProgress * 3.6}deg` } as CSSProperties} />
        {activeIsGodMode ? <ShieldAlert size={12} /> : !activeFocus || activeStatus !== 'running' ? <Play size={11} /> : <Pause size={11} />}
      </button>
      <div className="hud-mini-readout" title={String(activeFocus?.taskTitle ?? `${timerArea?.title ?? 'Work'} timer`)}>
        <strong data-testid="hud-mini-time"><LiveDuration {...timerProps} /></strong>
        <small><span>{timerArea?.title ?? 'Work'} · {timerStyle}</span><span>{activeFocus ? activeStatus === 'paused' ? 'paused' : timerStyle === 'countdown' ? 'remaining' : 'elapsed' : 'ready'}</span></small>
      </div>
      <div className="hud-mini-stat"><strong>{workArea ? durationLabel(workArea.todaySeconds / 60) : '—'}</strong><small>work<br />today</small></div>
      <div className="hud-mini-stat"><strong>{Math.round(clampPercent(hudSnapshot.scores.today))}%</strong><small>percent<br />of day</small></div>
      <button type="button" className="hud-mini-action-button" aria-label={`Show today's priority tasks · ${openPriorityTaskCount} open`} aria-expanded={priorityTasksOpen} title={`Priority list · ${openPriorityTaskCount} open`} onClick={togglePriorityTasksPanel}><ListChecks size={12} />{openPriorityTaskCount > 0 && <span>{openPriorityTaskCount}</span>}</button>
      <button type="button" className="hud-mini-action-button" aria-label="Show projects and tasks" aria-expanded={timerProjectsOpen} title="Projects & tasks" onClick={toggleTimerProjectsPanel}><FolderKanban size={12} /></button>
      <button type="button" className="hud-mini-action-button" aria-label="Open KPI HUD" title="KPI" onClick={() => setMode('kpis')}><BarChart3 size={12} /></button>
      <button type="button" className="hud-mini-action-button" aria-label="Open War Map" title="Map" onClick={() => openHudWarMap()}><MapIcon size={12} /></button>
      <button type="button" className={`hud-mini-action-button${conquerOpen ? ' is-active' : ''}`} aria-label="Open Conquer" aria-expanded={conquerOpen} title="Conquer · Marketing" onClick={toggleConquerPanel}><Swords size={12} /></button>
      <button type="button" className={`hud-mini-action-button${timerNotesOpen ? ' is-active' : ''}${timerNotes.trim() ? ' has-content' : ''}`} aria-label="Recurring timer notes" aria-expanded={timerNotesOpen} title="Recurring notes" onClick={() => { setConquerOpen(false); setTimerNotesOpen((open) => !open); setPriorityTasksOpen(false); setTimerProjectsOpen(false); setTimerMenuOpen(false) }}><Edit3 size={11} /></button>
      <button type="button" className="hud-mini-menu-button" aria-label="Timer options" aria-expanded={timerMenuOpen} title="Timer options" onClick={() => { setConquerOpen(false); setTimerMenuOpen((open) => !open); setPriorityTasksOpen(false); setTimerProjectsOpen(false); setTimerNotesOpen(false) }}><MenuIcon size={13} /></button>
    </section>
  }

  function renderMiniTimerContext() {
    if (!displayedPriorityTaskTitle && !timerNotesOpen && !timerNotes.trim()) return null
    const taskBusy = displayedPriorityTask ? busy === `calendar-task-${displayedPriorityTask.id}` : false
    return <section className="hud-mini-context" aria-label="Timer task and recurring notes">
      {displayedPriorityTaskTitle && <div className={`hud-mini-priority${displayedPriorityTask?.done ? ' is-done' : ''}`}>
        {displayedPriorityTask
          ? <button type="button" className="hud-priority-task-check" aria-label={displayedPriorityTask.done ? `Mark ${displayedPriorityTaskTitle} not done` : `Mark ${displayedPriorityTaskTitle} done`} aria-pressed={displayedPriorityTask.done} aria-busy={taskBusy} disabled={taskBusy} onClick={() => togglePriorityTask(displayedPriorityTask)}>{displayedPriorityTask.done ? <CheckCircle2 size={15} /> : <Circle size={15} />}</button>
          : displayedPlanningTask ? <button type="button" className="hud-priority-task-check" aria-label={`Complete ${displayedPriorityTaskTitle}`} onClick={() => void window.transcendence.planning.saveTask({ id: displayedPlanningTask.id, status: displayedPlanningTask.status === 'Done' ? 'Scheduled' : 'Done' })}>{displayedPlanningTask.status === 'Done' ? <CheckCircle2 size={15} /> : <Circle size={15} />}</button>
            : <span className="hud-mini-priority-orphan"><Circle size={15} /></span>}
        <div><small>{displayedCompanyTask ? 'Company · ' : ''}{displayedProject ? `${String(displayedProject.title)} · ` : ''}{displayedPriorityTask?.priority === 'mit' ? 'MIT' : displayedPriorityTask?.priority === 'secondary' ? 'Secondary' : displayedPriorityTask?.priority === 'delegate' ? 'Delegate' : 'Task'}</small><strong title={displayedPriorityTaskTitle}>{displayedPriorityTaskTitle}</strong></div>
      </div>}
      {(timerNotesOpen || timerNotes.trim()) && <div className={`hud-mini-notes${timerNotesOpen ? ' is-editing' : ''}`}>
        <Edit3 size={11} />
        {timerNotesOpen
          ? <textarea autoFocus aria-label="Recurring timer notes" maxLength={2_000} rows={3} placeholder="Notes that stay here across focus sessions…" value={timerNotes} onChange={(event) => updateTimerNotes(event.target.value)} />
          : <button type="button" title="Edit recurring notes" onClick={() => setTimerNotesOpen(true)}>{timerNotes}</button>}
        {timerNotesOpen && <div><small>{timerNotes.length}/2000</small>{timerNotes && <button type="button" aria-label="Clear recurring notes" title="Clear notes" onClick={() => updateTimerNotes('')}><Trash2 size={10} /></button>}<button type="button" aria-label="Done editing notes" title="Done" onClick={() => setTimerNotesOpen(false)}><Check size={11} /></button></div>}
      </div>}
    </section>
  }

  function renderCompactStrip() {
    return <div className={`hud-compact-strip${godModeActive ? ' is-god-mode' : ''}${timerMenuOpen ? ' has-timer-menu' : ''}${compactActionsRestricted ? ' is-focus-active' : ''}`}>
      {godModeActive && <HudGodModeAdornment theme={godModeTheme} />}
      <div className="hud-compact-main">
        <div className="hud-compact-mark"><Gauge size={15} /></div>
      <button type="button" data-testid="hud-tracking-pause-toggle" className={`hud-compact-focus is-${activeIsManual ? `manual-${activeStatus}` : timeTracking?.trackingStatus.state || 'waiting'}${godModeActive ? ' is-god-mode' : ''}`} onClick={activeIsManual ? toggleTimer : toggleGlobalTracking} onContextMenu={(event) => { event.preventDefault(); event.stopPropagation(); if (!activeIsGodMode) { setConquerOpen(false); setTimerMenuOpen((open) => !open) } }} disabled={activeIsGodMode || (!activeIsManual && !timeTrackingSettings)} title={activeIsGodMode ? 'Session GOD MODE cannot be paused' : activeIsManual ? `${activeStatus === 'running' ? 'Pause' : 'Resume'} ${activeTimerStyle}; right-click for timer controls` : timeTrackingSettings?.trackingPaused ? universalGodModeActive ? 'Resume activity recording; God Mode blocking stays active · right-click for timer options' : 'Resume tracking · right-click for timer options' : universalGodModeActive ? 'Pause recording; God Mode blocking stays active · right-click for timer options' : 'Pause tracking · right-click for timer options'}>
        {activeIsGodMode ? <ShieldAlert size={12} /> : activeIsManual ? activeStatus === 'running' ? <Pause size={12} /> : <Play size={12} /> : timeTrackingSettings?.trackingPaused ? <Play size={12} /> : <Pause size={12} />}
        <span className="hud-compact-focus-status"><i>{activeIsManual ? `${activeTimerArea?.title ?? 'Work'} · ${activeTimerStyle}${activeStatus === 'paused' ? ' · paused' : ''}` : trackingState === 'auto_tracking' ? 'Work · auto tracking' : trackingState === 'detecting' ? 'Work · detecting' : timeTrackingSettings?.trackingPaused ? 'Work · paused' : 'Work · ready'}</i></span>
        <strong><LiveDuration {...compactTimerProps} /></strong>
        <small className="hud-compact-focus-meta"><i>{activeIsGodMode ? 'Stop or Complete to end' : activeIsManual ? targetMinutes ? `${targetMinutes} min target` : 'No time limit' : trackingState === 'auto_tracking' && activeTimerStyle === 'countdown' && targetMinutes ? `Auto countdown · ${targetMinutes} min` : universalGodModeActive && timeTrackingSettings?.trackingPaused ? 'Blocking only' : trackingState === 'detecting' ? `of ${clock(timeTracking?.trackingStatus.thresholdSeconds ?? 0)}` : 'Right-click · timer'}</i></small>
      </button>
      <div className="hud-compact-divider" />
      <button
        type="button"
        className={`hud-compact-calendar${currentEvent?.transparency === 'transparent' ? ' is-transparent' : ''}`}
        aria-label="Open today's agenda"
        aria-expanded={agendaOpen}
        title={currentEvent ? `${hudEventTimeLabel(currentEvent, hudSnapshot.calendar.timezone, tick)} · ${currentEvent.title}` : "Open today's agenda"}
        onClick={openAgenda}
      >
        <span>{currentEventKind}{currentEvent?.transparency === 'transparent' ? ' · Free' : ''}</span>
        {currentEvent && <time>{hudEventTimeLabel(currentEvent, hudSnapshot.calendar.timezone, tick)}</time>}
        <strong>{currentEvent?.title ?? 'No calendar block'}</strong>
      </button>
      <div className="hud-compact-divider" />
      <div className={`hud-compact-goal ${primaryInputGoal?.companyScope === 'company' ? 'is-company' : 'is-mine'}`} title={primaryInputGoal?.title ?? 'No active input goals'}>
        <div className="hud-compact-goal-kicker"><span>{primaryInputGoal?.companyScope === 'company' ? 'Company input' : 'Primary input'}</span><div className="hud-compact-goal-signals">{goalDaysLeftLabel(primaryInputGoal?.daysLeft) && <em>{goalDaysLeftLabel(primaryInputGoal?.daysLeft)}</em>}{goalMomentumLabel(primaryInputGoal) && (!primaryInputGoal?.momentumWarning || preferences.showGoalWarnings) && <b className={`is-${primaryInputGoal?.momentumState}${primaryInputGoal?.momentumWarning ? ' is-warning' : ''}`}>{goalMomentumLabel(primaryInputGoal)}</b>}</div></div>
        <div><strong>{primaryInputGoal?.title ?? 'No active input goals'}</strong><small>{primaryInputGoal?.inputCompletion == null ? '—' : `${Math.round(primaryInputGoal.inputCompletion)}%`}</small></div>
        <div className="hud-progress-track"><i style={{ width: `${clampPercent(primaryInputGoal?.inputCompletion)}%` }} /></div>
        {!resistanceOpen && !visibleResistancePrompt && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !priorityTasksOpen && preferences.showGoalMetrics && primaryInputGoal && <GoalDriverRows goal={primaryInputGoal} compact />}
      </div>
      <div className={`hud-compact-finance${financeOpen ? ' is-open' : ''}`} aria-label="Business money scoreboard. Right-click for this year's monthly income." onContextMenu={(event) => { event.preventDefault(); event.stopPropagation(); toggleFinancePanel() }} title={`Starting balance ${compactAccountingMoney(hudSnapshot.accounting?.startingBalanceMinor, hudSnapshot.accounting?.currency)} · Current balance ${compactAccountingMoney(hudSnapshot.accounting?.currentBalanceMinor, hudSnapshot.accounting?.currency)} · Net profit made ${compactAccountingMoney(hudSnapshot.accounting?.cumulativeNetProfitMinor, hudSnapshot.accounting?.currency)} · Income this month ${compactAccountingMoney(hudSnapshot.accounting?.currentMonthRevenueMinor, hudSnapshot.accounting?.currency)} · Average monthly revenue ${compactAccountingMoney(hudSnapshot.accounting?.averageMonthlyRevenueMinor, hudSnapshot.accounting?.currency)} · Right-click for monthly income`}>
        <div><span>Balance</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.currentBalanceMinor, hudSnapshot.accounting?.currency)}</strong></div>
        <div className="is-momentum"><span>This month</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.currentMonthRevenueMinor, hudSnapshot.accounting?.currency)}</strong></div>
        <div><span>Avg / mo</span><strong>{compactAccountingMoney(hudSnapshot.accounting?.averageMonthlyRevenueMinor, hudSnapshot.accounting?.currency)}</strong></div>
      </div>
      <div className="hud-compact-score hud-compact-work" data-testid="hud-work-hours"><span>Work today</span><strong>{workArea ? durationLabel(workArea.todaySeconds / 60) : '—'}</strong></div>
        <div className="hud-compact-actions">
        <button type="button" aria-label="Open Conquer" aria-expanded={conquerOpen} title="Conquer · Marketing" onClick={toggleConquerPanel}><Swords size={13} /></button>
        {!compactActionsRestricted && <button type="button" className={`hud-mode-button${preferences.mode === 'goals' ? ' is-active' : ''}`} aria-label="Show Goals" aria-pressed={preferences.mode === 'goals'} title={preferences.mode === 'goals' ? 'Hide Goals' : 'Show Goals'} onClick={() => setMode(preferences.mode === 'goals' ? 'compact' : 'goals')}><Target size={13} /></button>}
        {!compactActionsRestricted && <button type="button" aria-label="Open War Map" title="Open War Map" onClick={() => openHudWarMap()}><MapIcon size={13} /></button>}
        <button type="button" className={`hud-mode-button${preferences.mode === 'kpis' ? ' is-active' : ''}`} aria-label="Show KPI summary" aria-pressed={preferences.mode === 'kpis'} title={preferences.mode === 'kpis' ? 'Hide KPI summary' : 'Show KPI summary'} onClick={() => setMode(preferences.mode === 'kpis' ? 'compact' : 'kpis')}><BarChart3 size={13} /></button>
        <button type="button" className={`hud-priority-tasks-button${priorityTasksOpen ? ' is-active' : ''}`} aria-label={`Show today's priority tasks · ${openPriorityTaskCount} open`} aria-expanded={priorityTasksOpen} title={`Today's priorities · ${openPriorityTaskCount} open`} onClick={togglePriorityTasksPanel}><ListChecks size={13} />{openPriorityTaskCount > 0 && <span>{openPriorityTaskCount}</span>}</button>
        {activeStatus === 'running' && <button type="button" className={`hud-resistance-felt-trigger${visibleResistancePrompt ? ' is-active' : ''}`} aria-label="Resistance felt" title="Resistance felt — keep working" disabled={busy === 'resistance-felt' || Boolean(visibleResistancePrompt)} onClick={feelResistance}><ShieldAlert size={13} /></button>}
        <button type="button" className={`hud-resistance-button${resistanceOpen ? ' is-active' : ''}`} aria-label={`Log resistance · ${resistanceAnalytics.loggedToday} today`} aria-expanded={resistanceOpen} title={`Resistance · ${resistanceAnalytics.loggedToday} today`} onClick={toggleResistanceLogger}><ShieldAlert size={13} /><span>{resistanceAnalytics.loggedToday}</span></button>
        {!compactActionsRestricted && <button type="button" className={identityOpen ? 'is-active' : ''} aria-label="Show identity adoption" aria-expanded={identityOpen} title="Identity adoption" onClick={toggleIdentityPanel}><Fingerprint size={13} /></button>}
        {!compactActionsRestricted && <button type="button" className={whyOpen ? 'is-active hud-why-button' : 'hud-why-button'} aria-label="View my Why" aria-expanded={whyOpen} title="View my Why / Drive Vacuum" onClick={toggleWhyPanel}><Flame size={13} /></button>}
        {!compactActionsRestricted && <button type="button" className={morningOpen ? 'is-active hud-morning-button' : 'hud-morning-button'} aria-label="Morning routine" aria-expanded={morningOpen} title="Morning routine" onClick={toggleMorningPanel}><Sunrise size={13} /></button>}
        {!compactActionsRestricted && <button type="button" className={`hud-penalty-button${penaltyOpen ? ' is-active' : ''}${hudSnapshot.penalties.alert ? ' has-alert' : ''}`} aria-label={`Penalty progress${hudSnapshot.penalties.alert ? ' · penalty due' : ''}`} aria-expanded={penaltyOpen} title="Penalty progress" onClick={togglePenaltyPanel}><TriangleAlert size={13} />{hudSnapshot.penalties.alert && <span>!</span>}</button>}
        {!compactActionsRestricted && <button type="button" aria-label="Expand HUD" title="Expand HUD" onClick={() => setMode('expanded')}><Maximize2 size={13} /></button>}
        {!compactActionsRestricted && <button type="button" aria-label="Hide HUD" title="Hide HUD" onClick={() => hideHudSurface()}><X size={13} /></button>}
        </div>
      </div>
      {progressionRailVisible && progression && <HudProgressionRail progression={progression} penalty={hudSnapshot.penalties} feedback={progressionFeedback} statusMessage={resistanceVerificationMessage} targetReward={targetReward} financials={hudSnapshot.accounting} showHealth={showHealthRail} />}
    </div>
  }

  if (conquerOpen) {
    return <div ref={hudRootRef} data-hud-content-root data-ui-theme={uiTheme} style={hudStyle} className={`focus-hud ${preferences.mode === 'timer' ? 'focus-hud--timer' : 'focus-hud--glance'}`}>
      {preferences.mode === 'timer' ? renderMiniTimer() : renderCompactStrip()}
      <ConquerHudPanel onClose={() => setConquerOpen(false)} />
    </div>
  }

  if (preferences.mode === 'timer') {
    return <div ref={hudRootRef} data-hud-content-root data-ui-theme={uiTheme} data-god-mode-theme={godModeTheme} style={hudStyle} className={`focus-hud focus-hud--timer${godModeActive ? ' is-god-mode' : ''}${snapshot.clickThrough ? ' is-click-through' : ''}`}>
      {snapshot.clickThrough && <div className="hud-click-through-banner"><LockKeyhole size={10} /> Locked · Ctrl+Alt+C to interact</div>}
      {renderMiniTimer()}
      {renderMiniTimerContext()}
      {notice && <div className="hud-notice hud-mini-notice"><span>{notice}</span><button type="button" aria-label="Dismiss" onClick={() => setNotice('')}><X size={11} /></button></div>}
      {renderCompletionReview()}
      {timerMenuOpen && renderCompactTimerMenu()}
      {priorityTasksOpen && <PriorityTasksPanel tasks={priorityTasks} companyTaskKeys={companyPriorityTaskKeys} selectedTaskKey={pickerPriorityTaskKey} timezone={snapshot.calendar.timezone} busy={busy} notice={notice} rewardRates={snapshot.rewardRates.calendarTasks} showRewardValues={showRewardValues} onToggle={togglePriorityTask} onSelect={(task) => assignPriorityTask(calendarTaskKey(task))} onHide={hidePriorityTask} onMove={movePriorityTask} onCreate={createPriorityTask} onReconnect={() => calendarAction('connect', () => window.transcendence.googleCalendar.connect())} onRefresh={() => calendarAction('refresh', () => window.transcendence.googleCalendar.refresh())} onClose={() => setPriorityTasksOpen(false)} />}
      {timerProjectsOpen && <TimerProjectsPanel snapshot={planning.data} loading={planning.isLoading} selectedTaskId={selectedPlanningTaskId} onSelectTask={(task) => assignPriorityTask(`planner:${task.id}`)} onOpenTask={openTimerTaskInMap} onClose={() => setTimerProjectsOpen(false)} />}
    </div>
  }

  if (preferences.mode !== 'expanded') {
    return <div ref={hudRootRef} data-hud-content-root data-ui-theme={uiTheme} data-god-mode-theme={godModeTheme} style={hudStyle} className={`focus-hud ${preferences.mode === 'compact' ? 'focus-hud--compact' : `focus-hud--glance focus-hud--${preferences.mode}`}${godModeActive ? ' is-god-mode' : ''}${snapshot.clickThrough ? ' is-click-through' : ''}`}>
      {identityRepToast && <div className="hud-identity-rep-toast"><Sparkles size={11} /><strong>+{identityRepToast.gained} REP</strong><span>{identityRepToast.title}</span></div>}
      {snapshot.clickThrough && <div className="hud-click-through-banner"><LockKeyhole size={10} /> Locked · Ctrl+Alt+C to interact</div>}
      {renderCompactStrip()}
      {financeOpen && renderFinanceHistoryPanel()}
      {renderCompletionReview()}
      {timerMenuOpen && renderCompactTimerMenu()}
      {renderCalendarReminder()}
      {visibleResistancePrompt && renderResistanceContinuePanel()}
      {resistanceOpen && renderResistancePanel()}
      {morningOpen && !resistanceOpen && !visibleResistancePrompt && <MorningRoutine hud onClose={() => setMorningOpen(false)} />}
      {!visibleResistancePrompt && !resistanceOpen && priorityTasksOpen && <PriorityTasksPanel tasks={priorityTasks} companyTaskKeys={companyPriorityTaskKeys} selectedTaskKey={pickerPriorityTaskKey} timezone={snapshot.calendar.timezone} busy={busy} notice={notice} rewardRates={snapshot.rewardRates.calendarTasks} showRewardValues={showRewardValues} onToggle={togglePriorityTask} onSelect={(task) => assignPriorityTask(calendarTaskKey(task))} onHide={hidePriorityTask} onMove={movePriorityTask} onCreate={createPriorityTask} onReconnect={() => calendarAction('connect', () => window.transcendence.googleCalendar.connect())} onRefresh={() => calendarAction('refresh', () => window.transcendence.googleCalendar.refresh())} onClose={() => setPriorityTasksOpen(false)} />}
      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && identityOpen && !morningOpen && !whyOpen && !penaltyOpen && renderIdentityPanel()}
      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && whyOpen && !penaltyOpen && renderWhyPanel()}
      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && penaltyOpen && renderPenaltyPanel()}
      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && notice && <div className="hud-notice hud-glance-notice"><span>{notice}</span><button type="button" aria-label="Dismiss" onClick={() => setNotice('')}><X size={11} /></button></div>}

      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && preferences.mode === 'goals' && <section className="hud-glance-panel hud-goals-glance" aria-label="Goals summary">
        <BusinessOneThing compact showKpis />
        <header><div><Target size={13} /><span>Goals & Projects</span></div><small>{quarterlyOutputGoals.goals.length} quarterly · {visibleGoals.length} inputs · {planning.data?.projects.filter((project) => projectStage(project) === 'active').length ?? 0} active projects</small></header>
        <div className="hud-goals-glance-list">
          <section className="hud-quarter-goals"><header><strong>Quarterly goals</strong><small>{quarterlyOutputGoals.label}</small></header>
            {quarterlyOutputGoals.goals.map(({ goal, progress }) => <article className={goal.companyScope === 'company' ? 'is-company' : 'is-mine'} key={goal.id}>
              <span>{goal.companyScope === 'company' ? 'Company' : 'Mine'} · Output</span><strong title={String(goal.title)}>{String(goal.title)}</strong>
              {progress && <small>{progress.current === null
                ? dateValueKey(goal.startDate) && String(goal.startDate).slice(0, 10) > planningDate ? `Starts ${new Date(`${String(goal.startDate).slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}` : 'No in-period reading'
                : `${progress.current.toLocaleString(undefined, { maximumFractionDigits: 2 })}${progress.target === null ? '' : ` / ${progress.target.toLocaleString(undefined, { maximumFractionDigits: 2 })}`}${progress.unit ? ` ${progress.unit}` : ''}`}</small>}
              {progress?.completion !== null && progress?.completion !== undefined && <div className="hud-glance-progress"><i style={{ width: `${clampPercent(progress.completion)}%` }} /></div>}
            </article>)}
            {!quarterlyOutputGoals.goals.length && <p className="hud-glance-empty">No Output Goals dated for this quarter.</p>}
          </section>
          {visibleGoals.map((goal, index) => <article className={goal.companyScope === 'company' ? 'is-company' : 'is-mine'} key={goal.id}>
            <header><div><span>{goal.companyScope === 'company' ? 'Company' : index === 0 ? 'Primary' : `Input ${index + 1}`}</span><strong>{goal.title}</strong></div><div className="hud-goal-glance-meta">{goalDaysLeftLabel(goal.daysLeft) && <em>{goalDaysLeftLabel(goal.daysLeft)}</em>}<small>{goal.inputCompletion == null ? '—' : `${Math.round(goal.inputCompletion)}%`}</small></div></header>
            {(!goal.momentumWarning || preferences.showGoalWarnings) && <p className={`hud-goal-momentum is-${goal.momentumState}${goal.momentumWarning ? ' is-warning' : ''}`}>{goal.momentumMessage}<span className="hud-week-progress"> · {(goal.weekProgressDelta ?? 0) > 0 ? '+' : ''}{goal.weekProgressDelta ?? 0}% this week</span></p>}
            {showRewardValues && <small className="hud-reward-stake">Milestone {rewardValueLabel(snapshot.rewardRates.inputGoalMilestone)} · Complete {rewardValueLabel(snapshot.rewardRates.inputGoalCompletion)}</small>}
            <div className="hud-glance-progress"><i style={{ width: `${clampPercent(goal.inputCompletion)}%` }} /></div>
            {preferences.showGoalMetrics && <GoalDriverRows goal={goal} />}
          </article>)}
          {visibleGoals.length === 0 && <p className="hud-glance-empty">No Input Goals selected. Choose them in Expanded → Settings.</p>}
          {planning.data && <ProjectQuickList snapshot={planning.data} onOpenTask={() => openHudWarMap()} />}
        </div>
      </section>}

      {!visibleResistancePrompt && !resistanceOpen && !priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && preferences.mode === 'kpis' && <section className={`hud-glance-panel hud-kpis-glance${trackingGlanceKpis ? ' is-tracking' : ''}`} aria-label="KPI summary">
        <BusinessOneThing compact />
        <header>
          <div><BarChart3 size={13} /><span>KPI summary</span></div>
          <div className="hud-glance-header-actions">
            <div className="hud-kpi-view-switch" aria-label="KPI layout">
              {(['overview', 'details'] as const).map((view) => <button type="button" key={view} aria-pressed={kpiSummaryView === view} onClick={() => {
                if (view === 'overview') setTrackingGlanceKpis(false)
                setKpiSummaryView(view)
                try { localStorage.setItem('hud-kpi-summary-view-v1', view) } catch { /* Keep the control usable if storage is unavailable. */ }
              }}>{view === 'overview' ? 'Fit' : 'Details'}</button>)}
            </div>
            <button type="button" className="hud-end-week-button" title="Freeze this week's Performance report" disabled={Boolean(busy)} onClick={endExecutionWeek}><Archive size={10} /> End week</button>
            <button
              type="button"
              className={trackingGlanceKpis ? 'is-active' : ''}
              aria-label={trackingGlanceKpis ? "Finish tracking today's KPIs" : "Track today's KPIs"}
              aria-pressed={trackingGlanceKpis}
              title={trackingGlanceKpis ? 'Close KPI entry' : "Log today's KPI values"}
              disabled={!hasEditableGlanceKpis}
              onClick={() => setTrackingGlanceKpis((current) => !current)}
            >{trackingGlanceKpis ? <Check size={10} /> : <Edit3 size={10} />}{trackingGlanceKpis ? 'Done' : 'Track'}</button>
          </div>
        </header>
        <div className="hud-kpis-glance-body">
        <CurrentWeekTasks compact />
        <div className={`hud-kpis-glance-grid${kpiSummaryView === 'overview' ? ' hud-kpi-totals' : ''}`}>
          <section>
            <header><div className="hud-kpi-period-heading"><span>Today</span>{showRewardValues && <small>Pool {rewardValueLabel(snapshot.rewardRates.dailyKpi)}</small>}</div><strong>{scoreLabel(snapshot.scores.today)}</strong></header>
            {kpiSummaryView === 'details' && <GoalGroupedGlanceKpis groups={dailyKpiGroups} rewardRate={snapshot.rewardRates.dailyKpi} showRewardValues={showRewardValues} tracking={trackingGlanceKpis} busy={busy} drafts={metricDrafts} periodLabel="Today" emptyCopy="No daily KPIs available." onDraftChange={(kpi, value) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: value }))} onCommit={setMetric} onIncrement={incrementMetric} />}
          </section>
          <section>
            <header><div className="hud-kpi-period-heading"><span>This week</span><small>Day {snapshot.executionWeek.day} of 7 · {snapshot.executionWeek.daysLeft === 0 ? 'Ends today' : `${snapshot.executionWeek.daysLeft} day${snapshot.executionWeek.daysLeft === 1 ? '' : 's'} left`}{showRewardValues ? ` · Pool ${rewardValueLabel(snapshot.rewardRates.weeklyKpi)}` : ''}</small></div><strong>{scoreLabel(snapshot.scores.week)}</strong></header>
            {kpiSummaryView === 'details' && <GoalGroupedGlanceKpis groups={weeklyKpiGroups} rewardRate={snapshot.rewardRates.weeklyKpi} showRewardValues={showRewardValues} tracking={trackingGlanceKpis} busy={busy} drafts={metricDrafts} periodLabel="This week" emptyCopy="No weekly KPIs available." onDraftChange={(kpi, value) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: value }))} onCommit={setMetric} onIncrement={incrementMetric} />}
          </section>
        </div>
        {kpiSummaryView === 'overview' && <HudKpiOverview today={dailyKpiGroups} week={weeklyKpiGroups}
          renderToday={(group) => <GoalGroupedGlanceKpis groups={[group]} rewardRate={snapshot.rewardRates.dailyKpi} rewardKpiCount={dailyPinned.length} showRewardValues={showRewardValues} tracking={false} busy={busy} drafts={metricDrafts} periodLabel="Today" emptyCopy="" onDraftChange={(kpi, value) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: value }))} onCommit={setMetric} onIncrement={incrementMetric} />}
          renderWeek={(group) => <GoalGroupedGlanceKpis groups={[group]} rewardRate={snapshot.rewardRates.weeklyKpi} rewardKpiCount={weeklyPinned.length} showRewardValues={showRewardValues} tracking={false} busy={busy} drafts={metricDrafts} periodLabel="This week" emptyCopy="" onDraftChange={(kpi, value) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: value }))} onCommit={setMetric} onIncrement={incrementMetric} />}
        />}
        </div>
      </section>}
    </div>
  }

  return <div ref={hudRootRef} data-hud-content-root data-ui-theme={uiTheme} data-god-mode-theme={godModeTheme} style={hudStyle} className={`focus-hud focus-hud--expanded${godModeActive ? ' is-god-mode' : ''}${snapshot.clickThrough ? ' is-click-through' : ''}`}>
    {identityRepToast && <div className="hud-identity-rep-toast"><Sparkles size={11} /><strong>+{identityRepToast.gained} REP</strong><span>{identityRepToast.title}</span></div>}
    {snapshot.clickThrough && <div className="hud-click-through-banner"><LockKeyhole size={10} /> Click-through locked · Ctrl+Alt+C to unlock</div>}
    <header className="hud-topbar">
      <div className="hud-brand"><span><Gauge size={15} /></span><div><strong>Transcendence</strong><small>Focus HUD</small></div></div>
      {godModeActive && <HudGodModeAdornment inline theme={godModeTheme} />}
      <div className="hud-topbar-actions">
        <button type="button" aria-label="Open Conquer" aria-expanded={conquerOpen} title="Conquer · Marketing" onClick={toggleConquerPanel}><Swords size={13} /></button>
        <div className={`hud-focus-kind-picker${focusKindMenuOpen ? ' is-open' : ''}`}>
          <button type="button" className="hud-timer-mode" title="Choose Focus, Produce, Fitness, Hobby, or a custom timer" aria-haspopup="menu" aria-expanded={focusKindMenuOpen} onClick={() => setFocusKindMenuOpen((open) => !open)}>{selectedTimerArea?.kind === 'work' ? snapshot.preferences.timerMode === 'focus' ? 'FOCUS' : 'PRODUCE' : selectedTimerArea?.title?.toUpperCase() ?? 'FOCUS'}<ChevronDown size={9} /></button>
          {focusKindMenuOpen && <div className="hud-focus-kind-menu" role="menu" aria-label="Choose timer type">
            <button type="button" className={selectedTimerArea?.kind === 'work' && preferences.timerMode === 'focus' ? 'is-active' : ''} onClick={() => selectFocusKind(workArea?.id ?? 'area_work', 'focus')}><span>Focus</span><small>Work · deep focus</small></button>
            <button type="button" className={selectedTimerArea?.kind === 'work' && preferences.timerMode === 'production' ? 'is-active' : ''} onClick={() => selectFocusKind(workArea?.id ?? 'area_work', 'production')}><span>Produce</span><small>Work · output session</small></button>
            {snapshot.areas.filter((area) => area.kind !== 'work').map((area) => <button type="button" className={selectedTimerArea?.id === area.id ? 'is-active' : ''} key={area.id} onClick={() => selectFocusKind(area.id, 'focus')}><i style={{ background: area.color }} /><span>{area.title}</span><small>{area.kind === 'custom' ? 'Custom timer' : `${area.kind} timer`}</small></button>)}
          </div>}
        </div>
        <button type="button" aria-label="Show Input Goals" title="Show Input Goals" onClick={() => setMode('goals')}><Target size={13} /></button>
        <button type="button" aria-label="Open War Map" title="Open War Map" onClick={() => openHudWarMap()}><MapIcon size={13} /></button>
        <button type="button" aria-label="Show KPI summary" title="Show KPI summary" onClick={() => setMode('kpis')}><BarChart3 size={13} /></button>
        <button type="button" className={`hud-priority-tasks-button${priorityTasksOpen ? ' is-active' : ''}`} aria-label={`Show today's priority tasks · ${openPriorityTaskCount} open`} aria-expanded={priorityTasksOpen} title={`Today's priorities · ${openPriorityTaskCount} open`} onClick={togglePriorityTasksPanel}><ListChecks size={13} />{openPriorityTaskCount > 0 && <span>{openPriorityTaskCount}</span>}</button>
        <button type="button" className={`hud-resistance-button${resistanceOpen ? ' is-active' : ''}`} aria-label={`Log resistance · ${resistanceAnalytics.loggedToday} today`} aria-expanded={resistanceOpen} title={`Resistance · ${resistanceAnalytics.loggedToday} today`} onClick={toggleResistanceLogger}><ShieldAlert size={13} /><span>{resistanceAnalytics.loggedToday}</span></button>
        <button type="button" className={identityOpen ? 'is-active' : ''} aria-label="Show identity adoption" aria-expanded={identityOpen} title="Identity adoption" onClick={toggleIdentityPanel}><Fingerprint size={13} /></button>
        <button type="button" className={whyOpen ? 'is-active hud-why-button' : 'hud-why-button'} aria-label="View my Why" aria-expanded={whyOpen} title="View my Why / Drive Vacuum" onClick={toggleWhyPanel}><Flame size={13} /></button>
        <button type="button" className={morningOpen ? 'is-active hud-morning-button' : 'hud-morning-button'} aria-label="Morning routine" aria-expanded={morningOpen} title="Morning routine" onClick={toggleMorningPanel}><Sunrise size={13} /></button>
        <button type="button" className={`hud-penalty-button${penaltyOpen ? ' is-active' : ''}${hudSnapshot.penalties.alert ? ' has-alert' : ''}`} aria-label={`Penalty progress${hudSnapshot.penalties.alert ? ' · penalty due' : ''}`} aria-expanded={penaltyOpen} title="Penalty progress" onClick={togglePenaltyPanel}><TriangleAlert size={13} />{hudSnapshot.penalties.alert && <span>!</span>}</button>
        <button type="button" aria-label="Collapse HUD" title="Compact strip" onClick={() => setMode('compact')}><Minimize2 size={13} /></button>
        <button type="button" aria-label="Hide HUD" title="Hide HUD" onClick={() => hideHudSurface()}><X size={13} /></button>
      </div>
    </header>
    {progressionRailVisible && progression && <HudProgressionRail progression={progression} penalty={hudSnapshot.penalties} feedback={progressionFeedback} statusMessage={resistanceVerificationMessage} targetReward={targetReward} financials={hudSnapshot.accounting} showHealth={showHealthRail} />}

    {renderCalendarReminder()}

    {notice && <div className="hud-notice"><span>{notice}</span><button type="button" aria-label="Dismiss" onClick={() => setNotice('')}><X size={11} /></button></div>}

    <section className="hud-focus-ribbon">
      <button type="button" data-testid="hud-manual-focus-toggle" className={`hud-focus-toggle is-${activeStatus}${activeIsGodMode ? ' is-god-mode' : ''}`} onClick={toggleTimer} disabled={busy === 'focus' || activeIsGodMode} title={activeIsGodMode ? 'GOD MODE cannot be paused' : undefined}>
        {activeIsGodMode ? <ShieldAlert size={15} /> : activeStatus === 'running' ? <Pause size={15} /> : <Play size={15} />}
        <span>{activeIsGodMode ? 'GOD MODE' : activeFocus ? `${activeTimerArea?.title ?? 'Work'} · ${activeTimerStyle}` : focusLabel}</span>
      </button>
      <div className="hud-focus-time"><strong><LiveDuration {...activeTimerProps} /></strong><span>{activeFocus ? String(activeFocus.taskTitle ?? 'Unassigned focus') : 'Ready for a focus sprint'}</span></div>
      {!activeFocus && <div className={`hud-focus-start-options${selectedTimerArea?.kind === 'work' ? ' is-work-timer' : ' is-area-timer'}`}>
        {selectedTimerArea?.kind === 'work' ? <>
          {renderPriorityTaskPicker()}
          <input className="hud-focus-title-input" aria-label="Focus session title" placeholder="Session title" value={focusTitle} onChange={(event) => setFocusTitle(event.target.value)} />
          <select className="hud-focus-label-select" aria-label="Focus label" value={focusLabelId} onChange={(event) => setFocusLabelId(event.target.value)}><option value="">No label</option>{timeTracking?.labels.filter((label) => label.active).map((label) => <option key={label.id} value={label.id}>{label.title}</option>)}</select>
        </> : <><span className="hud-focus-area-lock" title={`${selectedTimerArea?.title ?? 'Area'} timer · stored without Work labels`}><i style={{ background: selectedTimerArea?.color }} />{selectedTimerArea?.title} area</span>{renderPriorityTaskPicker()}</>}
        {selectedTimerArea && selectedTimerArea.kind !== 'work' && <select className="hud-focus-style-select" aria-label={`${selectedTimerArea.title} timer direction`} title="Timer type" value={timerMenuMode} onChange={(event) => setTimerMenuMode(event.target.value as 'countdown' | 'stopwatch')}><option value="countdown">Countdown</option><option value="stopwatch">Stopwatch</option></select>}
        {renderCompletionMetricPicker()}
        <label title="Timer duration in minutes"><input aria-label="Focus target minutes" type="number" min="5" step="5" value={focusTarget} onChange={(event) => setFocusTarget(event.target.value)} /><span>min</span></label>
        <label className={`hud-god-mode-option${focusGodMode ? ' is-active' : ''}`} title={!timeTrackingSettings?.watcherEnabled || (timeTrackingSettings.nonFocusLabelIds?.length ?? 0) === 0 ? 'Configure activity tracking and Non-Focus Categories in Time Tracking first' : 'Immediately block every Non-Focus Category; only Stop or Complete ends it'}><input data-testid="hud-god-mode-toggle" aria-label="God Mode" type="checkbox" disabled={!timeTrackingSettings?.watcherEnabled || (timeTrackingSettings.nonFocusLabelIds?.length ?? 0) === 0} checked={focusGodMode} onChange={(event) => setFocusGodMode(event.target.checked)} /><ShieldAlert size={10} /><span>God</span></label>
      </div>}
      {activeFocus && <div className="hud-focus-active-controls">
        {activeIsGodMode && <span className="hud-god-mode-badge" data-testid="hud-god-mode-badge"><ShieldAlert size={9} /> GOD MODE</span>}
        {activeStatus === 'running' && <button type="button" className={`hud-resistance-felt-expanded${visibleResistancePrompt ? ' is-active' : ''}`} disabled={busy === 'resistance-felt' || Boolean(visibleResistancePrompt)} onClick={feelResistance}><ShieldAlert size={10} /> Resistance felt</button>}
        {activeIsNonWorkArea
          ? <span className="hud-focus-area-lock"><i style={{ background: activeTimerArea?.color }} />{activeTimerArea?.title}</span>
          : <label className="hud-focus-label-active"><i style={{ background: timeTracking?.labels.find((label) => label.id === String(activeFocus.labelId ?? ''))?.color || '#696670' }} /><select aria-label="Active focus label" title={activeIsGodMode ? 'Stop or Complete GOD MODE first' : 'Change active focus label'} disabled={activeIsGodMode} value={String(activeFocus.labelId ?? '')} onChange={(event) => { setFocusLabelId(event.target.value); void perform('focus-label', () => window.transcendence.focus.assignLabel(event.target.value || undefined)) }}><option value="">No label</option>{timeTracking?.labels.filter((label) => label.active).map((label) => <option key={label.id} value={label.id}>{label.title}</option>)}</select></label>}
        <div className="hud-focus-actions">
          <button type="button" title="Stop session" onClick={() => void perform('focus', () => window.transcendence.focus.stop(false))}><Square size={12} /> Stop</button>
          <button type="button" className="complete" title="Complete session" onClick={() => void perform('focus', () => window.transcendence.focus.stop(true))}><Check size={12} /> Complete</button>
        </div>
      </div>}
      <div className="hud-focus-stat" data-testid="hud-work-hours"><span>Work today</span><strong>{workArea ? durationLabel(workArea.todaySeconds / 60) : '—'}</strong></div>
      <div className="hud-focus-stat" data-testid="hud-focus-score"><span>Focus score</span><strong>{timeTrackingSettings?.watcherEnabled && (timeTracking?.focusEvidence.scoredSeconds ?? 0) > 0 ? `${Math.round(timeTracking?.focusEvidence.focusPercent ?? 0)}%` : '—'}</strong><small>{timeTrackingSettings?.watcherEnabled && (timeTracking?.focusEvidence.scoredSeconds ?? 0) > 0 ? 'Scored activity' : 'Not enough evidence'}</small></div>
    </section>

    {renderCompletionReview()}

    {visibleResistancePrompt && renderResistanceContinuePanel()}

    <nav className="hud-tabs" aria-label="HUD views">
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'overview' ? 'active' : ''} onClick={() => openTab('overview')}><Gauge size={13} /> Overview</button>
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'tracker' ? 'active' : ''} onClick={() => openTab('tracker')}><BarChart3 size={13} /> Tracker <span>{trackerKpis.length}</span></button>
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'accounting' ? 'active' : ''} onClick={() => openTab('accounting')}><Coins size={13} /> Account</button>
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'areas' ? 'active' : ''} onClick={() => openTab('areas')}><Layers3 size={13} /> Areas <span>{snapshot.areas.length}</span></button>
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'rewards' ? 'active' : ''} onClick={() => openTab('rewards')}><Gift size={13} /> Rewards <span>{progression?.coins ?? 0}</span></button>
      <button type="button" className={!agendaOpen && !priorityTasksOpen && !penaltyOpen && tab === 'settings' ? 'active' : ''} onClick={() => openTab('settings')}><SlidersHorizontal size={13} /> Settings</button>
    </nav>

    <main className="hud-content">
      {agendaOpen && <AgendaPanel calendar={snapshot.calendar} dayStartTime={preferences.dayStartTime} dayEndTime={preferences.dayEndTime} now={tick} onClose={dismissAgenda} />}
      {priorityTasksOpen && <PriorityTasksPanel tasks={priorityTasks} companyTaskKeys={companyPriorityTaskKeys} selectedTaskKey={pickerPriorityTaskKey} timezone={snapshot.calendar.timezone} busy={busy} notice={notice} rewardRates={snapshot.rewardRates.calendarTasks} showRewardValues={showRewardValues} expanded onToggle={togglePriorityTask} onSelect={(task) => assignPriorityTask(calendarTaskKey(task))} onHide={hidePriorityTask} onMove={movePriorityTask} onCreate={createPriorityTask} onReconnect={() => calendarAction('connect', () => window.transcendence.googleCalendar.connect())} onRefresh={() => calendarAction('refresh', () => window.transcendence.googleCalendar.refresh())} onClose={() => setPriorityTasksOpen(false)} />}
      {!priorityTasksOpen && identityOpen && !morningOpen && !whyOpen && !penaltyOpen && renderIdentityPanel(true)}
      {!priorityTasksOpen && whyOpen && !penaltyOpen && renderWhyPanel(true)}
      {morningOpen && <MorningRoutine hud onClose={() => setMorningOpen(false)} />}
      {!priorityTasksOpen && penaltyOpen && renderPenaltyPanel(true)}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'rewards' && progression && <RewardsPanel rewards={pinnedRewards} progression={progression} financials={hudSnapshot.accounting} targetRewardId={preferences.targetRewardId} busy={busy} expanded onClaim={claimHudReward} onTarget={selectTargetReward} />}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'accounting' && renderAccountTracker()}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'areas' && <div className="hud-areas-panel">
        <header className="hud-section-intro"><div><span>Area mastery</span><strong>See where your verified XP is compounding.</strong></div><small>Main XP · attributed by evidence</small></header>
        <AreaMasteryCards areas={snapshot.areas} compact />
      </div>}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'overview' && <div className="hud-overview">
        <CalendarPanel
          calendar={snapshot.calendar}
          now={tick}
          busy={busy}
          onImport={() => calendarAction('import', () => window.transcendence.googleCalendar.importCredentials())}
          onConnect={() => calendarAction('connect', () => window.transcendence.googleCalendar.connect())}
          onRefresh={() => calendarAction('refresh', () => window.transcendence.googleCalendar.refresh())}
          onDisconnect={() => calendarAction('disconnect', () => window.transcendence.googleCalendar.disconnect())}
          onSelectCalendars={(ids) => calendarAction('select', () => window.transcendence.googleCalendar.setSelectedCalendarIds(ids))}
          onOpenAgenda={openAgenda}
        />

        <section className="hud-card hud-output-card hud-output-card--daily">
          <header className="hud-card-heading"><div><Target size={14} /><span>Today</span></div><strong>{scoreLabel(snapshot.scores.today)}</strong></header>
          {showRewardValues && <small className="hud-reward-stake">Completion pool · {rewardValueLabel(snapshot.rewardRates.dailyKpi)}</small>}
          <div className="hud-kpi-stack">{dailyPinned.map((kpi) => <KpiProgress key={kpi.sourceId ?? kpi.metricId} kpi={kpi} />)}{dailyPinned.length === 0 && <p className="hud-empty-copy">No daily Output metrics configured.</p>}</div>
          <button type="button" className="hud-card-link" onClick={() => setTab('tracker')}>Open tracker <ChevronRight size={12} /></button>
        </section>

        <section className="hud-card hud-output-card hud-output-card--weekly">
          <header className="hud-card-heading"><div><BarChart3 size={14} /><span>This week</span></div><strong>{scoreLabel(snapshot.scores.week)}</strong></header>
          {showRewardValues && <small className="hud-reward-stake">Completion pool · {rewardValueLabel(snapshot.rewardRates.weeklyKpi)}</small>}
          <div className="hud-kpi-stack">{weeklyPinned.map((kpi) => <KpiProgress key={kpi.sourceId ?? kpi.metricId} kpi={kpi} />)}{weeklyPinned.length === 0 && <p className="hud-empty-copy">No weekly Output metrics configured.</p>}</div>
          <button type="button" className="hud-card-link" onClick={() => setTab('tracker')}>Open tracker <ChevronRight size={12} /></button>
        </section>

        <AreaMasteryStrip areas={snapshot.areas} variant="hud" action={<button type="button" onClick={() => setTab('areas')}>View Areas <ChevronRight size={11} /></button>} />

        <section className="hud-card hud-goals-card">
          <header className="hud-card-heading"><div><Target size={14} /><span>Input Goals</span></div><small>{visibleGoals.length} shown</small></header>
          <div className="hud-goal-list">{visibleGoals.map((goal) => <article className={goal.companyScope === 'company' ? 'is-company' : 'is-mine'} key={goal.id}>
            <header><div><strong>{goal.title} <span className={`hud-scope-tag ${goal.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{goal.companyScope === 'company' ? 'Company' : 'Mine'}</span></strong>{preferences.showGoalMetrics && <span>{goal.inputSummary}</span>}</div><small>{goalDaysLeftLabel(goal.daysLeft) ?? (goal.deadline ? dateLabel(goal.deadline) : goal.priority)}</small></header>
            {goal.inputCompletion != null && <div className="hud-goal-progress"><span>Progress</span><div><i style={{ width: `${clampPercent(goal.inputCompletion)}%` }} /></div><strong>{Math.round(goal.inputCompletion)}%</strong></div>}
            {preferences.showGoalMetrics && <GoalDriverRows goal={goal} />}
            {(!goal.momentumWarning || preferences.showGoalWarnings) && <p className={`hud-goal-momentum is-${goal.momentumState}${goal.momentumWarning ? ' is-warning' : ''}`}>{goal.momentumMessage}</p>}
            {showRewardValues && <small className="hud-reward-stake">Milestone {rewardValueLabel(snapshot.rewardRates.inputGoalMilestone)} · Complete {rewardValueLabel(snapshot.rewardRates.inputGoalCompletion)}</small>}
          </article>)}{visibleGoals.length === 0 && <p className="hud-empty-copy">No active input goals. Create one in Input Goals.</p>}</div>
        </section>

        <section className="hud-card hud-resistance-card">
          <header className="hud-card-heading"><div><ShieldAlert size={14} /><span>Resistance training</span></div><small>{resistanceAnalytics.workAfterResistanceSamples} work-after sample{resistanceAnalytics.workAfterResistanceSamples === 1 ? '' : 's'}</small></header>
          <div className="hud-resistance-stat-grid">
            <article><span>Today</span><strong>{resistanceAnalytics.loggedToday}</strong><small>logged</small></article>
            <article><span>This week</span><strong>{resistanceAnalytics.loggedWeek}</strong><small>logged</small></article>
            <article><span>This month</span><strong>{resistanceAnalytics.loggedMonth}</strong><small>logged</small></article>
            <article><span>Failed</span><strong>{resistanceAnalytics.failedTotal}</strong><small>{resistanceAnalytics.failedToday} today</small></article>
            <article className="is-victory"><span>Overcame</span><strong>{resistanceAnalytics.overcameTotal}</strong><small>{Math.round(resistanceAnalytics.overcomeRate)}% conversion</small></article>
            <article className="is-continuation"><span>Avg work after</span><strong>{resistanceAnalytics.workAfterResistanceSamples ? trackedDurationLabel(resistanceAnalytics.averageWorkAfterResistanceSeconds) : '—'}</strong><small>per victory</small></article>
          </div>
          <div className="hud-resistance-conversion"><div><i style={{ width: `${clampPercent(resistanceAnalytics.overcomeRate)}%` }} /></div><span><Sparkles size={10} />{resistanceAnalytics.loggedTotal === 0 ? 'Name it. Beat it. Return to work.' : resistanceAnalytics.overcomeRate >= 100 ? 'Every encounter became action.' : `${resistanceAnalytics.overcameTotal} of ${resistanceAnalytics.loggedTotal} encounters converted into work.`}</span></div>
        </section>
      </div>}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'tracker' && <div className="hud-tracker">
        <header className="hud-section-intro"><div><span>Live KPI entry</span><strong>Update the numbers without leaving your work.</strong></div><small>Changes sync to goals and dashboard progress.</small></header>
        <section className="hud-fitness-tracker">
          <header>
            <div><Dumbbell size={13} /><span>Fitness tracker</span><strong>Today</strong></div>
            <small>{snapshot.fitness.missingInputs.length ? `${snapshot.fitness.missingInputs.length} inputs missing` : 'Deficit calculation complete'}</small>
          </header>
          <div className="hud-fitness-summary" aria-label="Fitness summary">
            <article><span>Deficit</span><strong>{snapshot.fitness.deficit == null ? '—' : `${snapshot.fitness.deficit.toLocaleString()} kcal`}</strong></article>
            <article><span>BMR</span><strong>{snapshot.fitness.bmr == null ? '—' : `${snapshot.fitness.bmr.toLocaleString()} kcal`}</strong></article>
            <article><span>NEAT</span><strong>{snapshot.fitness.neat == null ? '—' : `${snapshot.fitness.neat.toLocaleString()} kcal`}</strong></article>
            {workoutKpi?.editable && <article className="hud-fitness-workout"><span>Workout</span><button type="button" className={`hud-boolean-toggle${kpiTodayContribution(workoutKpi) ? ' is-done' : ''}`} disabled={busy === `metric-${workoutKpi.metricId}`} onClick={() => setMetric(workoutKpi, kpiTodayContribution(workoutKpi) ? 0 : 1)}>{kpiTodayContribution(workoutKpi) ? <CheckCircle2 size={13} /> : <Circle size={13} />}{kpiTodayContribution(workoutKpi) ? 'Done today' : 'Mark done'}</button></article>}
          </div>
          <div className="hud-fitness-body" aria-label="Body composition">
            <header><HeartPulse size={12} /><div><strong>Body composition</strong><span>Today</span></div></header>
            <article><span>Body fat</span><strong>{snapshot.fitness.bodyFatPercent == null ? '—' : `${snapshot.fitness.bodyFatPercent}%`}</strong></article>
            <article><span>Shoulder width</span><strong>{snapshot.fitness.shoulderWidthCm == null ? '—' : `${snapshot.fitness.shoulderWidthCm} cm`}</strong></article>
            <article><span>Waist</span><strong>{snapshot.fitness.waistCm == null ? '—' : `${snapshot.fitness.waistCm} cm`}</strong></article>
            <article><span>V-taper ratio</span><strong>{snapshot.fitness.shoulderWidthToWaistRatio == null ? '—' : snapshot.fitness.shoulderWidthToWaistRatio.toFixed(3)}</strong><small>width ÷ waist</small></article>
          </div>
          <div className="hud-fitness-sleep" aria-label="Sleep tracker">
            <header><BedDouble size={12} /><div><strong>Sleep</strong><span>{snapshot.sleep.current ? 'Last night' : 'Not logged'}</span></div><button type="button" aria-label={snapshot.sleep.current ? 'Edit sleep in HUD' : 'Log sleep in HUD'} onClick={openSleepEditor}>{snapshot.sleep.current ? 'Edit' : 'Log'}</button></header>
            <article><span>Asleep</span><strong>{snapshot.sleep.current ? durationLabel(snapshot.sleep.current.sleepMinutes) : '—'}</strong></article>
            <article><span>Score</span><strong>{snapshot.sleep.current?.sleepScore ?? '—'}</strong></article>
            <article><span>REM</span><strong>{snapshot.sleep.current?.remMinutes == null ? '—' : durationLabel(snapshot.sleep.current.remMinutes)}</strong></article>
            <article><span>Deep</span><strong>{snapshot.sleep.current?.deepMinutes == null ? '—' : durationLabel(snapshot.sleep.current.deepMinutes)}</strong></article>
            <article><span>7-day avg</span><strong>{snapshot.sleep.averages7d.sleepMinutes == null ? '—' : durationLabel(snapshot.sleep.averages7d.sleepMinutes)}</strong></article>
            {sleepEditorOpen && sleepDraft && <form className="hud-sleep-editor" onSubmit={(event) => { event.preventDefault(); saveHudSleep() }}>
              <label><span>Wake date</span><input aria-label="HUD wake date" type="date" value={sleepDraft.date} onChange={(event) => setSleepField('date', event.target.value)} /></label>
              <label><span>Bedtime</span><input aria-label="HUD bedtime" type="datetime-local" value={sleepDraft.bedtime} onChange={(event) => setSleepField('bedtime', event.target.value)} /></label>
              <label><span>Wake time</span><input aria-label="HUD wake time" type="datetime-local" value={sleepDraft.wakeTime} onChange={(event) => setSleepField('wakeTime', event.target.value)} /></label>
              <label><span>Awake during sleep</span><input aria-label="HUD awake hours" type="number" min="0" max="24" step="0.05" value={sleepDraft.awakeHours} onChange={(event) => setSleepField('awakeHours', event.target.value)} /><small>hours</small></label>
              <label><span>Sleep score</span><input aria-label="HUD sleep score" type="number" min="0" max="100" step="1" value={sleepDraft.sleepScore} onChange={(event) => setSleepField('sleepScore', event.target.value)} /></label>
              <label><span>REM</span><input aria-label="HUD REM sleep hours" type="number" min="0" max="24" step="0.05" value={sleepDraft.remHours} onChange={(event) => setSleepField('remHours', event.target.value)} /><small>hours</small></label>
              <label><span>Deep</span><input aria-label="HUD deep sleep hours" type="number" min="0" max="24" step="0.05" value={sleepDraft.deepHours} onChange={(event) => setSleepField('deepHours', event.target.value)} /><small>hours</small></label>
              <label><span>Awakenings</span><input aria-label="HUD awakenings" type="number" min="0" step="1" value={sleepDraft.awakenings} onChange={(event) => setSleepField('awakenings', event.target.value)} /></label>
              <div className="hud-sleep-editor-actions"><span>Calculated <strong>{sleepPreviewMinutes == null ? '—' : durationLabel(sleepPreviewMinutes)}</strong></span><button type="button" onClick={() => setSleepEditorOpen(false)}>Cancel</button><button type="submit" disabled={busy === 'sleep-save'}><Check size={11} /> Save sleep</button></div>
            </form>}
          </div>
          <div className="hud-fitness-log">
            {fitnessTrackerKpis.map((kpi) => {
              const editorValue = Number(kpiTodayContribution(kpi)) || 0
              const step = Math.max(0.01, Number(kpi.step) || 1)
              return <article key={kpi.metricId}>
                <div><strong>{kpi.name}</strong><span>{kpi.unit || 'value'}</span></div>
                <div className="hud-number-stepper">
                  <button type="button" aria-label={`Decrease today's ${kpi.name}`} disabled={busy === `metric-${kpi.metricId}`} onClick={() => incrementMetric(kpi, -step)}><Minus size={12} /></button>
                  <label><input aria-label={`Today's ${kpi.name}`} type="number" min="0" step={step} value={metricDrafts[kpi.metricId] ?? String(editorValue)} onChange={(event) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: event.target.value }))} onBlur={(event) => setMetric(kpi, Number(event.target.value))} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur() } }} /><span>{kpi.unit}</span></label>
                  <button type="button" aria-label={`Increase today's ${kpi.name}`} disabled={busy === `metric-${kpi.metricId}`} onClick={() => incrementMetric(kpi, step)}><Plus size={12} /></button>
                </div>
              </article>
            })}
          </div>
          {snapshot.fitness.missingInputs.length > 0 && <p className="hud-fitness-missing">Missing today: {snapshot.fitness.missingInputs.join(', ')}</p>}
        </section>
        {(['daily', 'weekly'] as const).map((cadence) => {
          const metrics = trackerKpis.filter((kpi) => kpi.cadence === cadence)
          return <section className="hud-tracker-group" key={cadence}>
            <header><div><span>{cadence === 'daily' ? 'Today' : 'This week'}</span><strong>{metrics.length} KPI{metrics.length === 1 ? '' : 's'}</strong></div><small><Pin size={10} /> Trackable selection</small></header>
            <div>{metrics.map((kpi) => {
              const todayContribution = kpiTodayContribution(kpi)
              const cumulativeWeek = usesCumulativeWeeklyEntry(kpi)
              const editorValue = Number(kpiEditorValue(kpi)) || 0
              const completed = todayContribution === true || todayContribution === 1
              const step = Math.max(0.01, Number(kpi.step) || 1)
              return <article className="is-pinned" key={kpi.metricId}>
                <button type="button" className="hud-pin-button" aria-label={`Remove ${kpi.name} from Tracker`} title="Remove from Tracker" onClick={() => toggleTrackerMetric(kpi)}><PinOff size={12} /></button>
                <div className="hud-tracker-copy"><strong>{kpi.name}</strong><span>{kpiValueLabel(kpi, kpi.periodValue)} of {kpiValueLabel(kpi, kpi.target)} · {Math.round(kpi.completion)}%</span><div className="hud-progress-track"><i style={{ width: `${clampPercent(kpi.completion)}%` }} /></div></div>
                <div className={`hud-tracker-editor${cadence === 'weekly' ? ' is-weekly' : ''}`}>
                  {cadence === 'weekly' && <span>{cumulativeWeek ? 'Week total · saves today’s difference' : 'Today contribution'}</span>}
                  {kpi.editable && kpi.valueType === 'boolean' && <button type="button" className={`hud-boolean-toggle${completed ? ' is-done' : ''}`} disabled={busy === `metric-${kpi.metricId}`} onClick={() => setMetric(kpi, completed ? 0 : 1)}>{completed ? <CheckCircle2 size={14} /> : <Circle size={14} />}{completed ? 'Done today' : 'Mark today'}</button>}
                  {kpi.editable && kpi.valueType !== 'boolean' && <div className="hud-number-stepper">
                    <button type="button" aria-label={`Decrease ${cumulativeWeek ? "this week's total" : "today's contribution"} for ${kpi.name}`} disabled={busy === `metric-${kpi.metricId}`} onClick={() => incrementMetric(kpi, -step)}><Minus size={12} /></button>
                    <label><input aria-label={cumulativeWeek ? `This week's ${kpi.name} total` : `Today's ${kpi.name} contribution`} type="number" step={step} value={metricDrafts[kpi.metricId] ?? String(editorValue)} onChange={(event) => setMetricDrafts((drafts) => ({ ...drafts, [kpi.metricId]: event.target.value }))} onBlur={(event) => setMetric(kpi, Number(event.target.value))} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur() } }} /><span>{kpi.unit}</span></label>
                    <button type="button" aria-label={`Increase ${cumulativeWeek ? "this week's total" : "today's contribution"} for ${kpi.name}`} disabled={busy === `metric-${kpi.metricId}`} onClick={() => incrementMetric(kpi, step)}><Plus size={12} /></button>
                  </div>}
                  {!kpi.editable && <span className="hud-auto-badge">Automatic</span>}
                </div>
              </article>
            })}{metrics.length === 0 && <p className="hud-empty-copy">No {cadence} KPIs configured.</p>}</div>
          </section>
        })}
      </div>}

      {!priorityTasksOpen && !identityOpen && !morningOpen && !whyOpen && !penaltyOpen && !agendaOpen && tab === 'settings' && <div className="hud-settings">
        <header className="hud-section-intro"><div><span>HUD contents</span><strong>Choose what earns space at a glance.</strong></div><small>Leave a section on automatic and the HUD will choose sensible defaults for you.</small></header>
        <div className="hud-settings-grid">
          <section className="hud-settings-card hud-settings-display">
            <header><div><span>Display</span><strong>Size the HUD for your screen and eyesight.</strong></div></header>
            <p>HUD size changes the window footprint. Text size changes the writing without browser zoom.</p>
            <div className="hud-display-settings">
              <article>
                <div><strong>HUD size</strong><span>More or less screen space</span></div>
                <div className="hud-scale-stepper">
                  <button type="button" aria-label="Decrease HUD size" disabled={busy === 'preferences' || windowScale <= HUD_WINDOW_SCALE_MIN} onClick={() => setDisplayScale('windowScale', windowScale - HUD_SCALE_STEP)}><Minus size={12} /></button>
                  <button type="button" className="hud-scale-reset" aria-label="Reset HUD size to 100 percent" title="Reset HUD size" disabled={busy === 'preferences' || windowScale === 1} onClick={() => setDisplayScale('windowScale', 1)}><strong>{Math.round(windowScale * 100)}%</strong><span>Reset</span></button>
                  <button type="button" aria-label="Increase HUD size" disabled={busy === 'preferences' || windowScale >= HUD_WINDOW_SCALE_MAX} onClick={() => setDisplayScale('windowScale', windowScale + HUD_SCALE_STEP)}><Plus size={12} /></button>
                </div>
              </article>
              <article>
                <div><strong>Text size</strong><span>Larger or smaller HUD writing</span></div>
                <div className="hud-scale-stepper">
                  <button type="button" aria-label="Decrease HUD text size" disabled={busy === 'preferences' || fontScale <= HUD_FONT_SCALE_MIN} onClick={() => setDisplayScale('fontScale', fontScale - HUD_SCALE_STEP)}><Minus size={12} /></button>
                  <button type="button" className="hud-scale-reset" aria-label="Reset HUD text size to 100 percent" title="Reset text size" disabled={busy === 'preferences' || fontScale === 1} onClick={() => setDisplayScale('fontScale', 1)}><strong>{Math.round(fontScale * 100)}%</strong><span>Reset</span></button>
                  <button type="button" aria-label="Increase HUD text size" disabled={busy === 'preferences' || fontScale >= HUD_FONT_SCALE_MAX} onClick={() => setDisplayScale('fontScale', fontScale + HUD_SCALE_STEP)}><Plus size={12} /></button>
                </div>
              </article>
            </div>
            <div className="hud-settings-options hud-display-options">
              <label className={`hud-setting-option${showProgressionRail ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={showProgressionRail} disabled={busy === 'preferences'} onChange={(event) => setPreference({ showProgressionRail: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Level progress</strong><small>Show level, XP, next reward, and active progression penalties beneath every HUD header.</small></span>
                <em>{showProgressionRail ? 'Shown' : 'Hidden'}</em>
              </label>
              <label className={`hud-setting-option${showHealthRail ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={showHealthRail} disabled={busy === 'preferences' || !showProgressionRail} onChange={(event) => setPreference({ showHealthRail: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Health under XP</strong><small>Show HP, pending damage, and the latest damage cause under the level bar.</small></span>
                <em>{showHealthRail ? 'Shown' : 'Hidden'}</em>
              </label>
              <label className={`hud-setting-option${showRewardValues ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={showRewardValues} disabled={busy === 'preferences'} onChange={(event) => setPreference({ showRewardValues: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Show earned rewards</strong><small>Show the XP and Coin value beside priority tasks, KPI pools, and Input Goal milestones.</small></span>
                <em>{showRewardValues ? 'Shown' : 'Hidden'}</em>
              </label>
              <label className={`hud-setting-option${rewardSoundsEnabled ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={rewardSoundsEnabled} disabled={busy === 'preferences'} onChange={(event) => setPreference({ rewardSoundsEnabled: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>RPG reward sound</strong><small>Play one short combined cue whenever verified XP or Coins are earned.</small></span>
                <em>{rewardSoundsEnabled ? 'On' : 'Off'}</em>
              </label>
            </div>
          </section>

          <section className="hud-settings-card hud-settings-detection">
            <header><div><span>Automatic detection</span><strong>Choose how long focused activity must continue before tracking starts.</strong></div></header>
            <p>The compact HUD counts this delay in real time. Use seconds for a faster trigger than the old three-minute default.</p>
            <div className="hud-detection-delay-setting">
              <div><Clock3 size={14} /><span><strong>Detecting timer</strong><small>1 second to 30 minutes</small></span></div>
              <label><input key={timeTrackingSettings?.autoStartThresholdSeconds ?? 180} aria-label="Detecting timer seconds" type="number" min="1" max="1800" step="1" defaultValue={timeTrackingSettings?.autoStartThresholdSeconds ?? 180} disabled={!timeTrackingSettings || busy === 'detecting-delay'} onBlur={(event) => saveDetectingDelay(Number(event.target.value))} onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur() }} /><span>seconds</span></label>
            </div>
            <div className="hud-auto-countdown-setting">
              <label className={`hud-setting-option${timeTrackingSettings?.automaticCountdownEnabled ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={timeTrackingSettings?.automaticCountdownEnabled ?? false} disabled={!timeTrackingSettings || busy === 'automatic-countdown'} onChange={(event) => saveAutomaticCountdown({ automaticCountdownEnabled: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Countdown after detection</strong><small>Start a finite countdown when focused activity passes the detecting delay.</small></span>
                <em>{timeTrackingSettings?.automaticCountdownEnabled ? 'On' : 'Off'}</em>
              </label>
              <label className="hud-auto-countdown-duration">
                <span><strong>Default countdown</strong><small>Used for each new automatically detected work session.</small></span>
                <span><input key={timeTrackingSettings?.automaticCountdownMinutes ?? 60} aria-label="Automatic countdown minutes" type="number" min="1" max="1440" step="1" defaultValue={timeTrackingSettings?.automaticCountdownMinutes ?? 60} disabled={!timeTrackingSettings || busy === 'automatic-countdown' || !timeTrackingSettings.automaticCountdownEnabled} onBlur={(event) => saveAutomaticCountdown({ automaticCountdownMinutes: Number(event.target.value) })} onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur() }} /><em>minutes</em></span>
              </label>
            </div>
          </section>

          <section className="hud-settings-card hud-settings-calendar-window">
            <header><div><span>Calendar day</span><strong>Define what the agenda considers your day.</strong></div></header>
            <p>Events overlapping this window appear in Today's agenda. If the end is earlier than the start, it ends the following day.</p>
            <div className="hud-day-window-settings">
              <label>
                <span>Start of day</span>
                <input aria-label="Start of day" type="time" step="900" value={preferences.dayStartTime} onChange={(event) => setPreference({ dayStartTime: event.target.value })} />
              </label>
              <i />
              <label>
                <span>End of day</span>
                <input aria-label="End of day" type="time" step="900" value={preferences.dayEndTime} onChange={(event) => setPreference({ dayEndTime: event.target.value })} />
              </label>
              {preferences.dayEndTime <= preferences.dayStartTime && <small>Overnight · ends next day</small>}
            </div>
          </section>

          <section className="hud-settings-card hud-settings-automation">
            <header><div><span>Automatic evidence</span><strong>Map local tracking to your own Metrics and Identity databases.</strong></div></header>
            <p>These mappings are stored on this computer. Another user or laptop can choose different records with different names.</p>
            <div className="hud-automation-settings">
              <label>
                <span><strong>Work Today metric</strong><small>Continuously mirrors total tracked work. Hour units receive hours; minute units receive minutes.</small></span>
                <select aria-label="Work Today metric" value={preferences.workTodayMetricId} disabled={busy === 'preferences'} onChange={(event) => setPreference({ workTodayMetricId: event.target.value })}>
                  <option value="">None · do not sync</option>
                  {workMetricOptions.map((kpi) => <option key={kpi.metricId} value={kpi.metricId}>{kpi.name}{kpi.unit ? ` · ${kpi.unit}` : ''}</option>)}
                </select>
              </label>
              <label>
                <span><strong>Resistance victory identity</strong><small>Each Overcame result casts one repetition to this Identity Adoption item.</small></span>
                <select aria-label="Resistance victory identity" value={preferences.resistanceIdentityVoteId} disabled={busy === 'preferences'} onChange={(event) => setPreference({ resistanceIdentityVoteId: event.target.value })}>
                  <option value="">None · statistics only</option>
                  {identityOptions.map((identity) => <option key={identity.id} value={identity.id}>{identity.title}</option>)}
                </select>
              </label>
            </div>
          </section>

          {(['daily', 'weekly'] as const).map((cadence) => {
            const metrics = settingKpis.filter((kpi) => kpi.cadence === cadence)
            const selectedCount = metrics.filter((kpi) => preferences.trackerMetricIds.includes(kpi.metricId)).length
            return <section className="hud-settings-card hud-settings-tracker-card" key={cadence}>
              <header>
                <div><span>{cadence === 'daily' ? 'Daily tracker' : 'Weekly tracker'}</span><strong>{selectedCount} pinned · {metrics.length} available · {trackerKpis.length} total</strong></div>
                {selectedCount > 0 && <button type="button" disabled={busy === 'preferences'} onClick={() => setPreference({ trackerMetricIds: preferences.trackerMetricIds.filter((id) => !metrics.some((kpi) => kpi.metricId === id)) })}>Clear</button>}
              </header>
              <p>Choose any number of {cadence} KPIs to update in Tracker with +, −, or a direct value. Fitness logging is always available in its dedicated Tracker panel. The Output cards still mirror TranscendenceOS.</p>
              <div className="hud-settings-options">
                {metrics.map((kpi) => {
                  const selected = preferences.trackerMetricIds.includes(kpi.metricId)
                  return <label className={`hud-setting-option${selected ? ' is-selected' : ''}`} key={kpi.metricId}>
                    <input type="checkbox" checked={selected} disabled={busy === 'preferences'} onChange={() => toggleTrackerMetric(kpi)} />
                    <span className="hud-setting-switch"><i /></span>
                    <span className="hud-setting-copy"><strong>{kpi.name}</strong><small>{kpiValueLabel(kpi, kpi.periodValue)} of {kpiValueLabel(kpi, kpi.target)}</small></span>
                    <em>{selected ? 'Pinned' : 'Hidden'}</em>
                  </label>
                })}
                {metrics.length === 0 && <p className="hud-empty-copy">No {cadence} metrics are available yet.</p>}
              </div>
            </section>
          })}

          <section className="hud-settings-card hud-settings-goal-details">
            <header><div><span>Goal details</span><strong>Control the extra context shown under Input Goals.</strong></div></header>
            <p>The goal percentage and its single progress bar always remain visible.</p>
            <div className="hud-settings-options">
              <label className={`hud-setting-option${preferences.showGoalWarnings ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={preferences.showGoalWarnings} disabled={busy === 'preferences'} onChange={(event) => setPreference({ showGoalWarnings: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Show goal warnings</strong><small>Show red stalled or regressing messages.</small></span>
                <em>{preferences.showGoalWarnings ? 'Shown' : 'Hidden'}</em>
              </label>
              <label className={`hud-setting-option${preferences.showGoalMetrics ? ' is-selected' : ''}`}>
                <input type="checkbox" checked={preferences.showGoalMetrics} disabled={busy === 'preferences'} onChange={(event) => setPreference({ showGoalMetrics: event.target.checked })} />
                <span className="hud-setting-switch"><i /></span>
                <span className="hud-setting-copy"><strong>Show goal metrics</strong><small>Show each linked metric as current/target.</small></span>
                <em>{preferences.showGoalMetrics ? 'Shown' : 'Hidden'}</em>
              </label>
            </div>
          </section>

          <section className="hud-settings-card hud-settings-goals">
            <header>
              <div><span>Input Goals</span><strong>{visibleGoals.length} of {HUD_INPUT_GOAL_LIMIT} shown</strong></div>
              {preferences.pinnedInputGoalIds.length > 0 && <button type="button" disabled={busy === 'preferences'} onClick={() => setPreference({ pinnedInputGoalIds: [] })}>Use automatic</button>}
            </header>
            <p>{preferences.pinnedInputGoalIds.length === 0
              ? `Automatic is on. The HUD is showing up to ${HUD_INPUT_GOAL_LIMIT} active Input Goals in their current order.`
              : `Show up to ${HUD_INPUT_GOAL_LIMIT}. The first shown goal becomes the primary goal in the compact strip.`}</p>
            <div className="hud-settings-goal-list">
              {inputGoalOptions.map((goal) => {
                const selected = visibleGoalIds.has(goal.id)
                const primary = primaryInputGoal?.id === goal.id
                return <article className={`${selected ? 'is-selected' : ''}${primary ? ' is-primary' : ''}`} key={goal.id}>
                  <label className="hud-setting-goal-select">
                    <input type="checkbox" checked={selected} disabled={busy === 'preferences'} onChange={() => toggleInputGoal(goal.id)} />
                    <span className="hud-setting-switch"><i /></span>
                    <span className="hud-setting-copy"><strong>{goal.title}</strong><small>{preferences.showGoalMetrics ? goal.inputSummary : `${Math.round(goal.inputCompletion ?? 0)}% complete`}</small></span>
                  </label>
                  <span className="hud-setting-visibility">{selected ? 'Shown' : 'Hidden'}</span>
                  {selected && <button type="button" className={primary ? 'is-primary' : ''} disabled={primary || busy === 'preferences'} onClick={() => makePrimaryInputGoal(goal.id)}>{primary ? <><Pin size={11} /> Primary</> : <><Target size={11} /> Make primary</>}</button>}
                </article>
              })}
              {snapshot.goals.length === 0 && <p className="hud-empty-copy">No active Input Goals are available yet.</p>}
            </div>
          </section>

          <section className="hud-settings-card hud-settings-identities">
            <header>
              <div><span>Identity adoption HUD</span><strong>{visibleIdentities.length} shown · {identityOptions.length} available</strong></div>
              {pinnedIdentityVoteIds.length > 0 && <button type="button" disabled={busy === 'preferences'} onClick={() => setPreference({ pinnedIdentityVoteIds: [] })}>Use automatic</button>}
            </header>
            <p>Pin any identities you want behind the Identity button. With automatic on, the first three active identities appear.</p>
            <div className="hud-settings-options">
              {identityOptions.map((identity) => {
                const selected = visibleIdentityIds.has(identity.id)
                return <label className={`hud-setting-option${selected ? ' is-selected' : ''}`} key={identity.id}>
                  <input type="checkbox" checked={selected} disabled={busy === 'preferences'} onChange={() => toggleIdentity(identity.id)} />
                  <span className="hud-setting-switch"><i /></span>
                  <span className="hud-setting-copy"><strong>{identity.title}</strong><small>{identity.reps} of {identity.target} reps · {Math.round(identity.completion)}%{identity.daysLeft !== undefined ? identity.daysLeft < 0 ? ` · ended ${Math.abs(identity.daysLeft)}d ago` : identity.daysLeft === 0 ? ' · ends today' : ` · ${identity.daysLeft}d left` : ''}</small></span>
                  <em>{selected ? 'Pinned' : 'Hidden'}</em>
                </label>
              })}
              {identityOptions.length === 0 && <p className="hud-empty-copy">No active identity adoptions are available yet.</p>}
            </div>
          </section>

          <section className="hud-settings-card hud-settings-rewards">
            <header>
              <div><span>Rewards HUD</span><strong>{pinnedRewards.length} pinned · {progression?.coins ?? 0} coins</strong></div>
              {(preferences.pinnedRewardIds?.length ?? 0) > 0 && <button type="button" disabled={busy === 'preferences'} onClick={() => setPreference({ pinnedRewardIds: [], targetRewardId: '' })}>Clear</button>}
            </header>
            <p>Pin any number of rewards behind the Rewards button. Choose the one you are working toward inside that panel.</p>
            <div className="hud-settings-options">
              {rewardOptions.map((reward) => {
                const selected = (preferences.pinnedRewardIds ?? []).includes(reward.id)
                const targeted = preferences.targetRewardId === reward.id
                return <label className={`hud-setting-option${selected ? ' is-selected' : ''}`} key={reward.id}>
                  <input type="checkbox" checked={selected} disabled={busy === 'preferences'} onChange={() => togglePinnedReward(reward.id)} />
                  <span className="hud-setting-switch"><i /></span>
                  <span className="hud-setting-copy"><strong>{reward.title}</strong><small>{reward.costCoins} coins{reward.requiredLevel ? ` · Level ${reward.requiredLevel}` : ''}{targeted ? ' · Current target' : ''}</small></span>
                  <em>{selected ? 'Pinned' : 'Hidden'}</em>
                </label>
              })}
              {rewardOptions.length === 0 && <p className="hud-empty-copy">No active rewards. Add them on the Rewards page.</p>}
            </div>
          </section>
        </div>
      </div>}

    </main>

    <footer className="hud-footer"><span>{snapshot.focus.recommendation}</span><small>Desktop Timer Widget shortcut · Ctrl+Alt+C click-through · Ctrl+Alt+X hide</small></footer>
  </div>
}

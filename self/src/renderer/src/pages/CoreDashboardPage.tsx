import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { godModeEnforcerAvailable, holefmShell } from '../platform/web-transport'
import { BusinessOneThing, BusinessPolaris } from '../components/BusinessPanel'
import { Link } from 'react-router-dom'
import {
  Archive, ArrowRight, CalendarDays, CheckCircle2, CircleDollarSign, Coins, Dumbbell, Flame, Gauge, HeartPulse,
  Layers3, ShieldAlert, Sparkles, Target, TrendingUp, Trophy
} from 'lucide-react'
import type { AccountingMotivationSummary, CommandCenterSummary, FloorPromotionCandidate, HudGoalProgress, HudSnapshot } from '@shared/contracts'
import {
  EXECUTION_WEEK_ANCHOR_SETTING,
  addDateKeyDays,
  dateValueKey,
  daysLeftLabel,
  executionWeekState,
  localDateKey
} from '@shared/dates'
import { Button, ErrorNotice, Modal } from '../components/ui'
import { useWorkspaceRecords } from '../hooks'
import { DashboardGodModeSwitch } from '../components/DashboardGodModeSwitch'
import { AreaMasteryCards } from '../components/AreaMasteryStrip'
import { useServerSession } from '../platform/session-context'
import './dashboard.css'

function dateLabel(value: unknown): string {
  if (!value) return 'Not set'
  const date = new Date(String(value))
  if (!Number.isFinite(date.getTime())) return String(value)
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function timeRange(start?: string, end?: string): string {
  if (!start) return ''
  const options: Intl.DateTimeFormatOptions = { hour: 'numeric', minute: '2-digit' }
  const from = new Date(start)
  const to = end ? new Date(end) : undefined
  if (!Number.isFinite(from.getTime())) return ''
  return `${from.toLocaleTimeString(undefined, options)}${to && Number.isFinite(to.getTime()) ? `–${to.toLocaleTimeString(undefined, options)}` : ''}`
}

function displayNumber(value: number): string {
  return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(1)
}

function accountingMoney(minor: number | undefined, currency = 'USD'): string {
  if (minor === undefined) return '—'
  const scale = currency === 'VND' ? 0 : currency === 'USDT' ? 6 : 2
  return new Intl.NumberFormat(currency === 'VND' ? 'vi-VN' : 'en-US', {
    style: 'currency',
    currency: currency === 'USDT' ? 'USD' : currency,
    minimumFractionDigits: 0,
    maximumFractionDigits: currency === 'VND' ? 0 : 2
  }).format(minor / 10 ** scale).replace('$', currency === 'USDT' ? 'USDT ' : '$')
}

const clampPercent = (value: number): number => Math.max(0, Math.min(100, value))

function Bar({ value, label, tone }: { value: number; label: string; tone?: 'good' | 'warn' | 'danger' }) {
  return (
    <div className={`dash-bar${tone ? ` is-${tone}` : ''}`} role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)}>
      <i style={{ width: `${clampPercent(value)}%` }} />
    </div>
  )
}

function SectionHead({ icon: Icon, title, sub, to, action }: { icon: typeof Target; title: string; sub?: string; to?: string; action?: string }) {
  return (
    <header className="dash-section-head">
      <div>
        <h2><Icon size={15} />{title}</h2>
        {sub && <p>{sub}</p>}
      </div>
      {to && <Link className="dash-link" to={to}>{action ?? 'Open'} <ArrowRight size={13} /></Link>}
    </header>
  )
}

function greeting(): string {
  const hour = new Date().getHours()
  return hour < 5 ? 'Still up' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}

function openFocusHud(): void {
  // The desktop app and the hole.fm desktop app both open a floating HUD; a plain browser opens a popup.
  if (window.transcendence.runtime.kind === 'desktop' || holefmShell()) {
    void window.transcendence.focus.showHud()
    return
  }
  window.open('#/hud', 'transcendence-hud', 'popup,width=460,height=760')
}

const FLOOR_WAVE_PATH = 'M0 62 C18 62 19 28 39 28 S61 63 82 63 S104 28 125 28 S147 63 166 63 C181 63 184 13 202 13 S221 44 238 44 S250 22 260 22'

function floorValue(value: number | null | undefined, unit?: string): string {
  return `${displayNumber(value ?? 0)}${unit?.trim() ? ` ${unit.trim()}` : ''}`
}

const FLOOR_TONE: Record<CommandCenterSummary['floors'][number]['feedbackState'], 'good' | 'warn' | 'danger' | undefined> = {
  protected: 'good', promotion_ready: 'good', at_risk: 'warn', rebuild: 'danger'
}

function FloorTile({ floor, candidate, onPromote }: {
  floor: CommandCenterSummary['floors'][number]
  candidate?: FloorPromotionCandidate
  onPromote: (candidate: FloorPromotionCandidate) => void
}) {
  const progress = Math.max(0, Math.min(1, floor.completion / 100))
  const wavePoints: Array<[number, number]> = [[0, 62], [39, 28], [82, 63], [125, 28], [166, 63], [202, 13], [238, 44], [260, 22]]
  const scaled = progress * (wavePoints.length - 1)
  const pointIndex = Math.min(wavePoints.length - 2, Math.floor(scaled))
  const eased = (1 - Math.cos((scaled - pointIndex) * Math.PI)) / 2
  const startPoint = wavePoints[pointIndex]!
  const endPoint = wavePoints[pointIndex + 1]!
  const pointerX = (startPoint[0] + (endPoint[0] - startPoint[0]) * eased) / 260 * 100
  const pointerY = (startPoint[1] + (endPoint[1] - startPoint[1]) * eased) / 92 * 100
  const periodLabel = floor.cadence === 'daily' ? 'Today' : floor.cadence === 'weekly' ? 'This week' : 'This month'
  const tone = FLOOR_TONE[floor.feedbackState]
  return (
    <article className="dash-floor">
      <header>
        <div><strong>{floor.name}</strong><span className="h-badge">{floor.cadence}</span></div>
        <span className={`h-badge${tone ? ` is-${tone}` : ''}`}>{floor.feedbackState.replaceAll('_', ' ')}</span>
      </header>
      <div className="dash-floor-chart">
        <svg viewBox="0 0 260 92" preserveAspectRatio="none" role="img" aria-label={`${floor.name}: confirmed floor ${floorValue(floor.confirmed, floor.unit)}, ${periodLabel.toLowerCase()} ${floorValue(floor.current, floor.unit)}`}>
          <line x1="0" x2="260" y1="66" y2="66" className="dash-floor-baseline" />
          <path d={FLOOR_WAVE_PATH} className="dash-floor-guide" />
          <path d={FLOOR_WAVE_PATH} className="dash-floor-progress" pathLength="1" style={{ strokeDasharray: `${Math.max(0.015, progress)} 1` }} />
        </svg>
        <span className="dash-floor-pointer" style={{ left: `${pointerX}%`, top: `${pointerY}%` }} />
      </div>
      <div className="dash-floor-values">
        <div><small>{periodLabel}</small><b>{floorValue(floor.current, floor.unit)}</b></div>
        <div><small>Confirmed floor</small><b>{floorValue(floor.confirmed, floor.unit)}</b></div>
        <div><small>Next floor</small><b>{floorValue(floor.desired, floor.unit)}</b></div>
      </div>
      <footer>
        <span>{floor.reliability}% reliable</span>
        <span>{floor.streak} streak</span>
        <span className={floor.delta >= 0 ? 'is-good' : 'is-danger'}>{floor.delta >= 0 ? '+' : ''}{displayNumber(floor.delta)} {floor.cadence}</span>
        <span>{floor.promotionReps}/{floor.promotionRepsRequired} reps</span>
      </footer>
      {candidate && <button type="button" className="h-btn is-sm" onClick={() => onPromote(candidate)}>Review {candidate.kind === 'deload' ? 'deload' : 'promotion'}</button>}
    </article>
  )
}

function InputGoalList({ goals }: { goals: HudGoalProgress[] }) {
  if (!goals.length) return <div className="h-empty">Create an Input Goal and connect only the KPIs or Floors that drive it.</div>
  return (
    <div className="dash-goals">
      {goals.map((goal) => {
        const drivers = goal.drivers.filter((driver) => driver.kind === 'metric' || driver.kind === 'floor')
        const completion = drivers.length ? drivers.reduce((sum, driver) => sum + driver.completion, 0) / drivers.length : (goal.inputCompletion ?? 0)
        const overdue = (goal.daysLeft ?? 0) < 0
        const tone = goal.momentumWarning ? 'warn' : completion >= 100 ? 'good' : undefined
        return (
          <Link className="dash-goal-row" to="/database/db_input_goals" key={goal.id}>
            <div className="dash-goal-main">
              <div className="dash-goal-title"><strong>{goal.title}</strong>{goal.priority && <span className="h-badge">{goal.priority}</span>}</div>
              <span className={`dash-goal-momentum${goal.momentumWarning ? ' is-warn' : ''}`}>{goal.celebration ? `${goal.celebration} ` : ''}{goal.momentumMessage}</span>
              {drivers.length > 0 && <div className="dash-goal-drivers">{drivers.map((driver) => (
                <span key={`${driver.kind}:${driver.id}`}>{driver.name} <b>{displayNumber(driver.current)}/{displayNumber(driver.target)}{driver.unit ? ` ${driver.unit}` : ''}</b></span>
              ))}</div>}
            </div>
            <div className="dash-goal-progress">
              <div><b>{Math.round(completion)}%</b>{daysLeftLabel(goal.deadline) && <small className={overdue ? 'is-danger' : ''}>{daysLeftLabel(goal.deadline)}</small>}</div>
              <Bar value={completion} label={`${goal.title} progress`} tone={tone} />
            </div>
          </Link>
        )
      })}
    </div>
  )
}

function OutputList({ items }: { items: CommandCenterSummary['todayOutput'] }) {
  if (!items.length) return <p className="dash-quiet">No KPI targets for this period.</p>
  return (
    <ul className="dash-output">
      {items.slice(0, 4).map((item) => {
        const percent = item.target ? item.current / item.target * 100 : 0
        return <li key={item.id}><span>{item.name}</span><b>{displayNumber(item.current)}/{displayNumber(item.target)}</b><Bar value={percent} label={item.name} tone={percent >= 100 ? 'good' : undefined} /></li>
      })}
      {items.length > 4 && <li className="dash-quiet">+{items.length - 4} more</li>}
    </ul>
  )
}

function MoneyStrip({ financials }: { financials?: AccountingMotivationSummary }) {
  const currency = financials?.currency ?? 'USD'
  const cells: Array<[string, number | undefined, string, string?]> = [
    ['Current balance', financials?.currentBalanceMinor, 'Across active business accounts'],
    ['Net profit made', financials?.cumulativeNetProfitMinor, 'Lifetime income minus expenses and FX', (financials?.cumulativeNetProfitMinor ?? 0) < 0 ? 'is-danger' : 'is-good'],
    ['Income this month', financials?.currentMonthRevenueMinor, 'Gross posted business income'],
    ['Avg revenue / month', financials?.averageMonthlyRevenueMinor, `${financials?.recordedMonths ?? 0} recorded month${financials?.recordedMonths === 1 ? '' : 's'}`],
    ['Reward allowance', financials?.rewardAllowanceMinor, '5% of actual net profit'],
    ['Starting balance', financials?.startingBalanceMinor, 'Opening capital, never profit']
  ]
  return (
    <div className="h-stat-strip">
      {cells.map(([label, value, sub, tone]) => (
        <div className="h-stat" key={label}>
          <span className="h-stat-label">{label}</span>
          <span className={`h-stat-value dash-money ${tone ?? ''}`}>{accountingMoney(value, currency)}</span>
          <span className="h-stat-sub">{sub}</span>
        </div>
      ))}
    </div>
  )
}

function CalendarCard({ snapshot }: { snapshot?: HudSnapshot }) {
  const event = snapshot?.calendar.current ?? snapshot?.calendar.next
  return (
    <section className="h-card dash-card">
      <SectionHead icon={CalendarDays} title="Calendar" to="/calendar" />
      {event ? (
        <div className="dash-now">
          <span className={`h-badge${snapshot?.calendar.current ? ' is-good' : ''}`}>{snapshot?.calendar.current ? 'Now' : 'Next'}</span>
          <strong>{event.title}</strong>
          <small>{timeRange(event.start, event.end)}</small>
        </div>
      ) : <p className="dash-quiet">{snapshot?.calendar.message ?? 'No upcoming calendar block.'}</p>}
      {Boolean(snapshot?.calendar.agenda.length) && (
        <ul className="dash-agenda">
          {snapshot!.calendar.agenda.slice(0, 4).map((item) => <li key={item.id}><span>{item.title}</span><small>{timeRange(item.start, item.end)}</small></li>)}
        </ul>
      )}
    </section>
  )
}

export function CoreDashboardPage() {
  const queryClient = useQueryClient()
  const session = useServerSession()
  const command = useQuery({ queryKey: ['command-center'], queryFn: () => window.transcendence.execution.commandCenter(), refetchInterval: 60_000 })
  const hud = useQuery({ queryKey: ['hud-snapshot'], queryFn: () => window.transcendence.hud.getSnapshot(), refetchInterval: 60_000 })
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => window.transcendence.settings.get() })
  const promotions = useQuery({ queryKey: ['floor-promotions'], queryFn: () => window.transcendence.metrics.floorPromotions() })
  const floors = useWorkspaceRecords('db_floors')
  const outcomeGoals = useWorkspaceRecords('db_goals')
  const inputGoals = useWorkspaceRecords('db_input_goals')
  const [promotion, setPromotion] = useState<FloorPromotionCandidate>()
  const [completingGoalId, setCompletingGoalId] = useState('')
  const [goalCompletionError, setGoalCompletionError] = useState<unknown>()
  const [goalRewardFeedback, setGoalRewardFeedback] = useState<{ title: string; xp: number; coins: number }>()
  useEffect(() => window.transcendence.hud.onChanged(() => {
    // HUD signals can be frequent; refresh only the cheap snapshot. The command
    // centre keeps its own 60-second refresh and mutation invalidations.
    void queryClient.invalidateQueries({ queryKey: ['hud-snapshot'] })
  }), [queryClient])

  if (!command.data) return <div className="h-page-loading" aria-busy="true" />
  const data = command.data
  const snapshot = hud.data
  const activeGoals = outcomeGoals.records.filter((goal) => goal.status === 'Active')
  const todayKey = localDateKey()
  const executionWeek = executionWeekState(todayKey, dateValueKey(settings.data?.[EXECUTION_WEEK_ANCHOR_SETTING]))
  const progression = snapshot?.progression
  const levelPercent = progression && progression.requiredXp > 0 ? clampPercent(progression.currentLevelXp / progression.requiredXp * 100) : 0
  const resistance = snapshot?.resistance.analytics
  const fitness = data.fitness
  const identityRepsToday = snapshot?.identities.reduce((sum, identity) => sum + identity.todayReps, 0) ?? 0
  const cadenceOrder = { daily: 0, weekly: 1, monthly: 2 }
  const visibleFloors = data.floors
    .filter((floor) => floor.showOnDashboard !== false && floors.records.some((record) => record.id === floor.id && record.status !== 'Paused'))
    .sort((left, right) => cadenceOrder[left.cadence] - cadenceOrder[right.cadence] || left.name.localeCompare(right.name))
  const firstName = session?.status.account?.name.split(' ')[0]

  async function setExecutionWeekStart(startDate: string): Promise<void> {
    if (!dateValueKey(startDate)) return
    await window.transcendence.settings.set(EXECUTION_WEEK_ANCHOR_SETTING, startDate)
    await queryClient.invalidateQueries()
  }

  async function endExecutionWeek(): Promise<void> {
    if (!window.confirm('End and freeze this execution week now? The result is saved even when it is below 100%.')) return
    await window.transcendence.performance.endWeek()
    await queryClient.invalidateQueries()
  }

  async function completeOutcomeGoal(goal: Record<string, unknown> & { id: string }): Promise<void> {
    const title = String(goal.title ?? 'Outcome Goal')
    const configuredXp = Math.max(0, Math.round(Number(goal.xpReward ?? 0) || 0))
    const configuredCoins = Math.max(0, Math.round(Number(goal.coinReward ?? 0) || 0))
    const reward = configuredXp || configuredCoins ? ` and earn ${configuredXp} XP + ${configuredCoins} Coins` : ''
    if (!window.confirm(`Mark “${title}” as Done${reward}? This completion reward can only be paid once.`)) return
    setCompletingGoalId(goal.id)
    setGoalCompletionError(undefined)
    try {
      const result = await window.transcendence.progression.completeOutcomeGoal({ goalId: goal.id, mutationId: crypto.randomUUID() })
      setGoalRewardFeedback({ title, xp: result.xpAwarded, coins: result.coinsAwarded })
      await queryClient.invalidateQueries()
      window.setTimeout(() => setGoalRewardFeedback((current) => current?.title === title ? undefined : current), 4_000)
    } catch (cause) {
      setGoalCompletionError(cause)
    } finally {
      setCompletingGoalId('')
    }
  }

  const leadGoal = activeGoals[0]
  const linkedInputs = leadGoal ? inputGoals.records.filter((input) => Array.isArray(input.goalId) ? input.goalId.includes(leadGoal.id) : input.goalId === leadGoal.id) : []
  const linkedProgress = linkedInputs.length
    ? linkedInputs.reduce((sum, input) => sum + (snapshot?.goals.find((goal) => goal.id === input.id)?.inputCompletion ?? 0), 0) / linkedInputs.length
    : 0

  return (
    <div className="dash">
      <BusinessOneThing />
      <header className="h-page-head">
        <div>
          <h1>{greeting()}{firstName ? `, ${firstName}` : ''}</h1>
          <p>{new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })} · Execution week, day {executionWeek.day} of 7. Make the inputs inevitable.</p>
        </div>
        <div className="h-page-actions">
          <button className="h-btn" onClick={openFocusHud}><Flame /> Focus HUD</button>
          <Link className="h-btn" to="/leveling"><Trophy /> Leveling</Link>
        </div>
      </header>

      {goalRewardFeedback && <div className="h-banner is-good"><CheckCircle2 size={16} /><span><b>{goalRewardFeedback.title} completed</b> +{goalRewardFeedback.xp} XP · +{goalRewardFeedback.coins} coins</span></div>}
      <ErrorNotice error={goalCompletionError} />

      <div className="dash-hero-row">
        <section className="h-hero dash-goal-hero">
          <div className="dash-hero-top">
            <span className="dash-label"><Target size={13} /> Active goal{activeGoals.length > 1 ? ` · 1 of ${activeGoals.length}` : ''}</span>
            {leadGoal && <span className="h-badge is-good">{String(leadGoal.status)}</span>}
          </div>
          {leadGoal ? (
            <>
              <Link className="dash-goal-name" to="/database/db_goals">{String(leadGoal.title ?? 'Outcome goal')}</Link>
              <div className="dash-goal-meta">
                <span>Review {dateLabel(leadGoal.reviewDate)}{daysLeftLabel(leadGoal.reviewDate) ? ` · ${daysLeftLabel(leadGoal.reviewDate)}` : ''}</span>
                <span>{linkedInputs.length ? `${linkedInputs.length} input goal${linkedInputs.length === 1 ? '' : 's'}` : 'No input goals connected'}</span>
              </div>
              <div className="dash-hero-figure"><b>{Math.round(linkedProgress)}<em>%</em></b><span>input completion</span></div>
              <Bar value={linkedProgress} label="Input completion" />
              <div className="dash-hero-foot">
                <span className="dash-chip"><Trophy size={12} /> {Math.max(0, Math.round(Number(leadGoal.xpReward ?? 0) || 0))} XP</span>
                <span className="dash-chip"><Coins size={12} /> {Math.max(0, Math.round(Number(leadGoal.coinReward ?? 0) || 0))}</span>
                <button type="button" className="h-btn is-primary is-sm" disabled={completingGoalId === leadGoal.id} onClick={() => void completeOutcomeGoal(leadGoal)}>
                  <CheckCircle2 />{completingGoalId === leadGoal.id ? 'Completing…' : 'Mark done'}
                </button>
              </div>
              {activeGoals.length > 1 && (
                <ul className="dash-more-goals">
                  {activeGoals.slice(1, 4).map((goal) => (
                    <li key={goal.id}><Link to="/database/db_goals">{String(goal.title ?? 'Outcome goal')}</Link>
                      <button type="button" className="h-btn is-ghost is-sm" disabled={completingGoalId === goal.id} onClick={() => void completeOutcomeGoal(goal)}>Mark done</button></li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <>
              <Link className="dash-goal-name" to="/database/db_goals">Define your outcome goal</Link>
              <p className="dash-quiet">One measurable outcome for this 90-day cycle, then connect the input goals that make it inevitable.</p>
            </>
          )}
        </section>

        <section className="h-card dash-card dash-level">
          <div className="dash-hero-top"><span className="dash-label"><Trophy size={13} /> Progression</span><Link className="dash-link" to="/leveling">Rewards <ArrowRight size={13} /></Link></div>
          <div className="dash-hero-figure"><b>{progression?.level ?? '—'}</b><span>level</span></div>
          <Bar value={levelPercent} label="Level progress" />
          <small className="dash-quiet">{displayNumber(progression?.currentLevelXp ?? 0)} / {displayNumber(progression?.requiredXp ?? 0)} XP to level {(progression?.level ?? 0) + 1}</small>
          <div className="dash-mini-stats">
            <span><Coins size={13} /> <b>{displayNumber(progression?.coins ?? 0)}</b> coins</span>
            <span><HeartPulse size={13} /> <b>{displayNumber(progression?.health ?? 0)}</b> HP</span>
          </div>
          {progression && progression.earningMultiplier < 1 && <span className="h-badge is-danger">{Math.round(progression.earningMultiplier * 100)}% earnings</span>}
        </section>

        <section className="h-card dash-card dash-week">
          <div className="dash-hero-top">
            <span className="dash-label"><TrendingUp size={13} /> This week</span>
            <button type="button" className="h-btn is-ghost is-sm" title="Freeze this week now" onClick={() => void endExecutionWeek()}><Archive /> End week</button>
          </div>
          <div className="dash-hero-figure"><b>{data.scores.weeklyOutputCompletion}<em>%</em></b><span>weekly output</span></div>
          <Bar value={data.scores.weeklyOutputCompletion} label="Weekly output" tone={data.scores.weeklyOutputCompletion >= 100 ? 'good' : undefined} />
          <div className="dash-week-days" aria-label={`Day ${executionWeek.day} of 7`}>
            {Array.from({ length: 7 }, (_, index) => <i key={index} className={index < executionWeek.day ? 'is-done' : ''} />)}
          </div>
          <label className="dash-week-start">
            <span>Week starts</span>
            <input className="h-input" type="date" min={addDateKeyDays(todayKey, -6)} max={todayKey} value={executionWeek.startDate} onChange={(event) => void setExecutionWeekStart(event.target.value)} />
          </label>
        </section>
      </div>

      <div className="h-stat-strip">
        <div className="h-stat"><span className="h-stat-label"><Layers3 size={13} /> Floor completion</span><span className="h-stat-value">{data.scores.floorCompletion}%</span><span className="h-stat-sub">This week · evidence-backed</span></div>
        <div className="h-stat"><span className="h-stat-label"><Flame size={13} /> Today’s output</span><span className="h-stat-value">{data.scores.todayOutputCompletion}%</span><span className="h-stat-sub">{data.todayOutput.length} daily target{data.todayOutput.length === 1 ? '' : 's'}</span></div>
        <div className="h-stat"><span className="h-stat-label"><Gauge size={13} /> Weekly output</span><span className="h-stat-value">{data.scores.weeklyOutputCompletion}%</span><span className="h-stat-sub">{dateLabel(executionWeek.startDate)} – {dateLabel(executionWeek.endDate)}</span></div>
        <div className="h-stat"><span className="h-stat-label"><Sparkles size={13} /> Identity reps</span><span className="h-stat-value">{identityRepsToday >= 0 ? '+' : ''}{identityRepsToday}</span><span className="h-stat-sub">Today</span></div>
        <div className="h-stat"><span className="h-stat-label"><ShieldAlert size={13} /> Resistance won</span><span className="h-stat-value">{resistance?.overcameToday ?? 0}<span className="dash-stat-of">/{resistance?.loggedToday ?? 0}</span></span><span className="h-stat-sub">{Math.round(resistance?.overcomeRate ?? 0)}% win rate · {resistance?.overcameWeek ?? 0} this week</span></div>
      </div>

      {godModeEnforcerAvailable() && <section className="h-card dash-card dash-god-mode"><DashboardGodModeSwitch hud={snapshot} /></section>}

      <div className="dash-grid">
        <div className="dash-col">
          <section className="h-card dash-card">
            <SectionHead icon={Target} title="Input goals" sub="The measurable inputs that make the outcome inevitable." to="/database/db_input_goals" />
            <InputGoalList goals={snapshot?.goals ?? []} />
          </section>
          <section className="dash-section">
            <SectionHead icon={Layers3} title="Floors" sub="Evidence only. Targets and promotion rules live in the Floors database." to="/database/db_floors" action="Configure" />
            {visibleFloors.length
              ? <div className="dash-floors">{visibleFloors.map((floor) => <FloorTile floor={floor} candidate={promotions.data?.find((item) => item.floorId === floor.id)} onPromote={setPromotion} key={floor.id} />)}</div>
              : <div className="h-empty">No active dashboard floors.</div>}
          </section>
        </div>

        <div className="dash-col">
          <section className="h-card dash-card">
            <SectionHead icon={Flame} title="Today’s output" to="/metrics" action="KPIs" />
            <OutputList items={data.todayOutput} />
          </section>
          <CalendarCard snapshot={snapshot} />
          <section className="h-card dash-card">
            <SectionHead icon={Dumbbell} title="Fitness" to="/fitness" />
            <p className="dash-fitness-headline">{fitness?.deficit === null || fitness?.deficit === undefined ? 'Log inputs to calculate today' : fitness.deficit > 0 ? `${displayNumber(fitness.deficit)} kcal deficit` : `${displayNumber(Math.abs(fitness.deficit))} kcal surplus`}</p>
            <div className="dash-fitness">
              <span><b>{displayNumber(fitness?.calories ?? 0)}</b><small>Calories</small></span>
              <span><b>{displayNumber(fitness?.protein ?? 0)}g</b><small>Protein</small></span>
              <span><b>{displayNumber(fitness?.steps ?? 0)}</b><small>Steps</small></span>
              <span><b>{displayNumber(fitness?.burned ?? 0)}</b><small>Burned</small></span>
            </div>
          </section>
          <section className="h-card dash-card">
            <SectionHead icon={Sparkles} title="Identity adoption" to="/identity" />
            {snapshot?.identities.length ? (
              <ul className="dash-identities">
                {snapshot.identities.slice(0, 5).map((identity) => {
                  const progress = clampPercent(identity.reps / Math.max(1, identity.target) * 100)
                  return <li key={identity.id}>
                    <div><strong>{identity.title}</strong><small>{identity.category} · {identity.todayReps >= 0 ? '+' : ''}{identity.todayReps} today</small></div>
                    <span>{identity.reps}<small>/{identity.target}</small></span>
                    <Bar value={progress} label={identity.title} />
                  </li>
                })}
              </ul>
            ) : <p className="dash-quiet">No active identities.</p>}
          </section>
        </div>
      </div>

      <section className="dash-section">
        <SectionHead icon={CircleDollarSign} title="Business momentum" sub="Keep the real scoreboard visible." to="/accounting" action="Accounting" />
        <MoneyStrip financials={snapshot?.accounting} />
        <BusinessPolaris />
      </section>

      <section className="dash-section">
        <SectionHead icon={Layers3} title="Area mastery" sub="Where your verified XP is compounding." to="/areas" action="Areas" />
        <AreaMasteryCards areas={snapshot?.areas ?? []} />
      </section>

      <Modal open={Boolean(promotion)} onOpenChange={(open) => !open && setPromotion(undefined)} title={promotion?.kind === 'deload' ? 'Deload confirmed floor?' : 'Raise confirmed floor?'} description={promotion ? `${promotion.reason ?? `Evidence supports ${promotion.suggestedFloor} ${promotion.unit}.`} This updates the confirmed baseline only.` : ''}>
        <div className="h-inline" style={{ justifyContent: 'flex-end' }}>
          <Button variant="secondary" onClick={async () => { if (!promotion) return; await window.transcendence.metrics.decideFloorPromotion(promotion.floorId, promotion.suggestedFloor, false); setPromotion(undefined); await queryClient.invalidateQueries() }}>Not yet</Button>
          <Button onClick={async () => { if (!promotion) return; await window.transcendence.metrics.decideFloorPromotion(promotion.floorId, promotion.suggestedFloor, true); setPromotion(undefined); await queryClient.invalidateQueries() }}>{promotion?.kind === 'deload' ? 'Deload floor' : 'Raise floor'}</Button>
        </div>
      </Modal>
    </div>
  )
}

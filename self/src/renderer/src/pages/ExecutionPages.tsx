import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  Bot,
  CalendarClock,
  CheckCircle2,
  Database,
  Play,
  Plus,
  ShieldAlert,
  Sparkles,
  Target,
  Undo2,
} from 'lucide-react'
import type { EntityRecord, RobotState } from '@shared/contracts'
import { dateValueKey, localDateKey } from '@shared/dates'
import { identityRepCount } from '@shared/identity-evidence'
import { RESISTANCE_TYPES, resistanceTypeLabel } from '@shared/resistance'
import { useBootstrap, useEntities, usePreset, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, Field, Metric, Modal, PageHeader, StatusBadge, TextArea } from '../components/ui'

const robotRoutes: Partial<Record<RobotState, string>> = {
  calendar_required: '/missions',
  metrics_required: '/metrics',
  identity_votes_required: '/identity',
  recovery_check_required: '/recovery',
  review_required: '/night-review'
}

export function RobotModePage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const bootstrap = useBootstrap()
  const robot = useQuery({
    queryKey: ['robot', 'mode'],
    queryFn: () => window.transcendence.execution.getRobotState()
  })
  const floors = useQuery({
    queryKey: ['floors', 'robot'],
    queryFn: () => window.transcendence.metrics.calculateFloors()
  })
  const level = useQuery({
    queryKey: ['level', 'robot'],
    queryFn: () => window.transcendence.metrics.evaluateLevel()
  })
  const activeMission = bootstrap.data?.entities.missions?.find(
    (mission) => mission.status === 'active' || mission.scheduled === true
  )
  const state = robot.data?.state ?? 'boot_required'

  async function startNext(): Promise<void> {
    const route = robotRoutes[state]
    if (route) {
      navigate(route)
      return
    }
    await window.transcendence.execution.advanceRobotState(state)
    await robot.refetch()
    await queryClient.invalidateQueries()
  }

  return (
    <div className="robot-page">
      <PageHeader
        eyebrow="ONE ACTION · NO GIANT TASK LIST"
        title="Daily Workflow"
        description="The rules engine selects the next required gate. GPT cannot change it."
      />
      <Card className="robot-console">
        <div className="robot-scanline" />
        <div className="robot-header">
          <Bot size={34} />
          <div>
            <span>EXECUTION STATE</span>
            <strong>{state.replaceAll('_', ' ').toUpperCase()}</strong>
          </div>
        </div>
        <div className="robot-stats">
          <Metric label="Current War" value={String(bootstrap.data?.entities.wars?.[0]?.title ?? 'Unconfigured')} />
          <Metric label="Level" value={`${level.data?.currentLevel ?? 0} · ${level.data?.currentTitle ?? 'Unmapped'}`} />
          <Metric label="Current Floor" value={floors.data?.[0]?.currentFloor?.toFixed(1) ?? '—'} />
          <Metric label="Next Floor" value={floors.data?.[0]?.desiredFloor ?? '—'} />
        </div>
        <div className="active-mission">
          <span>ACTIVE MISSION</span>
          <strong>{String(activeMission?.title ?? 'Schedule a floor-upgrade mission')}</strong>
          <p>{String(activeMission?.successCondition ?? 'A mission is not active until it is scheduled.')}</p>
        </div>
        <Button className="robot-primary" onClick={() => void startNext()}>
          <Play size={22} /> START NEXT REQUIRED ACTION
        </Button>
        <Button variant="secondary" onClick={() => navigate('/resistance')}>
          <ShieldAlert size={18} /> Diagnose Resistance
        </Button>
      </Card>
    </div>
  )
}

export function MissionsPage() {
  const missions = useEntities('missions')
  const queryClient = useQueryClient()
  const generate = useMutation({
    mutationFn: () => window.transcendence.execution.generateMissions(),
    onSuccess: async () => {
      await queryClient.invalidateQueries()
    }
  })

  async function schedule(mission: EntityRecord, value: string): Promise<void> {
    if (!value) return
    await missions.save({
      ...mission,
      scheduled: true,
      scheduledFor: new Date(value).toISOString(),
      status: 'active'
    })
    await window.transcendence.entities.upsert('calendarBlocks', {
      id: `block_${mission.id}`,
      missionId: mission.id,
      title: mission.title,
      startAt: new Date(value).toISOString(),
      durationMinutes: mission.estimatedMinutes ?? 30,
      status: 'scheduled'
    })
    await queryClient.invalidateQueries()
  }

  async function complete(mission: EntityRecord): Promise<void> {
    await missions.save({ ...mission, status: 'completed', completedAt: new Date().toISOString() })
    await window.transcendence.entities.upsert('rewards', {
      id: `reward_mission_${mission.id}`,
      date: localDateKey(),
      source: `mission:${mission.id}`,
      xp: mission.difficulty === 'boss' ? 100 : mission.difficulty === 'hard' ? 60 : 30,
      gems: 0,
      note: mission.title
    })
  }

  return (
    <>
      <PageHeader
        eyebrow="MISSION GENERATOR"
        title="Convert floor gaps into scheduled proof"
        description="Generated missions remain proposals until a calendar block makes them real."
        actions={
          <Button onClick={() => generate.mutate()}>
            <Sparkles size={16} /> Generate from gaps
          </Button>
        }
      />
      <div className="mission-grid">
        {missions.records.map((mission) => (
          <Card key={mission.id} tone={mission.status === 'completed' ? 'success' : 'default'}>
            <div className="card-heading">
              <div>
                <span className="eyebrow">{String(mission.difficulty)} · {String(mission.type)}</span>
                <h2>{String(mission.title)}</h2>
              </div>
              <StatusBadge tone={mission.scheduled ? 'good' : 'warning'}>
                {mission.scheduled ? 'SCHEDULED' : 'CALENDAR INBOX'}
              </StatusBadge>
            </div>
            <p>{String(mission.why ?? '')}</p>
            <div className="success-condition">
              <Target size={18} />
              <span>{String(mission.successCondition)}</span>
            </div>
            {mission.scheduled !== true && (
              <label className="field">
                <span>Schedule mission</span>
                <input type="datetime-local" onChange={(event) => void schedule(mission, event.target.value)} />
              </label>
            )}
            {mission.scheduled === true && mission.status !== 'completed' && (
              <div className="record-actions">
                <span>{new Date(String(mission.scheduledFor)).toLocaleString()}</span>
                <Button onClick={() => void complete(mission)}>
                  <CheckCircle2 size={16} /> Complete
                </Button>
              </div>
            )}
          </Card>
        ))}
        {!missions.records.length && <Empty>Calculate floors, then generate mission candidates.</Empty>}
      </div>
    </>
  )
}

export function IdentityVotesPage() {
  const preset = usePreset()
  const logs = useEntities('identityVoteLogs')
  const today = localDateKey()

  async function toggle(definitionId: string, completed: boolean): Promise<void> {
    await logs.save({
      id: `vote_log_${definitionId}_${today}`,
      definitionId,
      date: today,
      completed,
      note: '',
      createdAt: new Date().toISOString()
    })
  }

  return (
    <>
      <PageHeader
        eyebrow="IDENTITY VOTES"
        title="Identity"
        description="Behavior is a vote for the person you are becoming. Required votes must be logged before the day can close."
        actions={<Link className="button button-secondary" to="/database/db_identity_votes"><Database size={15} /> Configure identities</Link>}
      />
      <div className="vote-grid">
        {(preset.data?.identityVotes ?? []).filter((vote) => {
          const trackFrom = dateValueKey(vote.trackFrom)
          const trackUntil = dateValueKey(vote.trackUntil)
          return vote.active && (!trackFrom || today >= trackFrom) && (!trackUntil || today <= trackUntil)
        }).map((vote) => {
          const log = logs.records.find((record) => record.definitionId === vote.id && record.date === today)
          const completed = log?.completed === true
          const trackFrom = dateValueKey(vote.trackFrom)
          const trackUntil = dateValueKey(vote.trackUntil)
          const reps = identityRepCount(logs.records, vote, today)
          return (
            <Card key={vote.id} tone={completed ? 'success' : 'default'}>
              <div className="card-heading">
                <span className="eyebrow">{vote.category}</span>
                {vote.required && <StatusBadge tone="warning">REQUIRED</StatusBadge>}
              </div>
              <h2>{vote.title}</h2>
              <p>{reps}/{Number(vote.adoptionThreshold ?? 100)} evidence · Weight {vote.weight}{trackFrom || trackUntil ? ` · ${trackFrom ?? 'Any time'} → ${trackUntil ?? 'Ongoing'}` : ''}</p>
              <Button variant={completed ? 'secondary' : 'primary'} onClick={() => void toggle(vote.id, !completed)}>
                {completed ? <CheckCircle2 size={17} /> : <Plus size={17} />}
                {completed ? 'Vote recorded' : 'Record vote'}
              </Button>
            </Card>
          )
        })}
      </div>
    </>
  )
}

export function ResistancePage() {
  const logs = useEntities('resistanceLogs')
  const preset = usePreset()
  const [diagnosis, setDiagnosis] = useState<{
    type: string
    protocol: string[]
    action: string
  }>()

  async function submit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const type = String(data.get('resistanceType'))
    const protocol = preset.data?.protocols.find(
      (item) => item.active && (item.triggerTypes.includes(type) || item.id === 'protocol_resistance')
    )
    const record = {
      id: `resistance_${crypto.randomUUID()}`,
      date: localDateKey(),
      missionId: String(data.get('missionId') ?? ''),
      rawThought: String(data.get('rawThought')),
      resistanceType: type,
      severity: String(data.get('severity')),
      protocolTriggered: protocol?.id ?? '',
      resolved: false
    }
    await logs.save(record)
    setDiagnosis({
      type,
      protocol: protocol?.steps ?? ['Name the evidence.', 'Reduce the action.'],
      action: protocol?.terminalAction ?? 'Start a five-minute action now.'
    })
  }

  async function resolve(): Promise<void> {
    const latest = logs.records[0]
    if (latest) await logs.save({ ...latest, resolved: true, resolvedAt: new Date().toISOString() })
    setDiagnosis(undefined)
  }

  return (
    <>
      <PageHeader
        eyebrow="RESISTANCE CLASSIFIER"
        title="Diagnosis must terminate in action"
        description="The label is useful only if it returns you to a safe, concrete next step."
      />
      <div className="split-layout">
        <Card>
          <form className="stack-form" onSubmit={(event) => void submit(event)}>
            <TextArea label="What are you thinking right now?" name="rawThought" rows={6} required />
            <label className="field">
              <span>Resistance type</span>
              <select name="resistanceType">
                {RESISTANCE_TYPES.map((type) => (
                  <option value={type} key={type}>
                    {resistanceTypeLabel(type)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Severity</span>
              <select name="severity">
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </label>
            <input type="hidden" name="missionId" value="" />
            <Button type="submit">
              <ShieldAlert size={17} /> Trigger protocol
            </Button>
          </form>
        </Card>
        {diagnosis ? (
          <Card tone="warning">
            <span className="eyebrow">CLASSIFIED: {diagnosis.type}</span>
            <h2>Action protocol</h2>
            <ol className="protocol-steps">
              {diagnosis.protocol.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
            <div className="terminal-action">{diagnosis.action}</div>
            <Button onClick={() => void resolve()}>
              <Play size={17} /> Begin action
            </Button>
          </Card>
        ) : (
          <Card>
            <Empty>Submit the exact thought to reveal the action protocol.</Empty>
          </Card>
        )}
      </div>
    </>
  )
}

export function DriftPage() {
  const drift = useEntities('driftEvents')

  async function add(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await drift.save({
      id: `drift_${crypto.randomUUID()}`,
      date: localDateKey(),
      type: String(data.get('type')),
      severity: String(data.get('severity')),
      note: String(data.get('note'))
    })
    event.currentTarget.reset()
  }

  return (
    <>
      <PageHeader
        eyebrow="DRIFT DETECTOR"
        title="Make deviations visible before they compound"
        description="Browser blocks, strategy switches, sacrifice relapses, and manual events share one evidence stream."
      />
      <Card className="section-card">
        <form className="inline-form" onSubmit={(event) => void add(event)}>
          <select name="type">
            <option value="fake_work">Fake work</option>
            <option value="strategy_switch">Strategy switch</option>
            <option value="metric_avoidance">Metric avoidance</option>
            <option value="unscheduled_priority">Unscheduled priority</option>
            <option value="custom">Custom</option>
          </select>
          <select name="severity">
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
          <input name="note" placeholder="Objective evidence" required />
          <Button type="submit">Log drift</Button>
        </form>
      </Card>
      <div className="timeline">
        {drift.records.map((event) => (
          <div className="timeline-item" key={event.id}>
            <AlertTriangle size={18} />
            <div>
              <strong>{String(event.type).replaceAll('_', ' ')}</strong>
              <span>{String(event.note)}</span>
            </div>
            <StatusBadge tone={event.severity === 'high' ? 'bad' : 'warning'}>{String(event.severity)}</StatusBadge>
          </div>
        ))}
        {!drift.records.length && <Empty>No drift events logged.</Empty>}
      </div>
    </>
  )
}

export function RecoveryPage() {
  const methods = useWorkspaceRecords('db_recovery_methods')
  const runs = useWorkspaceRecords('db_recovery')
  const summary = useQuery({ queryKey: ['command-center'], queryFn: () => window.transcendence.execution.commandCenter() })
  const [scheduleMethod, setScheduleMethod] = useState<EntityRecord>()
  const [scheduledAt, setScheduledAt] = useState('')
  const today = localDateKey()
  async function startMethod(method: EntityRecord, start = new Date(), scheduled = false): Promise<void> {
    const duration = Number(method.durationMinutes ?? 60)
    await runs.save({
      id: crypto.randomUUID(),
      title: String(method.title),
      status: scheduled ? 'Scheduled' : 'In progress',
      date: localDateKey(start),
      methodId: method.id,
      scheduledStart: start.toISOString(),
      scheduledEnd: new Date(start.getTime() + duration * 60_000).toISOString(),
      dailyRechargePoints: Number(method.dailyRechargePoints ?? Number(method.readinessGain ?? 10) * 0.6),
      reserveRecoveryPoints: Number(method.reserveRecoveryPoints ?? Number(method.readinessGain ?? 10) * 0.4),
      missedPenalty: Number(method.missedPenalty ?? 5)
    })
    setScheduleMethod(undefined)
    setScheduledAt('')
  }
  async function completeRun(run: EntityRecord): Promise<void> {
    await runs.save({ ...run, status: 'Done', completedAt: new Date().toISOString() })
  }
  async function cancelRun(run: EntityRecord): Promise<void> {
    await runs.save({ ...run, status: 'Cancelled', cancelledAt: new Date().toISOString() })
  }

  return (
    <>
      <PageHeader
        eyebrow="DUAL ENERGY SYSTEM"
        title="Energy Center"
        description="Daily Battery tracks today's usable capacity. Long-Term Energy tracks reserves and accumulated discipline debt."
        actions={<Link to="/database/db_recovery_methods"><Button variant="secondary">Edit Recovery Methods</Button></Link>}
      />
      <div className="recovery-readiness-summary"><Card><span>DAILY BATTERY</span><strong>{summary.data?.recovery.dailyBattery ?? 100}</strong><p>-{summary.data?.recovery.drainToday ?? 0} drain · +{summary.data?.recovery.rechargeToday ?? 0} recharge today</p></Card><Card><span>LONG-TERM ENERGY</span><strong>{summary.data?.recovery.longTermEnergy ?? 100}</strong><p>{summary.data?.recovery.warning ?? 'Calculating from available evidence.'}</p>{(summary.data?.recovery.fatigueMultiplier ?? 1) < 1 && <StatusBadge tone="warning">REWARD EFFICIENCY ×{summary.data?.recovery.fatigueMultiplier}</StatusBadge>}</Card></div>
      <Card><div className="block-title"><div><span>RECOVERY METHODS</span><h2>Start now or schedule</h2></div></div><div className="recovery-method-grid">{methods.records.filter((method) => method.status !== 'Paused').map((method) => <article key={method.id}><div><strong>{String(method.title)}</strong><span>{String(method.durationMinutes ?? 60)} min · +{String(method.dailyRechargePoints ?? 6)} battery · +{String(method.reserveRecoveryPoints ?? 4)} reserve</span></div><p>{String(method.description ?? '')}</p><div><Button variant="secondary" onClick={() => void startMethod(method)}>Start now</Button><Button variant="ghost" onClick={() => setScheduleMethod(method)}>Schedule</Button></div></article>)}</div></Card>
      <Card><div className="block-title"><div><span>RECOVERY COMMITMENTS</span><h2>Today</h2></div></div><div className="recovery-run-list">{runs.records.filter((run) => String(run.date ?? run.scheduledStart ?? '').startsWith(today)).map((run) => <div key={run.id}><div><strong>{String(run.title)}</strong><span>{String(run.status)} · {run.scheduledStart ? new Date(String(run.scheduledStart)).toLocaleString() : ''}</span></div>{!['Done', 'Missed', 'Cancelled'].includes(String(run.status)) && <div className="recovery-run-actions"><Button onClick={() => void completeRun(run)}>Recovery done</Button><Button variant="secondary" onClick={() => void cancelRun(run)}>Cancel</Button></div>}</div>)}</div></Card>
      <div className="split-layout">
        <Card>
          <div className="block-title"><div><span>AUTOMATIC EVIDENCE</span><h2>Live recovery inputs</h2><p>These values come directly from today's trackables.</p></div></div>
          <div className="signal-list">{summary.data?.recovery.signals.map((signal) => <div key={signal.name}><span>{signal.name}</span><StatusBadge tone={signal.severity === 'good' ? 'good' : signal.severity}>{signal.value}</StatusBadge></div>)}</div>
          <Link to="/metrics"><Button variant="secondary" className="full-button">Open Trackables</Button></Link>
        </Card>
        <Card tone={summary.data?.recovery.crashRisk === 'low' ? 'success' : 'warning'}>
          {summary.data ? (
            <>
              <span className="eyebrow">AUTOMATIC CALCULATION</span>
              <div className="large-score">{summary.data.recovery.readinessScore}</div>
              <h2>{summary.data.recovery.prescription.replaceAll('_', ' ').toUpperCase()}</h2>
              <ul className="trace-list">
                {summary.data.recovery.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
              <p className="safety-note">
                Readiness recalculates whenever trackables, recovery commitments, or missed recovery records change.
              </p>
            </>
          ) : (
            <Empty>Loading automatic recovery calculation.</Empty>
          )}
        </Card>
      </div>
      <Card>
        <div className="block-title"><div><span>ENERGY HISTORY</span><h2>What changed your capacity</h2><p>Daily Battery is today's spendable capacity. Long-Term Energy records reserve recovery and accumulated fatigue.</p></div></div>
        <div className="energy-ledger">
          {(summary.data?.recovery.ledger ?? []).slice(0, 30).map((entry) => <div key={entry.id}>
            <div><strong>{entry.source}</strong><span>{entry.date} · {entry.detail}</span></div>
            <div>
              {entry.dailyBattery !== 0 && <StatusBadge tone={entry.dailyBattery > 0 ? 'good' : 'warning'}>{entry.dailyBattery > 0 ? '+' : ''}{entry.dailyBattery} battery</StatusBadge>}
              {entry.longTermEnergy !== 0 && <StatusBadge tone={entry.longTermEnergy > 0 ? 'good' : 'bad'}>{entry.longTermEnergy > 0 ? '+' : ''}{entry.longTermEnergy} reserve</StatusBadge>}
            </div>
          </div>)}
          {!summary.data?.recovery.ledger.length && <Empty>No energy changes recorded yet.</Empty>}
        </div>
      </Card>
      <Modal open={Boolean(scheduleMethod)} onOpenChange={(open) => !open && setScheduleMethod(undefined)} title="Schedule recovery" description="If it is not completed by six hours after its scheduled end, it becomes missed and reduces readiness."><Field label="Start time" type="datetime-local" value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} /><div className="dialog-actions"><Button variant="secondary" onClick={() => setScheduleMethod(undefined)}>Cancel</Button><Button disabled={!scheduledAt} onClick={() => scheduleMethod && void startMethod(scheduleMethod, new Date(scheduledAt), true)}>Schedule recovery</Button></div></Modal>
    </>
  )
}

export function CalendarPage() {
  const missions = useEntities('missions')
  const blocks = useEntities('calendarBlocks')
  const unscheduled = missions.records.filter((mission) => !mission.scheduled && mission.status !== 'completed')

  return (
    <>
      <PageHeader
        eyebrow="CALENDAR COMMAND CENTER"
        title="If it is not scheduled, it is not real"
        description="The native calendar projects the same task and event records used throughout the workspace."
        actions={
          <Button onClick={() => { window.location.hash = '#/calendar' }}>
            <CalendarClock size={17} /> Open Native Calendar
          </Button>
        }
      />
      <div className="calendar-layout">
        <Card>
          <h2>Calendar inbox</h2>
          {unscheduled.map((mission) => (
            <div className="list-row" key={mission.id}>
              <Target size={18} />
              <div>
                <strong>{String(mission.title)}</strong>
                <span>{String(mission.successCondition)}</span>
              </div>
              <StatusBadge tone="warning">UNSCHEDULED</StatusBadge>
            </div>
          ))}
          {!unscheduled.length && <Empty>All active missions are scheduled.</Empty>}
        </Card>
        <Card>
          <h2>Scheduled blocks</h2>
          {blocks.records.map((block) => (
            <div className="list-row" key={block.id}>
              <CalendarClock size={18} />
              <div>
                <strong>{String(block.title)}</strong>
                <span>{new Date(String(block.startAt)).toLocaleString()}</span>
              </div>
              <StatusBadge tone="good">{String(block.status)}</StatusBadge>
            </div>
          ))}
          {!blocks.records.length && <Empty>No local calendar blocks.</Empty>}
        </Card>
      </div>
    </>
  )
}

export function RewardsPage() {
  const rewards = useEntities('rewards')
  const mastery = useQuery({ queryKey: ['gamification', 'rewards'], queryFn: () => window.transcendence.execution.gamification() })
  const totals = useMemo(
    () =>
      rewards.records.reduce(
        (sum, reward) => ({ xp: sum.xp + Number(reward.xp ?? 0), coins: sum.coins + Number(reward.coins ?? 0), gems: sum.gems + Number(reward.gems ?? 0) }),
        { xp: 0, coins: 0, gems: 0 }
      ),
    [rewards.records]
  )
  return (
    <>
      <PageHeader
        eyebrow="REWARD LEDGER"
        title={`${totals.xp} XP · ${totals.coins} coins · ${totals.gems} gems`}
        description="Verified evidence earns configurable XP and currencies. Repeated sources use stable IDs to prevent duplicate awards."
      />
      <div className="achievement-grid">
        {mastery.data?.achievements.map((achievement) => <Card key={achievement.id} className={achievement.achieved ? 'achievement-earned' : ''}>
          <div><Sparkles size={16} /><StatusBadge tone={achievement.achieved ? 'good' : 'neutral'}>{achievement.achieved ? 'Earned' : `${achievement.progress}/${achievement.target}`}</StatusBadge></div>
          <strong>{achievement.title}</strong><p>{achievement.description}</p>
          <div className="progress-track"><div style={{ width: `${achievement.progress / achievement.target * 100}%` }} /></div>
        </Card>)}
      </div>
      <Link className="achievement-config-link" to="/database/db_achievements">Customize evidence badges and targets</Link>
      <div className="timeline">
        {rewards.records.map((reward) => (
          <div className="timeline-item" key={reward.id}>
            <Sparkles size={18} />
            <div>
              <strong>{String(reward.note ?? reward.source)}</strong>
              <span>{String(reward.date)}</span>
            </div>
            <StatusBadge tone="good">+{String(reward.xp ?? 0)} XP · +{String(reward.coins ?? 0)} coins · +{String(reward.gems ?? 0)} gems</StatusBadge>
          </div>
        ))}
        {!rewards.records.length && <Empty>Complete a mission to create the first ledger entry.</Empty>}
      </div>
    </>
  )
}

export function RewardsShopPage() {
  const rewards = useEntities('rewards')
  const shop = useWorkspaceRecords('db_rewards')
  const queryClient = useQueryClient()
  const mastery = useQuery({ queryKey: ['gamification', 'rewards'], queryFn: () => window.transcendence.execution.gamification() })
  const [shopError, setShopError] = useState('')
  const totals = useMemo(
    () =>
      rewards.records.reduce(
        (sum, reward) => ({ xp: sum.xp + Number(reward.xp ?? 0), coins: sum.coins + Number(reward.coins ?? 0), gems: sum.gems + Number(reward.gems ?? 0) }),
        { xp: 0, coins: 0, gems: 0 }
      ),
    [rewards.records]
  )
  const shopItems = useMemo(
    () => shop.records
      .filter((item) => !item.source)
      .filter((item) => ['Available', 'Purchased', 'Paused', 'Active'].includes(String(item.status ?? 'Available'))),
    [shop.records]
  )
  const currentLevel = mastery.data?.masteryRank ?? 0
  const price = (item: EntityRecord) => ({
    coins: Math.max(Number(item.costCoins ?? 0), Number(item.requiredCoins ?? 0), 0),
    gems: Math.max(Number(item.costGems ?? 0), Number(item.requiredGems ?? 0), 0),
    level: Math.max(Number(item.requiredLevel ?? 0), 0)
  })
  function missingRequirement(item: EntityRecord): string | null {
    const requirement = price(item)
    if (currentLevel < requirement.level) return `Requires level ${requirement.level}`
    if (totals.coins < requirement.coins) return `Need ${requirement.coins - totals.coins} more coins`
    if (totals.gems < requirement.gems) return `Need ${requirement.gems - totals.gems} more gems`
    return null
  }
  async function buy(item: EntityRecord): Promise<void> {
    const blocked = missingRequirement(item)
    if (blocked) {
      setShopError(blocked)
      return
    }
    const requirement = price(item)
    await rewards.save({
      id: `reward_purchase_${item.id}_${Date.now()}`,
      date: localDateKey(),
      source: `reward_shop:${item.id}`,
      category: 'reward_purchase',
      xp: 0,
      coins: -requirement.coins,
      gems: -requirement.gems,
      note: `Purchased reward: ${String(item.title)}`
    })
    await shop.save({ ...item, status: 'Purchased', purchasedAt: new Date().toISOString() })
    setShopError('')
    await queryClient.invalidateQueries()
  }
  async function attachImage(item: EntityRecord, file: File | undefined): Promise<void> {
    if (!file) return
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(file)
    })
    await shop.save({ ...item, imageUrl: dataUrl })
    await queryClient.invalidateQueries()
  }

  return (
    <>
      <PageHeader
        eyebrow="REWARD SHOP"
        title={`${totals.xp} XP - ${totals.coins} coins - ${totals.gems} gems`}
        description="Buy real rewards with earned coins and gems. Rewards are editable records, so you control cost, level locks, images, and status."
        actions={<><Link to="/database/db_rewards"><Button variant="secondary">Manage rewards DB</Button></Link><Link to="/database/db_game_rules"><Button variant="secondary">Game rules</Button></Link></>}
      />
      {shopError && <Card tone="warning" className="reward-shop-error">{shopError}</Card>}
      <div className="reward-shop-grid">
        {shopItems.map((item) => {
          const requirement = price(item)
          const blocked = missingRequirement(item)
          const purchased = String(item.status) === 'Purchased' || String(item.status) === 'Claimed'
          return <Card key={item.id} className={`reward-shop-card ${purchased ? 'purchased' : ''}`}>
            {item.imageUrl ? <img className="reward-shop-image" src={String(item.imageUrl)} alt="" /> : <div className="reward-shop-placeholder"><Sparkles size={22} /><span>Upload reward image</span></div>}
            <div className="reward-shop-body">
              <div className="card-heading">
                <div>
                  <span className="eyebrow">{String(item.category ?? 'custom')}</span>
                  <h2>{String(item.title ?? 'Untitled reward')}</h2>
                </div>
                <StatusBadge tone={purchased ? 'good' : String(item.status) === 'Paused' ? 'neutral' : 'warning'}>{String(item.status ?? 'Available')}</StatusBadge>
              </div>
              <p>{String(item.description ?? item.trigger ?? 'Define what this reward unlocks and why it is worth buying.')}</p>
              <div className="reward-price-row">
                <span>{requirement.coins} coins</span>
                <span>{requirement.gems} gems</span>
                <span>level {requirement.level}</span>
              </div>
              <div className="reward-card-actions">
                <label className="reward-image-upload">
                  <input type="file" accept="image/*" onChange={(event) => void attachImage(item, event.target.files?.[0])} />
                  Image
                </label>
                <Link to="/database/db_rewards">Edit</Link>
                <Button disabled={purchased || Boolean(blocked) || String(item.status) === 'Paused'} onClick={() => void buy(item)}>
                  {purchased ? 'Purchased' : blocked ?? 'Buy reward'}
                </Button>
              </div>
            </div>
          </Card>
        })}
        {!shopItems.length && <Empty>Create reward records in the Rewards database to populate the shop.</Empty>}
      </div>

      <PageHeader
        eyebrow="EVIDENCE BADGES"
        title="Achievements"
        description="Badges are still database-configurable and track your proof history."
        actions={<Link to="/database/db_achievements"><Button variant="secondary">Badge DB</Button></Link>}
      />
      <div className="achievement-grid">
        {mastery.data?.achievements.map((achievement) => <Card key={achievement.id} className={achievement.achieved ? 'achievement-earned' : ''}>
          <div><Sparkles size={16} /><StatusBadge tone={achievement.achieved ? 'good' : 'neutral'}>{achievement.achieved ? 'Earned' : `${achievement.progress}/${achievement.target}`}</StatusBadge></div>
          <strong>{achievement.title}</strong><p>{achievement.description}</p>
          <div className="progress-track"><div style={{ width: `${achievement.progress / achievement.target * 100}%` }} /></div>
        </Card>)}
      </div>

      <PageHeader eyebrow="REWARD LEDGER" title="Currency history" description="Every purchase and earned proof remains reversible from Activity History." actions={<Link to="/history"><Button variant="secondary">Open history</Button></Link>} />
      <div className="timeline">
        {rewards.records.map((reward) => (
          <div className="timeline-item" key={reward.id}>
            <Sparkles size={18} />
            <div>
              <strong>{String(reward.note ?? reward.source)}</strong>
              <span>{String(reward.date)}</span>
            </div>
            <StatusBadge tone={Number(reward.coins ?? 0) < 0 || Number(reward.gems ?? 0) < 0 ? 'warning' : 'good'}>{Number(reward.xp ?? 0) >= 0 ? '+' : ''}{String(reward.xp ?? 0)} XP - {Number(reward.coins ?? 0) >= 0 ? '+' : ''}{String(reward.coins ?? 0)} coins - {Number(reward.gems ?? 0) >= 0 ? '+' : ''}{String(reward.gems ?? 0)} gems</StatusBadge>
          </div>
        ))}
        {!rewards.records.length && <Empty>Complete proof or buy a reward to create the first ledger entry.</Empty>}
      </div>
    </>
  )
}

export function ActivityHistoryPage() {
  const observations = useEntities('observations')
  const rewards = useEntities('rewards')
  const preset = usePreset()
  const queryClient = useQueryClient()
  const [undoing, setUndoing] = useState<string>()
  const [resetConfirm, setResetConfirm] = useState(false)
  type HistoryEntry = EntityRecord & { historyType: 'trackable' | 'reward'; sortDate: string }
  const entries = useMemo<HistoryEntry[]>(() => [
    ...observations.records.map((record): HistoryEntry => ({ ...record, historyType: 'trackable', sortDate: String(record.updatedAt ?? record.createdAt ?? record.date) })),
    ...rewards.records.map((record): HistoryEntry => ({ ...record, historyType: 'reward', sortDate: String(record.updatedAt ?? record.createdAt ?? record.date) }))
  ].sort((a, b) => b.sortDate.localeCompare(a.sortDate)), [observations.records, rewards.records])
  async function undo(entry: (typeof entries)[number]): Promise<void> {
    setUndoing(entry.id)
    try {
      if (entry.historyType === 'trackable') await observations.remove(entry.id)
      else await rewards.remove(entry.id)
      await queryClient.invalidateQueries()
    } finally {
      setUndoing(undefined)
    }
  }
  return <>
    <PageHeader eyebrow="ACTIVITY HISTORY" title="Undo logs and rewards" description="Trackable observations, XP, coins, gems, and their derived evidence stay reversible." actions={<div className="history-reset-actions">{resetConfirm && <Button variant="ghost" onClick={() => setResetConfirm(false)}>Cancel</Button>}<Button variant="danger" onClick={async () => {
      if (!resetConfirm) return setResetConfirm(true)
      await window.transcendence.data.resetTrackedStats()
      setResetConfirm(false)
      await queryClient.invalidateQueries()
    }}><Undo2 size={14} /> {resetConfirm ? 'Confirm reset all stats' : 'Reset all stats'}</Button></div>} />
    <Card className="activity-history-card">
      <div className="activity-history-list">{entries.map((entry) => {
        const metric = entry.historyType === 'trackable' ? preset.data?.metrics.find((item) => item.id === entry.metricId) : undefined
        const value = entry.numericValue ?? (entry.booleanValue === true ? 'Done' : entry.booleanValue === false ? 'Missed' : entry.textValue)
        return <div key={`${entry.historyType}:${entry.id}`}>
          <div className={`activity-history-icon ${entry.historyType}`}><Undo2 size={14} /></div>
          <div><strong>{entry.historyType === 'trackable' ? String(metric?.name ?? entry.metricId) : String(entry.note ?? entry.source)}</strong><span>{entry.historyType === 'trackable' ? `${String(value ?? 'Logged')} ${metric?.unit ?? ''}` : `+${String(entry.xp ?? 0)} XP · +${String(entry.coins ?? 0)} coins · +${String(entry.gems ?? 0)} gems`} · {String(entry.date)}</span></div>
          <StatusBadge tone={entry.historyType === 'trackable' ? 'neutral' : 'good'}>{entry.historyType}</StatusBadge>
          <Button variant="ghost" disabled={undoing === entry.id} onClick={() => void undo(entry)}><Undo2 size={13} /> Undo</Button>
        </div>
      })}{!entries.length && <Empty>No tracked activity yet.</Empty>}</div>
    </Card>
  </>
}

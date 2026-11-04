import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Check, ChevronRight, CircleDollarSign, Coins, HeartPulse, Pencil, Plus,
  ImagePlus, LockKeyhole, RefreshCw, Save, Settings2, Sparkles, Trash2, TrendingUp, Trophy, UnlockKeyhole, X
} from 'lucide-react'
import type {
  AccountingMotivationSummary,
  AreaProgress,
  EntityRecord,
  LevelingSettings,
  ProgressionRecalculation,
  ProgressionSource,
  ProgressionSourceRule,
  ProgressionSummary,
  RewardCatalogItem
} from '@shared/contracts'
import { rewardFinancialLockState } from '@shared/reward-financial-lock'
import { Button, Empty, ErrorNotice, Modal, PageHeader, StatusBadge } from '../components/ui'
import '../leveling.css'

type LevelingTab = 'level' | 'earn' | 'rewards'
type Difficulty = LevelingSettings['difficulty']
type SourceRule = ProgressionSourceRule

const difficultyCopy: Record<Difficulty, { title: string; note: string }> = {
  relaxed: { title: 'Relaxed', note: 'Levels arrive quickly. Best while learning the system.' },
  balanced: { title: 'Balanced', note: 'Steady progress without turning tracking into the job.' },
  hard: { title: 'Hard', note: 'More proof is required for every level.' },
  brutal: { title: 'Brutal', note: 'Slow progression for long-term use.' },
  custom: { title: 'Custom', note: 'Choose the XP requirement yourself.' }
}

const windowCopy: Record<SourceRule['limitWindow'], string> = {
  day: 'per day',
  week: 'per week',
  lifetime: 'all time'
}

function number(value: number): string {
  return new Intl.NumberFormat().format(Math.round(Number(value) || 0))
}

function accountingMoney(minor: number, currency: string): string {
  const scale = currency === 'VND' ? 0 : currency === 'USDT' ? 6 : 2
  return new Intl.NumberFormat(currency === 'VND' ? 'vi-VN' : 'en-US', {
    style: 'currency',
    currency: currency === 'USDT' ? 'USD' : currency,
    minimumFractionDigits: 0,
    maximumFractionDigits: currency === 'VND' ? 0 : 2
  }).format(minor / 10 ** scale).replace('$', currency === 'USDT' ? 'USDT ' : '$')
}

function accountingScale(currency: string): number {
  return currency === 'VND' ? 0 : currency === 'USDT' ? 6 : 2
}

function financialInputValue(minor: number | undefined, currency: string): string {
  return minor && minor > 0 ? String(minor / 10 ** accountingScale(currency)) : ''
}

function financialInputMinor(value: string, currency: string): number | undefined {
  if (!value) return undefined
  const numeric = Number(value)
  return Number.isFinite(numeric) && numeric > 0 ? Math.round(numeric * 10 ** accountingScale(currency)) : undefined
}

function percent(value: number): string {
  return `${Math.round(Math.max(0, Math.min(100, Number(value) || 0)))}%`
}

function eventTime(value?: string): string {
  if (!value) return ''
  const parsed = new Date(value)
  return Number.isFinite(parsed.getTime())
    ? parsed.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
    : ''
}

function emptyReward(kind: 'standard' | 'milestone' = 'standard'): RewardCatalogItem {
  const timestamp = new Date().toISOString()
  return {
    id: `reward_${crypto.randomUUID()}`,
    title: '',
    description: '',
    category: '',
    kind,
    ...(kind === 'milestone' ? { milestoneOrder: 1 } : {}),
    costCoins: 0,
    requiredLevel: undefined,
    repeatable: false,
    restoreHp: 0,
    active: true,
    createdAt: timestamp,
    updatedAt: timestamp
  }
}

function rewardBlockReason(reward: RewardCatalogItem, summary?: ProgressionSummary, financials?: AccountingMotivationSummary): string | undefined {
  if (!reward.active) return 'Unavailable'
  if ((reward.requiredLevel ?? 0) > (summary?.level ?? 0)) return `Level ${reward.requiredLevel} required`
  if (reward.areaRequirement && !reward.areaRequirement.completed) return `${reward.areaRequirement.title} Level ${reward.areaRequirement.requiredLevel} required`
  if (reward.goalRequirement && !reward.goalRequirement.completed) return `Complete ${reward.goalRequirement.title}`
  const financialLock = rewardFinancialLockState(reward, financials)
  if (financialLock.configured && !financialLock.available) return 'Accounting unavailable'
  const blockedFinancial = financialLock.checks.find((check) => !check.completed)
  if (blockedFinancial) return `${accountingMoney(blockedFinancial.gapMinor, financialLock.currency)} more ${blockedFinancial.label.toLowerCase()} needed`
  if (reward.costCoins > (summary?.coins ?? 0)) return `${number(reward.costCoins - (summary?.coins ?? 0))} more coins needed`
  if (summary && !summary.rewardMarket.unlimited && reward.costCoins > summary.rewardMarket.remainingThisMonth) return 'Monthly Market lock'
  return undefined
}

async function compressedRewardImage(file: File): Promise<string> {
  if (!file.type.startsWith('image/')) throw new Error('Choose an image file.')
  if (file.size > 20 * 1024 * 1024) throw new Error('Choose an image smaller than 20 MB.')
  const bitmap = await createImageBitmap(file)
  try {
    const scale = Math.min(1, 1400 / bitmap.width, 900 / bitmap.height)
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Could not prepare this reward image.')
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    const imageUrl = canvas.toDataURL('image/webp', .82)
    if (imageUrl.length > 2_500_000) throw new Error('The compressed image is still too large. Choose a smaller picture.')
    return imageUrl
  } finally {
    bitmap.close()
  }
}

function LevelHero({ summary }: { summary: ProgressionSummary }) {
  const progress = summary.requiredXp > 0 ? summary.currentLevelXp / summary.requiredXp * 100 : 0
  return <section className={`leveling-hero ${summary.enabled ? '' : 'is-disabled'}`}>
    <div className="leveling-level-mark"><span>LEVEL</span><strong>{summary.level}</strong></div>
    <div className="leveling-progress-copy">
      <header><div><span>{summary.enabled ? 'Current progress' : 'Leveling is paused'}</span><strong>{number(summary.currentLevelXp)} <small>/ {number(summary.requiredXp)} XP</small></strong></div><b>{percent(progress)}</b></header>
      <div className="leveling-progress-track" role="progressbar" aria-label="Current level progress" aria-valuemin={0} aria-valuemax={summary.requiredXp} aria-valuenow={summary.currentLevelXp}><i style={{ width: `${Math.max(0, Math.min(100, progress))}%` }} /></div>
      <footer><span>{number(summary.xpRemaining)} XP to Level {summary.level + 1}</span><span>{difficultyCopy[summary.difficulty]?.title ?? summary.difficulty}</span></footer>
    </div>
    <div className="leveling-hero-stats">
      <div><Coins size={15} /><span>Coins</span><strong>{number(summary.coins)}</strong></div>
      <div><HeartPulse size={15} /><span>Health</span><strong>{number(summary.health)}</strong></div>
      <div><TrendingUp size={15} /><span>Lifetime XP</span><strong>{number(summary.lifetimeXp)}</strong></div>
    </div>
  </section>
}

function LevelTab({
  summary,
  settings,
  setSettings,
  saveSettings,
  saving,
  recalculate,
  recalculating,
  recalculation,
  recalculationApplied,
  resetLatestPenalty,
  penaltyResetting,
  resetProgression,
  resetting
}: {
  summary: ProgressionSummary
  settings: LevelingSettings
  setSettings: (settings: LevelingSettings) => void
  saveSettings: () => Promise<void>
  saving: boolean
  recalculate: (apply: boolean) => Promise<void>
  recalculating: boolean
  recalculation?: ProgressionRecalculation
  recalculationApplied: boolean
  resetLatestPenalty: () => Promise<void>
  penaltyResetting: boolean
  resetProgression: () => Promise<void>
  resetting: boolean
}) {
  const recalculatedXp = recalculation?.summary.lifetimeXp
  const deltaXp = recalculatedXp === undefined ? undefined : recalculatedXp - summary.lifetimeXp

  return <div className="leveling-tab-grid leveling-level-tab">
    <section className="leveling-panel leveling-settings-panel">
      <header><div><span>LEVEL SETTINGS</span><h2>Choose how demanding progression feels.</h2><p>Difficulty changes the distance between levels. Your evidence and completed levels stay intact.</p></div><label className="leveling-master-toggle"><input type="checkbox" checked={settings.enabled} onChange={(event) => setSettings({ ...settings, enabled: event.target.checked })} /><i /><span>{settings.enabled ? 'On' : 'Off'}</span></label></header>
      <div className="leveling-difficulty-options">
        {(Object.keys(difficultyCopy) as Difficulty[]).map((difficulty) => <button key={difficulty} type="button" className={settings.difficulty === difficulty ? 'active' : ''} onClick={() => setSettings({ ...settings, difficulty })}><span>{difficultyCopy[difficulty].title}</span><small>{difficultyCopy[difficulty].note}</small>{settings.difficulty === difficulty && <Check size={14} />}</button>)}
      </div>
      {settings.difficulty === 'custom' && <label className="leveling-inline-field"><span>XP needed per level</span><input type="number" min="1" step="10" value={settings.customXpPerLevel} onChange={(event) => setSettings({ ...settings, customXpPerLevel: Math.max(1, Number(event.target.value) || 1) })} /><small>This takes effect after the current level.</small></label>}
      <label className="leveling-inline-field"><span>Monthly Reward Market cap</span><input type="number" min="1" step="50" value={settings.monthlyRewardSpendCap} onChange={(event) => setSettings({ ...settings, monthlyRewardSpendCap: Math.max(1, Number(event.target.value) || 1) })} /><small>An Outcome Goal can unlock unlimited spending for its completion month.</small></label>
      <div className="leveling-panel-actions"><span>Changes affect future earning. Existing history is never rewritten automatically.</span><Button disabled={saving} onClick={() => void saveSettings()}><Save size={14} />{saving ? 'Saving…' : 'Save level settings'}</Button></div>
    </section>

    <aside className="leveling-panel leveling-next-panel">
      <span className="leveling-panel-kicker">NEXT</span>
      {summary.nextReward ? <><div className="leveling-next-icon"><Trophy size={20} /></div><h2>{summary.nextReward.title}</h2><p>{summary.nextReward.ready ? 'You can claim this reward now.' : summary.nextReward.coinGap > 0 ? `${number(summary.nextReward.coinGap)} more coins are needed.` : 'Keep moving the level bar.'}</p><div className="leveling-next-meta"><span>{summary.nextReward.costCoins ? `${number(summary.nextReward.costCoins)} coins` : 'No coin cost'}</span>{summary.nextReward.requiredLevel && <span>Level {summary.nextReward.requiredLevel}</span>}</div></> : <><div className="leveling-next-icon"><Sparkles size={20} /></div><h2>Level {summary.level + 1}</h2><p>{number(summary.xpRemaining)} verified XP remains. Add a reward only if it makes the work more meaningful.</p></>}
    </aside>

    <section className="leveling-panel leveling-standing-panel">
      <header><div><span>CURRENT RULES</span><h2>What progression is doing now</h2></div><b>{Math.round(summary.earningMultiplier * 100)}% earning rate</b></header>
      <div className="leveling-standing-grid"><article><span>Current level cost</span><strong>{number(summary.xpPerLevel)} XP</strong><small>{difficultyCopy[summary.difficulty].title} difficulty</small></article><article><span>Weekly pass line</span><strong>80%</strong><small>Below it: 25% of coins are lost</small></article><article><span>Health</span><strong>{number(summary.health)} / 100 HP</strong><small>Stalled goals cost 15 HP, capped at 45 per week</small></article><article><span>Current earning</span><strong>{Math.round(summary.earningMultiplier * 100)}%</strong><small>{summary.earningMultiplier < 1 ? 'A temporary debuff is active' : 'No debuff is active'}</small></article><article><span>At zero health</span><strong>−10% active-bar XP</strong><small>Corrections are accepted for 24 hours</small></article><article><span>Last progression event</span><strong>{summary.lastEvent ? `${summary.lastEvent.xp >= 0 ? '+' : ''}${number(summary.lastEvent.xp)} XP` : 'No event yet'}</strong><small>{summary.lastEvent ? `${summary.lastEvent.kind.replaceAll('_', ' ')} · ${eventTime(summary.lastEvent.occurredAt)}` : 'Verified work will appear here'}</small></article></div>
    </section>

    <details className="leveling-panel leveling-recalculate-details">
      <summary><div><Settings2 size={16} /><span><strong>Advanced</strong><small>Safe consequence and evidence recalculation</small></span></div><ChevronRight size={14} /></summary>
      <div className="leveling-recalculate-panel"><label className="leveling-safe-consequence"><span>Safe consequence</span><small>A concrete consequence you choose if health reaches zero.</small><textarea rows={2} value={settings.safeConsequence} onChange={(event) => setSettings({ ...settings, safeConsequence: event.target.value })} placeholder="A safe, concrete consequence you choose" /></label><div className="leveling-recalculate-copy"><RefreshCw size={18} /><div><h2>Recalculate from evidence</h2><p>Preview what the level would be if XP were rebuilt from your saved evidence. Nothing changes until you apply it.</p></div></div>{recalculation && <div className="leveling-recalculation-result"><span>{recalculationApplied ? 'Applied' : 'Preview'}</span><strong>{deltaXp === undefined ? 'Ready' : `${deltaXp >= 0 ? '+' : ''}${number(deltaXp)} XP`}</strong><small>{number(recalculation.summary.lifetimeXp)} lifetime XP in the result</small><small>{number(recalculation.changedSourceIds.length)} evidence sources checked</small></div>}<div><Button variant="secondary" disabled={saving} onClick={() => void saveSettings()}><Save size={14} />Save consequence</Button><Button variant="secondary" disabled={recalculating} onClick={() => void recalculate(false)}>{recalculating ? 'Checking…' : 'Preview'}</Button>{recalculation && !recalculationApplied && <Button disabled={recalculating} onClick={() => void recalculate(true)}>Apply recalculation</Button>}</div><div className="leveling-reset-row is-penalty-reset"><span><strong>Reset latest penalty</strong><small>Reverse the latest closed week’s Coin loss, HP damage, Rep Debt, and death/debuff effect. The report, score, earned work, and current week stay intact.</small></span><Button variant="secondary" disabled={penaltyResetting} onClick={() => void resetLatestPenalty()}><RefreshCw size={14} />{penaltyResetting ? 'Reversing…' : 'Reset latest penalty'}</Button></div><div className="leveling-reset-row"><span><strong>Reset progression</strong><small>Return to Level 1 with 0 XP and 0 Coins. Metrics, Goals, Identity evidence, rewards, and history remain intact.</small></span><Button variant="danger" disabled={resetting} onClick={() => void resetProgression()}><Trash2 size={14} />{resetting ? 'Resetting…' : 'Reset Level & Coins'}</Button></div></div>
    </details>
  </div>
}

function EarnTab({ settings, setSettings, save, saving, multiplier }: { settings: LevelingSettings; setSettings: (settings: LevelingSettings) => void; save: (settings?: LevelingSettings) => Promise<void>; saving: boolean; multiplier: number }) {
  const rules = (Object.entries(settings.sources) as Array<[ProgressionSource, SourceRule]>)
    .filter(([source]) => source !== 'calendar_task')

  function nextSettings(source: ProgressionSource, patch: Partial<SourceRule>): LevelingSettings {
    return {
      ...settings,
      sources: {
        ...settings.sources,
        [source]: { ...settings.sources[source], ...patch }
      }
    }
  }

  function updateRule(source: ProgressionSource, patch: Partial<SourceRule>, commit = false): void {
    const next = nextSettings(source, patch)
    setSettings(next)
    if (commit) void save(next)
  }

  return <div className="leveling-earn-layout">
    <section className="leveling-panel leveling-source-panel">
      <header><div><span>EARN RULES</span><h2>Choose what counts.</h2><p>Each source can award XP and coins, with a simple limit that prevents duplicate or runaway rewards.</p></div><div className="leveling-rate-pill"><TrendingUp size={13} />{Math.round(multiplier * 100)}% current rate</div></header>
      <div className="leveling-source-head"><span>Evidence source</span><span>XP</span><span>Coins</span><span>Limit</span><span>Window</span><span>Minutes</span></div>
      <div className="leveling-source-list">{rules.map(([source, rule]) => <article className={rule.enabled ? '' : 'is-disabled'} key={source}>
        <label className="leveling-rule-toggle"><input type="checkbox" checked={rule.enabled} onChange={(event) => updateRule(source, { enabled: event.target.checked }, true)} /><i /><span><strong>{rule.label}</strong><small>{rule.enabled ? 'Counts toward progression' : 'Does not award progression'}</small></span></label>
        <label><span>XP</span><input aria-label={`${rule.label} XP`} type="number" min="0" value={rule.xp} disabled={source === 'level_up'} title={source === 'level_up' ? 'Level-up rewards are Coin-only to prevent recursive XP.' : undefined} onChange={(event) => updateRule(source, { xp: Math.max(0, Number(event.target.value) || 0) })} onBlur={() => void save(settings)} /></label>
        <label><span>Coins</span><input aria-label={`${rule.label} coins`} type="number" min="0" value={rule.coins} onChange={(event) => updateRule(source, { coins: Math.max(0, Number(event.target.value) || 0) })} onBlur={() => void save(settings)} /></label>
        <label><span>Limit</span><input aria-label={`${rule.label} limit`} type="number" min="0" value={rule.limit ?? 0} onChange={(event) => updateRule(source, { limit: Math.max(0, Number(event.target.value) || 0) })} onBlur={() => void save(settings)} /></label>
        <label><span>Window</span><select aria-label={`${rule.label} limit window`} value={rule.limitWindow} onChange={(event) => updateRule(source, { limitWindow: event.target.value as SourceRule['limitWindow'] }, true)}>{(Object.keys(windowCopy) as SourceRule['limitWindow'][]).map((value) => <option value={value} key={value}>{windowCopy[value]}</option>)}</select></label>
        <label><span>Minutes</span>{rule.unitMinutes !== undefined || source === 'focus' ? <input aria-label={`${rule.label} minutes per award`} type="number" min="1" value={rule.unitMinutes ?? 1} onChange={(event) => updateRule(source, { unitMinutes: Math.max(1, Number(event.target.value) || 1) })} onBlur={() => void save(settings)} /> : <em>—</em>}</label>
      </article>)}{!rules.length && <Empty>No earning sources are available yet.</Empty>}</div>
      <div className="leveling-panel-actions"><span>Changes save when you leave a field and apply to the next progress immediately. Existing rewards never change. A limit of 0 means unlimited.</span><Button disabled={saving} onClick={() => void save(settings)}><Save size={14} />{saving ? 'Saving…' : 'Save now'}</Button></div>
    </section>
  </div>
}

function RewardEditor({ reward, defaultKind, outcomeGoals, inputGoals, areas, currency, close, save, saving }: { reward?: RewardCatalogItem; defaultKind: 'standard' | 'milestone'; outcomeGoals: EntityRecord[]; inputGoals: EntityRecord[]; areas: AreaProgress[]; currency: string; close: () => void; save: (reward: RewardCatalogItem) => Promise<void>; saving: boolean }) {
  const [draft, setDraft] = useState<RewardCatalogItem>(reward ? { ...reward } : emptyReward(defaultKind))
  const [imageBusy, setImageBusy] = useState(false)
  const [imageError, setImageError] = useState('')
  const set = <K extends keyof RewardCatalogItem>(key: K, value: RewardCatalogItem[K]): void => setDraft((current) => ({ ...current, [key]: value }))
  const goalLockValue = draft.requiredGoalType && draft.requiredGoalId ? `${draft.requiredGoalType}:${draft.requiredGoalId}` : ''

  function setGoalLock(value: string): void {
    if (!value) {
      setDraft((current) => ({ ...current, requiredGoalType: undefined, requiredGoalId: undefined, goalRequirement: undefined }))
      return
    }
    const separator = value.indexOf(':')
    const type = value.slice(0, separator) as RewardCatalogItem['requiredGoalType']
    const id = value.slice(separator + 1)
    setDraft((current) => ({ ...current, requiredGoalType: type, requiredGoalId: id, goalRequirement: undefined }))
  }

  async function uploadImage(file?: File): Promise<void> {
    if (!file) return
    setImageBusy(true)
    setImageError('')
    try {
      set('imageUrl', await compressedRewardImage(file))
    } catch (error) {
      setImageError(error instanceof Error ? error.message : 'Could not use this image.')
    } finally {
      setImageBusy(false)
    }
  }

  return <div className="leveling-reward-editor">
    <div className={`leveling-reward-image-editor${draft.imageUrl ? ' has-image' : ''}`}>
      {draft.imageUrl ? <img src={draft.imageUrl} alt={`${draft.title || 'Reward'} preview`} /> : <div><ImagePlus size={23} /><strong>Visualize the reward</strong><span>Add a picture that makes the payoff feel real.</span></div>}
      <div className="leveling-reward-image-actions">
        <label><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" disabled={imageBusy} onChange={(event) => { const input = event.currentTarget; const file = input.files?.[0]; input.value = ''; void uploadImage(file) }} /><ImagePlus size={13} />{imageBusy ? 'Preparing…' : draft.imageUrl ? 'Replace picture' : 'Upload picture'}</label>
        {draft.imageUrl && <button type="button" aria-label="Remove reward picture" onClick={() => { set('imageUrl', undefined); setImageError('') }}><X size={13} /> Remove</button>}
      </div>
      {imageError && <small role="alert">{imageError}</small>}
    </div>
    <label><span>Reward name</span><input autoFocus value={draft.title} onChange={(event) => set('title', event.target.value)} placeholder="Guilt-free movie night" /></label>
    <label><span>Category <small>optional · create any category</small></span><input value={draft.category ?? ''} onChange={(event) => set('category', event.target.value)} placeholder="Activities, Fitness, Food…" /></label>
    <label><span>Why it is worth earning <small>optional</small></span><textarea rows={3} value={draft.description ?? ''} onChange={(event) => set('description', event.target.value)} placeholder="A short reminder—not an admin task." /></label>
    <div className="leveling-reward-fields">
      <label><span>Coin cost</span><input type="number" min="0" value={draft.costCoins} onChange={(event) => set('costCoins', Math.max(0, Number(event.target.value) || 0))} /></label>
      <label><span>Minimum level <small>optional</small></span><input type="number" min="0" value={draft.requiredLevel ?? ''} onChange={(event) => set('requiredLevel', event.target.value ? Math.max(0, Number(event.target.value)) : undefined)} /></label>
      <label><span>Restore health <small>optional</small></span><input type="number" min="0" value={draft.restoreHp ?? 0} onChange={(event) => set('restoreHp', Math.max(0, Number(event.target.value) || 0))} /></label>
    </div>
    <div className="leveling-reward-financial-locks">
      <span><LockKeyhole size={13} /> Accounting locks <small>optional · {currency}</small></span>
      <div className="leveling-reward-fields">
        <label><span>Minimum balance</span><input type="number" min="0" step={currency === 'VND' ? 1 : .01} value={financialInputValue(draft.requiredBalanceMinor, currency)} onChange={(event) => set('requiredBalanceMinor', financialInputMinor(event.target.value, currency))} placeholder="No lock" /></label>
        <label><span>Income this month</span><input type="number" min="0" step={currency === 'VND' ? 1 : .01} value={financialInputValue(draft.requiredCurrentMonthRevenueMinor, currency)} onChange={(event) => set('requiredCurrentMonthRevenueMinor', financialInputMinor(event.target.value, currency))} placeholder="No lock" /></label>
        <label><span>Average income / month</span><input type="number" min="0" step={currency === 'VND' ? 1 : .01} value={financialInputValue(draft.requiredAverageMonthlyRevenueMinor, currency)} onChange={(event) => set('requiredAverageMonthlyRevenueMinor', financialInputMinor(event.target.value, currency))} placeholder="No lock" /></label>
      </div>
    </div>
    {draft.kind === 'milestone' && <label><span>Position on reward path</span><input type="number" min="1" step="1" value={draft.milestoneOrder ?? 1} onChange={(event) => set('milestoneOrder', Math.max(1, Math.round(Number(event.target.value) || 1)))} /></label>}
    <div className="leveling-reward-fields">
      <label><span>Area lock <small>optional</small></span><select value={draft.requiredAreaId ?? ''} onChange={(event) => setDraft((current) => ({ ...current, requiredAreaId: event.target.value || undefined, requiredAreaLevel: event.target.value ? Math.max(1, Number(current.requiredAreaLevel) || 1) : undefined, areaRequirement: undefined }))}><option value="">No Area lock</option>{areas.map((area) => <option value={area.id} key={area.id}>{area.title}</option>)}</select></label>
      <label><span>Area level</span><input type="number" min="1" disabled={!draft.requiredAreaId} value={draft.requiredAreaLevel ?? ''} onChange={(event) => set('requiredAreaLevel', event.target.value ? Math.max(1, Math.floor(Number(event.target.value) || 1)) : undefined)} /></label>
    </div>
    <label className="leveling-reward-goal-lock"><span><LockKeyhole size={13} /> Goal lock <small>optional</small></span><select value={goalLockValue} onChange={(event) => setGoalLock(event.target.value)}><option value="">No Goal lock</option><optgroup label="Output Goals">{outcomeGoals.map((goal) => <option value={`outcome_goal:${goal.id}`} key={goal.id}>{String(goal.title ?? goal.name ?? goal.id)}{String(goal.status).toLowerCase() === 'done' ? ' · Done' : ''}</option>)}</optgroup><optgroup label="Input Goals">{inputGoals.map((goal) => <option value={`input_goal:${goal.id}`} key={goal.id}>{String(goal.title ?? goal.name ?? goal.id)}{String(goal.status).toLowerCase() === 'done' ? ' · Done' : ''}</option>)}</optgroup></select><small>The reward remains locked until this specific goal reaches completion.</small></label>
    <div className="leveling-reward-switches"><label><input type="checkbox" checked={draft.repeatable} onChange={(event) => set('repeatable', event.target.checked)} /><i /><span><strong>Repeatable</strong><small>Can be claimed more than once.</small></span></label><label><input type="checkbox" checked={draft.active} onChange={(event) => set('active', event.target.checked)} /><i /><span><strong>Available</strong><small>Show this reward as claimable.</small></span></label></div>
    <div className="leveling-reward-editor-actions"><Button variant="ghost" onClick={close}>Cancel</Button><Button disabled={!draft.title.trim() || saving} onClick={() => void save({ ...draft, title: draft.title.trim(), description: draft.description?.trim() || undefined })}><Save size={14} />{saving ? 'Saving…' : 'Save reward'}</Button></div>
  </div>
}

function RewardsTab({ summary, rewards, financials, kind = 'standard', edit, create, remove, claim, deleting, claiming }: { summary: ProgressionSummary; rewards: RewardCatalogItem[]; financials?: AccountingMotivationSummary; kind?: 'standard' | 'milestone'; edit: (reward: RewardCatalogItem) => void; create: () => void; remove: (reward: RewardCatalogItem) => Promise<void>; claim: (reward: RewardCatalogItem) => Promise<void>; deleting?: string; claiming?: string }) {
  const matchingRewards = rewards.filter((reward) => (reward.kind ?? 'standard') === kind)
  const activeRewards = matchingRewards.filter((reward) => reward.active)
  const categories = [...new Set(activeRewards.map((reward) => reward.category?.trim() || 'Uncategorized'))].sort((left, right) => left.localeCompare(right))
  const [requestedCategory, setRequestedCategory] = useState('All')
  const selectedCategory = requestedCategory === 'All' || categories.includes(requestedCategory) ? requestedCategory : 'All'
  const visibleRewards = selectedCategory === 'All'
    ? activeRewards
    : activeRewards.filter((reward) => (reward.category?.trim() || 'Uncategorized') === selectedCategory)
  const orderedRewards = kind === 'milestone'
    ? [...visibleRewards].sort((left, right) => Number(left.milestoneOrder ?? 0) - Number(right.milestoneOrder ?? 0) || left.costCoins - right.costCoins)
    : visibleRewards
  return <section className="leveling-panel leveling-rewards-panel">
    <header><div><span>{kind === 'milestone' ? 'MILESTONE REWARDS' : 'REWARDS'}</span><h2>{kind === 'milestone' ? 'Build a reward path worth climbing.' : 'Spend proof on something you actually value.'}</h2><p>{kind === 'milestone' ? 'Arrange meaningful prizes into a visible progression map. Every node uses the same real Coin and Goal locks.' : 'Keep the list short. Rewards are direct and deterministic—there are no random drops.'}</p></div><div className="leveling-market-balance">{financials && <div className="leveling-real-money"><div><span>Starting balance</span><strong>{accountingMoney(financials.startingBalanceMinor, financials.currency)}</strong></div><div><span>Current balance</span><strong>{accountingMoney(financials.currentBalanceMinor, financials.currency)}</strong></div><div><span>Profit made</span><strong>{accountingMoney(financials.cumulativeNetProfitMinor, financials.currency)}</strong></div><div><span>5% spendable</span><strong>{accountingMoney(financials.rewardAllowanceMinor, financials.currency)}</strong></div></div>}<div className="leveling-reward-balance"><Coins size={16} /><span>Wallet</span><strong>{number(summary.coins)}</strong></div><div className={`leveling-market-lock${summary.rewardMarket.unlimited ? ' is-unlocked' : ''}`}>{summary.rewardMarket.unlimited ? <UnlockKeyhole size={14} /> : <LockKeyhole size={14} />}<span>{summary.rewardMarket.unlimited ? 'Unlimited this month' : `${number(summary.rewardMarket.spentThisMonth)} / ${number(summary.rewardMarket.monthlyCap)} spent`}</span></div></div><Button onClick={create}><Plus size={14} />Add {kind === 'milestone' ? 'milestone' : 'reward'}</Button></header>
    <div className={`leveling-market-meter${summary.rewardMarket.unlimited ? ' is-unlocked' : ''}`}><div><span>{summary.rewardMarket.unlimited ? `Market breached by ${summary.rewardMarket.unlockedByGoal?.title ?? 'Outcome Goal'}` : `${number(summary.rewardMarket.remainingThisMonth)} Coins remain this month`}</span><small>{summary.rewardMarket.unlimited ? 'The monthly spending lock is removed until next month.' : 'Complete an Outcome Goal marked “Unlock unlimited Market” to break the cap.'}</small></div><i><b style={{ width: `${summary.rewardMarket.unlimited ? 100 : Math.min(100, summary.rewardMarket.spentThisMonth / Math.max(1, summary.rewardMarket.monthlyCap) * 100)}%` }} /></i></div>
    {activeRewards.length > 0 && <nav className="leveling-reward-categories" aria-label="Reward categories"><button type="button" className={selectedCategory === 'All' ? 'is-active' : ''} onClick={() => setRequestedCategory('All')}>All <span>{activeRewards.length}</span></button>{categories.map((category) => <button type="button" className={selectedCategory === category ? 'is-active' : ''} onClick={() => setRequestedCategory(category)} key={category}>{category} <span>{activeRewards.filter((reward) => (reward.category?.trim() || 'Uncategorized') === category).length}</span></button>)}</nav>}
    <div className={`leveling-reward-grid${kind === 'milestone' ? ' is-milestone-map' : ''}`}>{orderedRewards.map((reward, index) => {
      const financialLock = rewardFinancialLockState(reward, financials)
      const blocked = rewardBlockReason(reward, summary, financials)
      return <article key={reward.id} className={blocked ? 'is-blocked' : ''}>
        {kind === 'milestone' && <div className="leveling-milestone-node"><span>{index + 1}</span><b>MILESTONE {number(reward.milestoneOrder ?? index + 1)}</b></div>}
        {reward.imageUrl ? <img className="leveling-reward-image" src={reward.imageUrl} alt="" /> : <div className="leveling-reward-icon"><Trophy size={18} /></div>}
        <div className="leveling-reward-copy"><header><h3>{reward.title}</h3>{reward.repeatable && <StatusBadge>Repeatable</StatusBadge>}</header><small className="leveling-reward-category">{reward.category?.trim() || 'Uncategorized'}</small><p>{reward.description || 'A reward you chose for meaningful progress.'}</p><div><span><Coins size={12} />{number(reward.costCoins)}</span>{reward.requiredLevel !== undefined && <span>Level {reward.requiredLevel}</span>}{reward.areaRequirement && <span className={reward.areaRequirement.completed ? 'is-cleared' : 'is-locked'}>{reward.areaRequirement.completed ? <UnlockKeyhole size={11} /> : <LockKeyhole size={11} />}{reward.areaRequirement.title} LV {reward.areaRequirement.requiredLevel}</span>}{reward.goalRequirement && <span className={reward.goalRequirement.completed ? 'is-cleared' : 'is-locked'}>{reward.goalRequirement.completed ? <UnlockKeyhole size={11} /> : <LockKeyhole size={11} />}{reward.goalRequirement.title}</span>}{financialLock.checks.map((check) => <span className={check.completed ? 'is-cleared' : 'is-locked'} key={check.kind}>{check.completed ? <UnlockKeyhole size={11} /> : <LockKeyhole size={11} />}{check.label} · {accountingMoney(check.requiredMinor, financialLock.currency)}</span>)}{Boolean(reward.restoreHp) && <span><HeartPulse size={12} />+{number(reward.restoreHp ?? 0)} health</span>}</div></div>
        <div className="leveling-reward-actions"><Button variant="ghost" aria-label={`Edit ${reward.title}`} onClick={() => edit(reward)}><Pencil size={13} /></Button><Button variant="ghost" aria-label={`Delete ${reward.title}`} disabled={deleting === reward.id} onClick={() => void remove(reward)}><Trash2 size={13} /></Button><Button disabled={Boolean(blocked) || claiming === reward.id} onClick={() => void claim(reward)}>{claiming === reward.id ? 'Claiming…' : blocked ?? 'Claim reward'}<ChevronRight size={13} /></Button></div>
      </article>
    })}{!activeRewards.length && <Empty>{kind === 'milestone' ? 'Add the first prize on your Milestone Reward path.' : 'Add one real reward you would genuinely enjoy.'}</Empty>}{activeRewards.length > 0 && !visibleRewards.length && <Empty>No rewards in this category.</Empty>}</div>
    {matchingRewards.some((reward) => !reward.active) && <details className="leveling-inactive-rewards" open={!activeRewards.length}><summary>{matchingRewards.filter((reward) => !reward.active).length} unavailable reward{matchingRewards.filter((reward) => !reward.active).length === 1 ? '' : 's'} · open to restore</summary>{matchingRewards.filter((reward) => !reward.active).map((reward) => <button key={reward.id} onClick={() => edit(reward)}><span>{reward.title}</span><Pencil size={13} /></button>)}</details>}
  </section>
}

export function LevelingPage({ initialTab = 'level', rewardsOnly = false, catalogKind = 'standard' }: { initialTab?: LevelingTab; rewardsOnly?: boolean; catalogKind?: 'standard' | 'milestone' } = {}) {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<LevelingTab>(initialTab)
  const [settingsDraft, setSettingsDraft] = useState<LevelingSettings>()
  const [rewardEditorOpen, setRewardEditorOpen] = useState(false)
  const [editingReward, setEditingReward] = useState<RewardCatalogItem>()
  const [deletePending, setDeletePending] = useState<string>()
  const [recalculation, setRecalculation] = useState<ProgressionRecalculation>()
  const [recalculationApplied, setRecalculationApplied] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState<unknown>()

  const summary = useQuery({ queryKey: ['progression', 'summary'], queryFn: () => window.transcendence.progression.getSummary() })
  const settings = useQuery({ queryKey: ['progression', 'settings'], queryFn: () => window.transcendence.progression.getSettings() })
  const rewards = useQuery({ queryKey: ['progression', 'rewards'], queryFn: () => window.transcendence.progression.listRewards() })
  const outcomeGoals = useQuery({ queryKey: ['workspace-records', 'db_goals'], queryFn: () => window.transcendence.workspace.listRecords('db_goals') })
  const inputGoals = useQuery({ queryKey: ['workspace-records', 'db_input_goals'], queryFn: () => window.transcendence.workspace.listRecords('db_input_goals') })
  const areas = useQuery({ queryKey: ['areas', 'overview'], queryFn: () => window.transcendence.areas.overview() })
  const financials = useQuery({ queryKey: ['accounting', 'motivation'], queryFn: () => window.transcendence.accounting.motivation(), enabled: rewardsOnly || tab === 'rewards', refetchInterval: 60_000 })

  const settingsMutation = useMutation({
    mutationFn: (patch: Partial<LevelingSettings>) => window.transcendence.progression.updateSettings(patch),
    onSuccess: async (saved) => {
      queryClient.setQueryData(['progression', 'settings'], saved)
      setSettingsDraft(saved)
      setStatus('Saved.')
      setError(undefined)
      await queryClient.invalidateQueries({ queryKey: ['progression', 'summary'] })
    },
    onError: (cause) => setError(cause)
  })

  const rewardSaveMutation = useMutation({
    mutationFn: (reward: RewardCatalogItem) => window.transcendence.progression.saveReward(reward),
    onSuccess: async () => {
      setRewardEditorOpen(false)
      setEditingReward(undefined)
      setStatus('Reward saved.')
      setError(undefined)
      await Promise.all([queryClient.invalidateQueries({ queryKey: ['progression', 'rewards'] }), queryClient.invalidateQueries({ queryKey: ['progression', 'summary'] })])
    },
    onError: (cause) => setError(cause)
  })

  const rewardDeleteMutation = useMutation({
    mutationFn: (id: string) => window.transcendence.progression.deleteReward(id),
    onSuccess: async () => {
      setDeletePending(undefined)
      setStatus('Reward removed.')
      setError(undefined)
      await queryClient.invalidateQueries({ queryKey: ['progression', 'rewards'] })
    },
    onError: (cause) => setError(cause)
  })

  const rewardClaimMutation = useMutation({
    mutationFn: (rewardId: string) => window.transcendence.progression.claimReward({ rewardId, mutationId: crypto.randomUUID() }),
    onSuccess: async () => {
      setStatus('Reward claimed. Enjoy it without guilt.')
      setError(undefined)
      await Promise.all([queryClient.invalidateQueries({ queryKey: ['progression', 'rewards'] }), queryClient.invalidateQueries({ queryKey: ['progression', 'summary'] })])
    },
    onError: (cause) => setError(cause)
  })

  const recalculateMutation = useMutation({
    mutationFn: (apply: boolean) => window.transcendence.progression.recalculate({ apply }),
    onSuccess: async (result, apply) => {
      setRecalculation(result)
      setRecalculationApplied(apply)
      setStatus(apply ? 'Progression rebuilt from saved evidence.' : 'Preview ready. Nothing has changed yet.')
      setError(undefined)
      if (apply) await Promise.all([queryClient.invalidateQueries({ queryKey: ['progression', 'summary'] }), queryClient.invalidateQueries({ queryKey: ['progression', 'settings'] })])
    },
    onError: (cause) => setError(cause)
  })

  const resetMutation = useMutation({
    mutationFn: () => window.transcendence.progression.reset({ mutationId: crypto.randomUUID() }),
    onSuccess: async () => {
      setRecalculation(undefined)
      setRecalculationApplied(false)
      setStatus('Progression reset to Level 1 with 0 XP and 0 Coins.')
      setError(undefined)
      await queryClient.invalidateQueries({ queryKey: ['progression'] })
    },
    onError: (cause) => setError(cause)
  })

  const penaltyResetMutation = useMutation({
    mutationFn: () => window.transcendence.progression.resetLatestPenalty({ mutationId: crypto.randomUUID() }),
    onSuccess: async (result) => {
      setStatus(result.reset && result.weekResult
        ? `Penalty for ${result.weekResult.weekStart}–${result.weekResult.weekEnd} was reversed. The performance report was preserved.`
        : 'No applied weekly penalty was found to reset.')
      setError(undefined)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['progression'] }),
        queryClient.invalidateQueries({ queryKey: ['performance'] })
      ])
    },
    onError: (cause) => setError(cause)
  })

  const queryError = summary.error ?? settings.error ?? rewards.error
  const loading = summary.isLoading || settings.isLoading || rewards.isLoading
  const activeRewards = useMemo(() => rewards.data ?? [], [rewards.data])
  const activeSettings = settingsDraft ?? settings.data

  async function saveDraft(nextSettings?: LevelingSettings): Promise<void> {
    const candidate = nextSettings ?? activeSettings
    if (!candidate) return
    setStatus('')
    await settingsMutation.mutateAsync(candidate)
  }

  async function removeReward(reward: RewardCatalogItem): Promise<void> {
    if (deletePending !== reward.id) {
      setDeletePending(reward.id)
      setStatus(`Press delete again to remove “${reward.title}”.`)
      return
    }
    await rewardDeleteMutation.mutateAsync(reward.id)
  }

  return <div className="leveling-page">
    <PageHeader eyebrow={rewardsOnly ? catalogKind === 'milestone' ? 'REWARD PATH' : 'REWARD CATALOG' : 'PROGRESSION'} title={rewardsOnly ? catalogKind === 'milestone' ? 'Milestone Rewards' : 'Rewards' : 'Leveling'} description={rewardsOnly ? catalogKind === 'milestone' ? 'Map the meaningful rewards waiting beyond your next levels and goals.' : 'Spend the Coins earned by verified work on rewards you chose.' : 'Verified work moves one clear bar. Set the pace, decide what earns progress, and choose rewards that are worth it.'} actions={summary.data && <StatusBadge tone={summary.data.enabled ? 'good' : 'warning'}>{summary.data.enabled ? 'ACTIVE' : 'PAUSED'}</StatusBadge>} />
    <ErrorNotice error={error ?? queryError} />
    {status && <div className="leveling-status" role="status"><Check size={13} />{status}</div>}

    {loading && <section className="leveling-loading"><RefreshCw size={18} /><span>Loading your progression…</span></section>}
    {!loading && summary.data && activeSettings && <>
      {!rewardsOnly && <LevelHero summary={summary.data} />}
      {!rewardsOnly && <nav className="leveling-tabs" aria-label="Leveling sections">{([
        ['level', 'Level', Trophy],
        ['earn', 'Earn', TrendingUp],
        ['rewards', 'Rewards', CircleDollarSign]
      ] as const).map(([value, label, Icon]) => <button type="button" key={value} className={tab === value ? 'active' : ''} onClick={() => setTab(value)}><Icon size={14} />{label}</button>)}</nav>}

      {!rewardsOnly && tab === 'level' && <LevelTab summary={summary.data} settings={activeSettings} setSettings={setSettingsDraft} saveSettings={saveDraft} saving={settingsMutation.isPending} recalculate={async (apply) => { setStatus(''); await recalculateMutation.mutateAsync(apply) }} recalculating={recalculateMutation.isPending} recalculation={recalculation} recalculationApplied={recalculationApplied} resetLatestPenalty={async () => { if (!window.confirm('Reverse the latest applied week penalty? This restores its lost Coins and HP, clears its Rep Debt and death effect, and keeps the weekly report and new week unchanged.')) return; setStatus(''); await penaltyResetMutation.mutateAsync() }} penaltyResetting={penaltyResetMutation.isPending} resetProgression={async () => { if (!window.confirm('Reset Level, XP, and Coins? You will return to Level 1 with 0 XP and 0 Coins. Metrics, Goals, Identity evidence, and history will not be deleted.')) return; setStatus(''); await resetMutation.mutateAsync() }} resetting={resetMutation.isPending} />}
      {!rewardsOnly && tab === 'earn' && <EarnTab settings={activeSettings} setSettings={setSettingsDraft} save={saveDraft} saving={settingsMutation.isPending} multiplier={summary.data.earningMultiplier} />}
      {(rewardsOnly || tab === 'rewards') && <RewardsTab summary={summary.data} rewards={activeRewards} financials={financials.data} kind={rewardsOnly ? catalogKind : 'standard'} create={() => { setEditingReward(undefined); setRewardEditorOpen(true) }} edit={(reward) => { setEditingReward(reward); setRewardEditorOpen(true) }} remove={removeReward} claim={async (reward) => { setStatus(''); await rewardClaimMutation.mutateAsync(reward.id) }} deleting={rewardDeleteMutation.isPending ? rewardDeleteMutation.variables : undefined} claiming={rewardClaimMutation.isPending ? rewardClaimMutation.variables : undefined} />}
    </>}

    <Modal open={rewardEditorOpen} onOpenChange={setRewardEditorOpen} title={editingReward ? `Edit ${catalogKind === 'milestone' ? 'milestone' : 'reward'}` : `Add ${catalogKind === 'milestone' ? 'milestone' : 'reward'}`} description="One clear reward, one cost, no random mechanics."><RewardEditor key={editingReward?.id ?? `new-${catalogKind}`} reward={editingReward} defaultKind={rewardsOnly ? catalogKind : 'standard'} outcomeGoals={outcomeGoals.data ?? []} inputGoals={inputGoals.data ?? []} areas={areas.data?.areas ?? []} currency={financials.data?.currency ?? 'USD'} close={() => setRewardEditorOpen(false)} save={async (reward) => { await rewardSaveMutation.mutateAsync(reward) }} saving={rewardSaveMutation.isPending} /></Modal>
  </div>
}

export function RewardsPage() {
  return <LevelingPage initialTab="rewards" rewardsOnly />
}

export function MilestoneRewardsPage() {
  return <LevelingPage initialTab="rewards" rewardsOnly catalogKind="milestone" />
}

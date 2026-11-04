import { ChevronDown, ChevronRight, Pencil, Plus, SquareCheckBig, Trash2 } from 'lucide-react'
import { useState } from 'react'
import type { EntityRecord, IdentityEvidenceRule } from '@shared/contracts'
import { identityEvidenceLogsInWindow, identityRepCount } from '@shared/identity-evidence'
import { useEntities, useWorkspaceRecords } from '../hooks'
import { Empty, StatusBadge } from './ui'

type SourceKind = 'metric' | 'floor'
const relationProperty: Record<SourceKind, string> = {
  metric: 'metricIds', floor: 'floorIds'
}
function ids(record: EntityRecord, property: string): string[] {
  return Array.isArray(record[property]) ? record[property].map(String) : []
}

export function IdentityEvidenceCard({ identity, compact = false, onEdit, onArchive, onChange }: { identity: EntityRecord; compact?: boolean; onEdit?: () => void; onArchive?: () => void; onChange?: (changes: Partial<EntityRecord>) => void }) {
  const identities = useWorkspaceRecords('db_identity_votes')
  const metrics = useWorkspaceRecords('db_metrics')
  const floors = useWorkspaceRecords('db_floors')
  const logs = useEntities('identityVoteLogs')
  const [expanded, setExpanded] = useState(!compact)
  const [sourceSearches, setSourceSearches] = useState<Record<string, string>>({})
  const automaticReps = identityEvidenceLogsInWindow(logs.records, identity).length
  const reps = identityRepCount(logs.records, identity)
  const adoptionThreshold = Math.max(1, Number(identity.adoptionThreshold ?? 100))
  const adoptionProgress = Math.min(100, reps / adoptionThreshold * 100)
  const connected = ids(identity, 'metricIds').length + ids(identity, 'floorIds').length
  const save = async (changes: Partial<EntityRecord>): Promise<void> => {
    if (onChange) {
      onChange(changes)
      return
    }
    await identities.save({ ...identity, ...changes })
  }
  const commitAssignment = async (changes: Partial<EntityRecord>): Promise<void> => {
    onChange?.(changes)
    await identities.save({ ...identity, ...changes })
  }
  const evidenceRules = identity.evidenceRules && typeof identity.evidenceRules === 'object' && !Array.isArray(identity.evidenceRules)
    ? identity.evidenceRules as Record<string, IdentityEvidenceRule>
    : {}
  const defaultMetricRule = (source: EntityRecord): IdentityEvidenceRule => /hours? worked|focused work|deep work/i.test(`${String(source.id)} ${String(source.title ?? '')}`)
    ? { mode: 'threshold', threshold: 50, dailyCap: 6, thresholdUnit: 'minutes' }
    : { mode: 'once_daily', threshold: 1, dailyCap: 1, thresholdUnit: 'source' }
  const metricRule = (source: EntityRecord): IdentityEvidenceRule => evidenceRules[`metric:${source.id}`] ?? defaultMetricRule(source)
  const updateMetricRule = (source: EntityRecord, changes: Partial<IdentityEvidenceRule>): void => {
    void save({ evidenceRules: { ...evidenceRules, [`metric:${source.id}`]: { ...metricRule(source), ...changes } } })
  }
  async function toggle(kind: SourceKind, source: EntityRecord): Promise<void> {
    const property = relationProperty[kind]
    const selected = new Set(ids(identity, property))
    const wasSelected = selected.has(source.id)
    if (wasSelected) selected.delete(source.id)
    else selected.add(source.id)
    const nextRules = { ...evidenceRules }
    const ruleKey = `${kind}:${source.id}`
    if (wasSelected) delete nextRules[ruleKey]
    else if (kind === 'metric') nextRules[ruleKey] = defaultMetricRule(source)
    await commitAssignment({ [property]: [...selected], evidenceRules: nextRules })
  }
  function sourceSection(kind: SourceKind, label: string, records: EntityRecord[]) {
    const property = relationProperty[kind]
    const selected = new Set(ids(identity, property))
    const connected = records.filter((source) => selected.has(source.id))
    const search = sourceSearches[kind] ?? ''
    const available = records.filter((source) => !selected.has(source.id) && String(source.title ?? '').toLowerCase().includes(search.toLowerCase()))
    return <section className="input-source-section"><header><div><strong>{label}</strong><span>{selected.size} assigned</span></div>{records.length > selected.size && <details className="input-source-connect-menu"><summary><Plus size={12} /> Assign <b>{records.length - selected.size}</b></summary><div className="input-source-connect-panel"><input aria-label={`Search ${label}`} placeholder={`Search ${label.toLowerCase()}...`} value={search} onChange={(event) => setSourceSearches((current) => ({ ...current, [kind]: event.target.value }))} /><div>{available.slice(0, 40).map((source) => <button type="button" key={source.id} onClick={() => void toggle(kind, source)}><Plus size={11} /><span>{String(source.title ?? source.id)}</span><small>{String(source.status ?? source.unit ?? 'Available')}</small></button>)}{!available.length && <span className="input-source-connect-empty">No matching records.</span>}</div></div></details>}</header><div className="input-source-card-grid identity-source-grid">{connected.map((source) => {
      const active = selected.has(source.id)
      const rule = kind === 'metric' ? metricRule(source) : undefined
      const activeCopy = rule?.mode === 'threshold'
        ? `One rep every ${rule.threshold} ${rule.thresholdUnit === 'minutes' ? 'focused minutes' : String(source.unit ?? 'units')} · max ${rule.dailyCap}/day`
        : 'Completion automatically earns one identity rep'
      return <article className={active ? 'connected' : ''} key={source.id}><button type="button" className="input-source-card-select" title={active ? `Unassign ${String(source.title)}` : `Assign ${String(source.title)}`} aria-label={active ? `Unassign ${String(source.title)}` : `Assign ${String(source.title)}`} onClick={() => void toggle(kind, source)}>{active ? <SquareCheckBig size={14} /> : <Plus size={14} />}</button><div className="input-source-card-copy"><strong>{String(source.title)}</strong><span>{active ? activeCopy : String(source.status ?? source.unit ?? 'Available')}</span></div>{active && <button type="button" className="identity-source-unassign" onClick={() => void toggle(kind, source)}><Trash2 size={10} /> Unassign</button>}{active && kind === 'metric' && rule
        ? <div className="identity-evidence-rule identity-evidence-rule-editor"><select aria-label={`Repetition rule for ${String(source.title)}`} value={rule.mode} onChange={(event) => updateMetricRule(source, event.target.value === 'threshold' ? { mode: 'threshold', threshold: rule.threshold || 50, dailyCap: Math.max(1, rule.dailyCap || 6), thresholdUnit: defaultMetricRule(source).thresholdUnit } : { mode: 'once_daily', threshold: 1, dailyCap: 1, thresholdUnit: 'source' })}><option value="once_daily">Once per day</option><option value="threshold">Repeated threshold</option></select>{rule.mode === 'threshold' && <><span>Every</span><input aria-label={`Threshold for ${String(source.title)}`} type="number" min="1" step="1" value={rule.threshold} onChange={(event) => updateMetricRule(source, { threshold: Math.max(1, Number(event.target.value) || 1) })} /><span>{rule.thresholdUnit === 'minutes' ? 'focused min' : String(source.unit ?? 'units')} · max</span><input aria-label={`Daily repetition cap for ${String(source.title)}`} type="number" min="1" max="50" step="1" value={rule.dailyCap} onChange={(event) => updateMetricRule(source, { dailyCap: Math.max(1, Math.min(50, Number(event.target.value) || 1)) })} /><span>/ day</span></>}</div>
        : active && <div className="identity-evidence-rule"><SquareCheckBig size={11} /> Automatic evidence connected</div>}</article>
    })}</div></section>
  }
  return <article className="input-goal-card identity-evidence-card"><header className="input-goal-card-header identity-evidence-header"><button className="input-goal-expand" onClick={() => setExpanded((value) => !value)}>{expanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button><div><input value={String(identity.title)} onChange={(event) => void save({ title: event.target.value })} /><span>{connected} automatic evidence sources</span></div><div className="identity-card-reps"><div><input aria-label={`Current evidence reps for ${String(identity.title)}`} title={`${automaticReps} automatic reps. Edit this total only to correct mistakes.`} type="number" min="0" step="1" value={reps} onChange={(event) => void commitAssignment({ repCorrection: Math.max(0, Math.floor(Number(event.target.value) || 0)) - automaticReps })} /><i>/</i><input aria-label={`Evidence target for ${String(identity.title)}`} title="Evidence required for adoption" type="number" min="1" step="1" value={adoptionThreshold} onChange={(event) => void save({ adoptionThreshold: Math.max(1, Number(event.target.value) || 1) })} /></div><span>{reps >= adoptionThreshold ? 'ADOPTED' : `${adoptionThreshold - reps} TO ADOPTION`}</span></div><StatusBadge>{String(identity.category ?? 'custom')}</StatusBadge>{(onEdit || onArchive) && <div className="input-goal-item-actions">{onEdit && <button className="input-goal-edit" title="Open full editor" aria-label={`Edit ${String(identity.title)}`} onClick={onEdit}><Pencil size={13} /><span>Edit</span></button>}{onArchive && <button className="input-goal-delete" title="Archive identity" aria-label={`Archive ${String(identity.title)}`} onClick={onArchive}><Trash2 size={13} /></button>}</div>}</header><div className="input-goal-progress identity-adoption-progress"><div style={{ width: `${adoptionProgress}%` }} /></div>{expanded && <div className="input-goal-source-canvas"><div className="identity-evidence-explainer"><strong>Connect the evidence that proves this identity.</strong><span>Metric logs and confirmed floor promotions add repetitions automatically. Reps continue stacking after adoption.</span></div>{sourceSection('metric', 'Metrics and KPIs', metrics.records)}{sourceSection('floor', 'Floor promotions', floors.records)}</div>}</article>
}

export function IdentityEvidenceDatabase({ records, edit, archive }: { records: EntityRecord[]; edit?: (record: EntityRecord) => void; archive: (id: string) => Promise<unknown> }) {
  return <div className="input-goal-database-grid identity-evidence-database">{records.map((identity) => <IdentityEvidenceCard compact key={identity.id} identity={identity} onEdit={edit ? () => edit(identity) : undefined} onArchive={() => void archive(identity.id)} />)}{!records.length && <Empty>Create an identity, then assign the actions that prove it.</Empty>}</div>
}

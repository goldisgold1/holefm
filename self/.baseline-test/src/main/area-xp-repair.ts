import type { EntityRecord, RewardEvent } from '../shared/contracts.js'

export const AREA_XP_REPAIR_KEY = 'area_xp_attribution_repair_v2'

export type AreaXpRepair = {
  version: 2
  completedAt: string
  overrides: Record<string, { areaWeights: Record<string, number>; metricIds: string[]; evidenceIds: string[] }>
  unresolvedEventIds: string[]
}

/** Reclassify only legacy Work-fallback rewards with unambiguous saved proof.
 * This sidecar never edits reward amounts, dates, IDs, or the original ledger.
 * Missing/ambiguous history stays unchanged instead of manufacturing attribution.
 */
export function buildAreaXpRepair(input: {
  events: RewardEvent[]
  observations: EntityRecord[]
  audits: EntityRecord[]
  poolMetricIds: { daily_kpi: Set<string>; weekly_kpi: Set<string> }
  resolveMetricArea: (metricId: string) => string
  completedAt: string
}): AreaXpRepair {
  const result: AreaXpRepair = { version: 2, completedAt: input.completedAt, overrides: {}, unresolvedEventIds: [] }
  const observations = new Map(input.observations.map((row) => [row.id, row]))
  const evidence = input.audits.flatMap((audit) => {
    const detail = audit.detail as { entity?: string; id?: string } | undefined
    if (audit.type !== 'entity_upsert' || detail?.entity !== 'observations' || !detail.id) return []
    const observation = observations.get(detail.id)
    const at = Date.parse(String(audit.createdAt ?? ''))
    return observation && Number.isFinite(at) ? [{ id: audit.id, observation, at }] : []
  }).sort((a, b) => a.at - b.at)
  const priorEventAt = new Map<string, number>()
  const events = [...input.events].sort((a, b) => a.occurredAt.localeCompare(b.occurredAt) || a.id.localeCompare(b.id))
  let cursor = 0
  for (const event of events) {
    if (event.source !== 'daily_kpi' && event.source !== 'weekly_kpi') continue
    const at = Date.parse(event.occurredAt)
    const after = Math.max(at - 2000, priorEventAt.get(event.sourceId) ?? -Infinity)
    priorEventAt.set(event.sourceId, at)
    if (!Number.isFinite(at) || event.xp === 0 || event.metadata?.areaAttributionVersion === 2) continue
    const weights = event.metadata?.areaWeights as Record<string, number> | undefined
    if (weights && Object.entries(weights).some(([id, weight]) => id !== 'area_work' && Number(weight) > 0)) continue
    while (cursor < evidence.length && evidence[cursor]!.at < at - 2000) cursor++
    const candidates = []
    for (let index = cursor; index < evidence.length && evidence[index]!.at <= at; index++) {
      const candidate = evidence[index]!
      if (candidate.at <= after || candidate.observation.date !== event.date) continue
      const metricId = String(candidate.observation.metricId ?? '')
      if (input.poolMetricIds[event.source].has(metricId)) candidates.push({ ...candidate, metricId })
    }
    const areaIds = [...new Set(candidates.map((row) => input.resolveMetricArea(row.metricId)))]
    if (areaIds.length !== 1) {
      result.unresolvedEventIds.push(event.id)
      continue
    }
    if (areaIds[0] === 'area_work') continue
    result.overrides[event.id] = {
      areaWeights: { [areaIds[0]!]: 1 },
      metricIds: [...new Set(candidates.map((row) => row.metricId))],
      evidenceIds: candidates.map((row) => row.id)
    }
  }
  return result
}

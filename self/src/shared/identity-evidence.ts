import type { EntityRecord } from './contracts.js'
import { dateValueKey, localDateKey } from './dates.js'

export function identityEvidenceLogsInWindow(
  logs: EntityRecord[],
  identity: EntityRecord,
  throughDate = localDateKey()
): EntityRecord[] {
  const identityId = String(identity.id ?? '')
  const trackFrom = dateValueKey(identity.trackFrom)
  const trackUntil = dateValueKey(identity.trackUntil)
  const through = dateValueKey(throughDate) ?? localDateKey()

  return logs.filter((log) => {
    if (log.completed !== true || String(log.definitionId) !== identityId) return false
    const evidenceDate = dateValueKey(log.date)
    return Boolean(
      evidenceDate
      && evidenceDate <= through
      && (!trackFrom || evidenceDate >= trackFrom)
      && (!trackUntil || evidenceDate <= trackUntil)
    )
  })
}

export function identityRepCount(logs: EntityRecord[], identity: EntityRecord, throughDate = localDateKey()): number {
  const automaticReps = identityEvidenceLogsInWindow(logs, identity, throughDate).length
  const configuredCorrection = Number(identity.repCorrection ?? 0)
  const correction = Number.isFinite(configuredCorrection) ? Math.trunc(configuredCorrection) : 0
  return Math.max(0, automaticReps + correction)
}

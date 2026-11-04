import type { EntityRecord } from './contracts.js'

// Retain the original field so existing Company clients can read the order too.
export function planningOrder(record: EntityRecord | undefined, group: string): number | undefined {
  const value = Number((record?.companyOrderByGroup as Record<string, unknown> | undefined)?.[group])
  return Number.isFinite(value) && value > 0 ? value : undefined
}

export function orderedPlanningRecords<T extends EntityRecord>(records: T[], group: string): T[] {
  return records.map((record, index) => ({ record, index })).sort((left, right) =>
    (planningOrder(left.record, group) ?? Number.MAX_SAFE_INTEGER)
      - (planningOrder(right.record, group) ?? Number.MAX_SAFE_INTEGER) || left.index - right.index
  ).map(({ record }) => record)
}

// A filtered view may omit a teammate's or completed items. Keep their slots.
export function mergePlanningOrder(existing: string[], requested: string[]): string[] {
  const moved = new Set(requested)
  let index = 0
  const result = existing.map((id) => moved.has(id) ? requested[index++]! : id)
  return [...result, ...requested.slice(index)]
}

export function moveBefore(ids: string[], dragged: string, target?: string): string[] {
  const result = ids.filter((id) => id !== dragged)
  const index = target ? result.indexOf(target) : -1
  result.splice(index < 0 ? result.length : index, 0, dragged)
  return result
}

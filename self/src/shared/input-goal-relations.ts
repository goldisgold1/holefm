import type { EntityRecord } from './contracts.js'

export function connectedInputGoalRecords(
  input: EntityRecord,
  property: string,
  records: EntityRecord[]
): EntityRecord[] {
  const relatedIds = new Set(Array.isArray(input[property]) ? input[property].map(String) : [])
  return records.filter((record) => relatedIds.has(record.id))
}

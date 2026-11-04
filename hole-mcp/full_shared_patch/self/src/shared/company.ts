import type { EntityRecord } from './contracts.js'

export const COMPANY_DATABASE_IDS = ['db_goals', 'db_input_goals', 'db_metrics', 'db_projects', 'db_tasks', 'db_war_notes'] as const
export type CompanyDatabaseId = typeof COMPANY_DATABASE_IDS[number]
export type CompanyEventKind = 'record' | 'unshare' | 'archive' | 'observation' | 'observation_delete'
export type CompanyEvent = {
  id: string
  originDeviceId: string
  sequence: number
  kind: CompanyEventKind
  databaseId: string
  recordId: string
  baseEventId: string | null
  resolvedHeadIds?: string[]
  record: EntityRecord | null
  createdAt: string
}
export type CompanyConflict = { id: string; databaseId: string; recordId: string; local: EntityRecord | null; incoming: CompanyEvent; createdAt: string }

export function isCompanyRecord(record: EntityRecord | undefined): boolean {
  return record?.companyScope === 'company'
}

export function companyAssignees(record: EntityRecord, project?: EntityRecord): string[] {
  const source = record.assigneeMode === 'inherit' && project ? project.assigneeDeviceIds : record.assigneeDeviceIds
  return Array.isArray(source) ? [...new Set(source.filter((id): id is string => typeof id === 'string' && Boolean(id)))] : []
}

export function companyViewRecords<T extends EntityRecord>(records: T[], view: 'mine' | 'company' | 'all',
  localDeviceId?: string, projects: EntityRecord[] = []): T[] {
  if (view === 'all') return records
  if (view === 'company') return records.filter(isCompanyRecord)
  const projectById = new Map(projects.map((project) => [project.id, project]))
  return records.filter((record) => !isCompanyRecord(record) || Boolean(localDeviceId &&
    companyAssignees(record, projectById.get(String(record.projectId ?? ''))).includes(localDeviceId)))
}

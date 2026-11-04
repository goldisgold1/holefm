import type { EntityRecord } from '@shared/contracts'
import { companyAssignees } from '@shared/company'

export type CompanyMemberName = { deviceId: string; deviceName: string }

export function assigneeNames(record: EntityRecord, project: EntityRecord | undefined,
  members: CompanyMemberName[] | undefined, localDeviceId: string | undefined): string {
  if (record.companyScope !== 'company') return 'You'
  const ids = companyAssignees(record, project)
  if (!ids.length) return 'Unassigned'
  return ids.map((id) => members?.find((member) => member.deviceId === id)?.deviceName
    ?? (id === localDeviceId ? 'You' : `Member ${id.slice(0, 8)}`)).join(', ')
}

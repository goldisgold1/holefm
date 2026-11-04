import { useMemo } from 'react'
import { useQueries } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, Archive, BatteryCharging, Calendar, Check, Circle, Clock, Database, Flame, Gauge, Layers3,
  Notebook, Pencil, Shield, Tag, Target, Utensils, Vote, type LucideIcon
} from 'lucide-react'
import type { EntityRecord, PropertyDefinition, WorkspaceDatabase } from '@shared/contracts'
import { formatDate, formatDuration, isEmptyValue, isNumericProperty, valueTone } from './database-format'

const ICONS: Record<string, LucideIcon> = {
  activity: Activity, alert: AlertTriangle, battery: BatteryCharging, calendar: Calendar, circle: Circle, clock: Clock,
  flame: Flame, gauge: Gauge, layers: Layers3, notebook: Notebook, shield: Shield, tag: Tag, target: Target,
  utensils: Utensils, vote: Vote, database: Database
}
const ICON_BY_DATABASE: Record<string, LucideIcon> = { db_goals: Target, db_input_goals: Target, db_tasks: Check, db_projects: Layers3 }

export function DatabaseIcon({ database, size = 16 }: { database: WorkspaceDatabase; size?: number }) {
  const icon = database.icon?.trim() ?? ''
  const Icon = ICON_BY_DATABASE[database.id] ?? ICONS[icon.toLowerCase()]
  // Emoji icons render as text; anything unknown falls back to the database glyph.
  const emoji = !Icon && icon && !/^[a-z-]+$/i.test(icon) ? icon : ''
  const Glyph = Icon ?? Database
  return <span className="dbx-icon" aria-hidden="true">{emoji || <Glyph size={size} />}</span>
}

export function CellValue({ property, value, relationNames }: { property: PropertyDefinition; value: unknown; relationNames: Map<string, string> }) {
  if (isEmptyValue(value)) return <span className="dbx-none">—</span>
  const list = Array.isArray(value) ? value : [value]
  switch (property.type) {
    case 'status':
    case 'select':
      return <span className={`h-badge${valueTone(String(value))}`}>{String(value)}</span>
    case 'multi_select':
    case 'tags':
      return <span className="dbx-chips">{list.slice(0, 3).map((item) => <span className="h-badge" key={String(item)}>{String(item)}</span>)}{list.length > 3 && <span className="dbx-more">+{list.length - 3}</span>}</span>
    case 'boolean':
      return value === true || value === 'true' ? <Check size={15} className="dbx-check" aria-label="Yes" /> : <span className="dbx-none">—</span>
    case 'date':
      return <span>{formatDate(value)}</span>
    case 'date_range': {
      const range = value as { start?: unknown; end?: unknown }
      return <span>{range.start ? formatDate(range.start) : '—'} → {range.end ? formatDate(range.end) : '—'}</span>
    }
    case 'duration':
      return <span>{formatDuration(value)}</span>
    case 'currency':
      return <span>{Number(value).toLocaleString(undefined, { style: 'currency', currency: String(property.config.currency ?? 'USD'), maximumFractionDigits: 2 })}</span>
    case 'progress': {
      const percent = Math.max(0, Math.min(100, Number(value) <= 1 && Number(value) > 0 && property.config.scale !== 100 ? Number(value) * 100 : Number(value)))
      return <span className="dbx-progress"><i><b style={{ width: `${percent}%` }} /></i>{Math.round(percent)}%</span>
    }
    case 'number':
      return <span>{Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })}</span>
    case 'url': {
      let host = String(value)
      try { host = new URL(String(value)).host } catch { /* show as typed */ }
      return <a className="dbx-link" href={String(value)} target="_blank" rel="noreferrer noopener" onClick={(event) => event.stopPropagation()}>{host}</a>
    }
    case 'relation':
    case 'metric_reference':
      return <span className="dbx-chips">{list.slice(0, 2).map((item) => <span className="dbx-relation" key={String(item)}>{relationNames.get(String(item)) ?? String(item)}</span>)}{list.length > 2 && <span className="dbx-more">+{list.length - 2}</span>}</span>
    default:
      if (typeof value === 'object') return <span className="dbx-muted">{Array.isArray(value) ? list.map(String).join(', ') : '…'}</span>
      return <span className={property.type === 'rich_text' || property.type === 'text' ? 'dbx-muted' : ''}>{String(value)}</span>
  }
}

/** Names for every record a relation column points at, read from the shared records cache. */
function useRelationNames(properties: PropertyDefinition[]): Map<string, string> {
  const databaseIds = useMemo(() => [...new Set(properties
    .filter((property) => (property.type === 'relation' || property.type === 'metric_reference') && property.relationDatabaseId)
    .map((property) => property.relationDatabaseId!))], [properties])
  const queries = useQueries({
    queries: databaseIds.map((id) => ({ queryKey: ['workspace-records', id], queryFn: () => window.transcendence.workspace.listRecords(id), staleTime: 30_000 }))
  })
  return useMemo(() => {
    const names = new Map<string, string>()
    for (const query of queries) for (const record of query.data ?? []) names.set(record.id, String(record.title ?? record.name ?? record.id))
    return names
  }, [queries])
}

export function DatabaseTable({ properties, records, scopeCapable, assigned, onOpen, onArchive, emptyText }: {
  properties: PropertyDefinition[]
  records: EntityRecord[]
  scopeCapable: boolean
  assigned: (record: EntityRecord) => string
  onOpen: (record: EntityRecord) => void
  onArchive: (record: EntityRecord) => void
  emptyText: string
}) {
  const relationNames = useRelationNames(properties)
  const titleProperty = properties.find((property) => property.id === 'title' || property.type === 'title')
  const columns = properties.filter((property) => property !== titleProperty)
  return (
    <div className="dbx-table-wrap">
      <table className="dbx-table">
        <thead>
          <tr>
            <th className="dbx-title-col">{titleProperty?.name ?? 'Name'}</th>
            {columns.map((property) => <th key={property.id} className={isNumericProperty(property) ? 'is-num' : ''}>{property.name}</th>)}
            {scopeCapable && <th>Assigned</th>}
            <th className="dbx-actions-col" aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {records.map((record) => {
            const title = String(record.title ?? record.name ?? 'Untitled')
            return (
              <tr key={record.id} onClick={() => onOpen(record)}>
                <td className="dbx-title-col">
                  <div className="dbx-title">
                    <strong title={title}>{title}</strong>
                    {record.companyScope === 'company' && <span className="h-badge is-caps">Company</span>}
                  </div>
                </td>
                {columns.map((property) => (
                  <td key={property.id} className={isNumericProperty(property) ? 'is-num' : ''}>
                    <div className="dbx-cell"><CellValue property={property} value={record[property.id]} relationNames={relationNames} /></div>
                  </td>
                ))}
                {scopeCapable && <td><div className="dbx-cell dbx-muted">{record.companyScope === 'company' ? assigned(record) || '—' : 'You'}</div></td>}
                <td className="dbx-actions-col">
                  <div className="dbx-actions">
                    <button type="button" className="h-btn is-ghost is-sm is-icon" aria-label={`Edit ${title}`} title="Edit" onClick={(event) => { event.stopPropagation(); onOpen(record) }}><Pencil /></button>
                    <button type="button" className="h-btn is-ghost is-sm is-icon" aria-label={`Archive ${title}`} title="Archive" onClick={(event) => { event.stopPropagation(); onArchive(record) }}><Archive /></button>
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {!records.length && <div className="dbx-empty">{emptyText}</div>}
    </div>
  )
}

import type { AppDatabase } from './database.js'
import type { EntityRecord, NotionDataSource, NotionSyncReview } from '../shared/contracts.js'

const NOTION_VERSION = '2026-03-11'
const API = 'https://api.notion.com/v1'

type NotionObject = Record<string, unknown> & { id: string; object?: string; last_edited_time?: string }

async function request(token: string, path: string, init?: RequestInit): Promise<Record<string, unknown>> {
  const response = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      'Notion-Version': NOTION_VERSION,
      'Content-Type': 'application/json',
      ...(init?.headers ?? {})
    }
  })
  const body = await response.json() as Record<string, unknown>
  if (!response.ok) throw new Error(String(body.message ?? `Notion request failed (${response.status}).`))
  return body
}

async function updatePage(token: string, pageId: string, properties: Record<string, unknown>): Promise<Record<string, unknown>> {
  await request(token, `/pages/${pageId}`, { method: 'PATCH', body: JSON.stringify({ in_trash: false }) })
  return request(token, `/pages/${pageId}`, { method: 'PATCH', body: JSON.stringify({ properties }) })
}

function richText(value: string): Array<Record<string, unknown>> {
  return [{ type: 'text', text: { content: value.slice(0, 2000) } }]
}

function titleFromPage(page: NotionObject): string {
  const properties = page.properties as Record<string, Record<string, unknown>> | undefined
  const title = Object.values(properties ?? {}).find((property) => property.type === 'title')
  const values = title?.title as Array<{ plain_text?: string }> | undefined
  return values?.map((value) => value.plain_text ?? '').join('') || 'Untitled'
}

function statusFromPage(page: NotionObject): string | undefined {
  const properties = page.properties as Record<string, Record<string, unknown>> | undefined
  const entries = Object.entries(properties ?? {})
  const status = entries.find(([, property]) => property.type === 'status')?.[1]
    ?? entries.find(([name, property]) => property.type === 'select' && name.toLowerCase().includes('status'))?.[1]
  const value = status?.status as { name?: string } | undefined ?? status?.select as { name?: string } | undefined
  return value?.name
}

function dateFromPage(page: NotionObject): string | undefined {
  const properties = page.properties as Record<string, Record<string, unknown>> | undefined
  const property = Object.values(properties ?? {}).find((item) => item.type === 'date')
  return (property?.date as { start?: string } | undefined)?.start
}

function pageProperties(record: EntityRecord, schema: Record<string, Record<string, unknown>>, statusMap: Record<string, string> = {}): Record<string, unknown> {
  const result: Record<string, unknown> = {}
  const entries = Object.entries(schema)
  const titleName = entries.find(([, property]) => property.type === 'title')?.[0]
  const statusEntry = entries.find(([, property]) => property.type === 'status')
    ?? entries.find(([name, property]) => property.type === 'select' && name.toLowerCase().includes('status'))
  const dateName = entries.find(([name, property]) => property.type === 'date' && ['date', 'scheduled', 'calendar', 'when'].some((term) => name.toLowerCase().includes(term)))?.[0]
    ?? entries.find(([, property]) => property.type === 'date')?.[0]
  for (const [name, property] of Object.entries(schema)) {
    if (name === titleName) result[name] = { title: richText(String(record.title ?? 'Untitled')) }
    const mappedStatus = statusMap[String(record.status ?? '')] ?? record.status
    if (name === statusEntry?.[0] && property.type === 'status' && mappedStatus) result[name] = { status: { name: String(mappedStatus) } }
    if (name === statusEntry?.[0] && property.type === 'select' && mappedStatus) result[name] = { select: { name: String(mappedStatus) } }
    if (name === dateName) result[name] = record.scheduledStart
      ? { date: { start: String(record.scheduledStart), end: record.scheduledEnd ? String(record.scheduledEnd) : null } }
      : { date: null }
    if (property.type === 'checkbox' && name.toLowerCase().includes('key')) result[name] = { checkbox: Boolean(record.keyAction) }
    if (property.type === 'number' && name.toLowerCase().includes('estimate')) result[name] = { number: Number(record.estimateMinutes ?? 0) }
  }
  return result
}

export class NotionIntegration {
  constructor(private readonly database: AppDatabase, private readonly token: string) {}

  async status(): Promise<{ connected: boolean; workspace?: string }> {
    const result = await request(this.token, '/users/me')
    return { connected: true, workspace: String((result.bot as Record<string, unknown> | undefined)?.workspace_name ?? result.name ?? 'Notion workspace') }
  }

  async discover(): Promise<NotionDataSource[]> {
    const result = await request(this.token, '/search', { method: 'POST', body: JSON.stringify({ filter: { property: 'object', value: 'data_source' }, page_size: 100 }) })
    return ((result.results ?? []) as NotionObject[]).map((source) => ({
      id: source.id,
      title: String((source.title as Array<{ plain_text?: string }> | undefined)?.map((part) => part.plain_text ?? '').join('') || 'Untitled data source'),
      url: String(source.url ?? '')
    }))
  }

  private async schema(dataSourceId: string): Promise<Record<string, Record<string, unknown>>> {
    const result = await request(this.token, `/data_sources/${dataSourceId}`)
    return result.properties as Record<string, Record<string, unknown>>
  }

  async push(databaseId: string, dataSourceId: string): Promise<{ pushed: number }> {
    const schema = await this.schema(dataSourceId)
    const records = this.database.listWorkspaceRecords(databaseId)
    let pushed = 0
    for (const record of records) {
      const mappingId = `notion:${databaseId}:${record.id}`
      const mapping = this.database.get('syncMappings', mappingId)
      const properties = pageProperties(record, schema)
      const page = mapping?.remoteId
        ? await updatePage(this.token, String(mapping.remoteId), properties)
        : await request(this.token, '/pages', { method: 'POST', body: JSON.stringify({ parent: { type: 'data_source_id', data_source_id: dataSourceId }, properties }) })
      this.database.upsert('syncMappings', {
        id: mappingId, provider: 'notion', databaseId, recordId: record.id, dataSourceId,
        remoteId: page.id, remoteEditedAt: page.last_edited_time, lastPushedAt: new Date().toISOString()
      })
      pushed += 1
    }
    return { pushed }
  }

  async review(databaseId: string, dataSourceId: string): Promise<NotionSyncReview[]> {
    const result = await request(this.token, `/data_sources/${dataSourceId}/query`, { method: 'POST', body: JSON.stringify({ page_size: 100 }) })
    const reviews: NotionSyncReview[] = []
    for (const page of (result.results ?? []) as NotionObject[]) {
      const mapping = this.database.list('syncMappings').find((item) => item.provider === 'notion' && item.databaseId === databaseId && item.remoteId === page.id)
      const local = mapping ? this.database.listWorkspaceRecords(databaseId).find((item) => item.id === mapping.recordId) : undefined
      const incoming: EntityRecord = {
        id: String(local?.id ?? `notion_${page.id.replaceAll('-', '')}`),
        title: titleFromPage(page),
        status: statusFromPage(page) ?? local?.status ?? 'Backlog',
        scheduledStart: dateFromPage(page) ?? local?.scheduledStart
      }
      if (!local || JSON.stringify({ title: local.title, status: local.status, scheduledStart: local.scheduledStart }) !== JSON.stringify({ title: incoming.title, status: incoming.status, scheduledStart: incoming.scheduledStart })) {
        const review = { id: `notion-review:${databaseId}:${page.id}`, databaseId, dataSourceId, remoteId: page.id, localId: local?.id, incoming, local, remoteEditedAt: page.last_edited_time }
        this.database.upsert('syncConflicts', review)
        reviews.push(review)
      }
    }
    return reviews
  }

  apply(reviewId: string): EntityRecord {
    const review = this.database.get('syncConflicts', reviewId)
    if (!review) throw new Error('Notion review item not found.')
    const incoming = review.incoming as EntityRecord
    const saved = this.database.saveWorkspaceRecord(String(review.databaseId), incoming)
    this.database.upsert('syncMappings', {
      id: `notion:${String(review.databaseId)}:${saved.id}`, provider: 'notion', databaseId: review.databaseId,
      recordId: saved.id, dataSourceId: review.dataSourceId, remoteId: review.remoteId, remoteEditedAt: review.remoteEditedAt,
      lastPulledAt: new Date().toISOString()
    })
    this.database.remove('syncConflicts', reviewId)
    return saved
  }
}

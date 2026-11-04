import * as Tabs from '@radix-ui/react-tabs'
import { useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowUp, Calculator, Copy, Download, Eye, EyeOff, Plus, RotateCcw, Trash2, Upload } from 'lucide-react'
import type { AppEntity, EntityRecord, PresetPack } from '@shared/contracts'
import { presetPackSchema } from '@shared/contracts'
import { useEntities, usePreset } from '../hooks'
import { Button, Card, Empty, ErrorNotice, Modal, PageHeader, StatusBadge, TextArea } from '../components/ui'

const groups: Array<{ entity: AppEntity; label: string }> = [
  { entity: 'domains', label: 'Domains' },
  { entity: 'metrics', label: 'Metrics' },
  { entity: 'floors', label: 'Floors' },
  { entity: 'levels', label: 'Levels' },
  { entity: 'identityVotes', label: 'Identity Votes' },
  { entity: 'standards', label: 'Standards' },
  { entity: 'protocols', label: 'Protocols' },
  { entity: 'rules', label: 'Rules' },
  { entity: 'browserRules', label: 'Browser' },
  { entity: 'dashboardWidgets', label: 'Dashboard' }
]

const templates: Partial<Record<AppEntity, EntityRecord>> = {
  domains: { id: '', name: 'New domain', sortOrder: 99, active: true },
  metrics: {
    id: '',
    domainId: 'custom',
    name: 'New metric',
    unit: 'count',
    valueType: 'number',
    direction: 'higher_better',
    aggregation: 'sum',
    inputFrequency: 'daily',
    requiredForDayClose: false,
    active: true
  },
  floors: {
    id: '',
    metricId: '',
    name: 'New floor',
    currentFloorMethod: 'percentile',
    percentile: 25,
    sampleWindowDays: 14,
    desiredFloor: 1,
    complianceOperator: '>=',
    ceilingMethod: 'percentile',
    ceilingPercentile: 90,
    flipRule: 'days_out_of_window',
    flipConsecutiveDays: 7,
    flipDaysRequired: 12,
    flipWindowDays: 14,
    minimumCoverage: 0.8,
    active: true
  },
  levels: { id: '', levelNumber: 1, title: 'New level', requiredXp: 100, xpRequirementMultiplier: 1.45, rewardMultiplier: 1, promotionCoins: 0, promotionGems: 0, requiredConditions: [], unlocks: [], active: true },
  identityVotes: { id: '', domainId: 'discipline', title: 'New identity vote', category: 'custom', required: false, weight: 1, recoveryMethodIds: [], active: true },
  standards: { id: '', domainId: 'custom', title: 'New standard', minimumBehavior: '', breachCondition: '', breachPenalty: '', active: true },
  missionTemplates: { id: '', name: 'New mission', domainId: 'custom', difficulty: 'medium', description: '', successCondition: '', estimatedMinutes: 30, active: true },
  protocols: { id: '', name: 'New protocol', triggerTypes: [], steps: ['Name the evidence.'], terminalAction: 'Take the next action.', active: true },
  rules: {
    id: '',
    name: 'New rule',
    category: 'custom',
    condition: { kind: 'metric', metricId: '', aggregation: 'latest', windowDays: 1, operator: '>=', value: 1, missing: 'fail' },
    actionType: 'log',
    actionConfig: {},
    priority: 0,
    cooldownMinutes: 0,
    active: true
  },
  browserRules: { id: '', pattern: 'example.com', behavior: 'block', mode: 'attack', active: true },
  dashboardWidgets: { id: '', title: 'New widget', type: 'metric_card', config: {}, sortOrder: 99, active: true }
}

function EntityWorkbench({ entity }: { entity: AppEntity }) {
  const { records, save, remove } = useEntities(entity)
  const preset = usePreset()
  const [open, setOpen] = useState(false)
  const [json, setJson] = useState('')
  const [draft, setDraft] = useState<EntityRecord>()
  const [advanced, setAdvanced] = useState(false)
  const [error, setError] = useState<unknown>()

  function edit(record?: EntityRecord): void {
    const template = structuredClone(record ?? templates[entity] ?? { id: '', name: 'New record' })
    const firstDomainId = preset.data?.domains[0]?.id
    const firstMetricId = preset.data?.metrics[0]?.id
    if (!record && firstDomainId && ['metrics', 'identityVotes', 'standards', 'missionTemplates'].includes(entity)) {
      template.domainId = firstDomainId
    }
    if (!record && firstMetricId && entity === 'floors') template.metricId = firstMetricId
    if (!record && firstMetricId && entity === 'rules') {
      template.condition = { ...(template.condition as Record<string, unknown>), metricId: firstMetricId }
    }
    if (!template.id) template.id = `${entity}_${crypto.randomUUID()}`
    setDraft(template)
    setJson(JSON.stringify(template, null, 2))
    setAdvanced(false)
    setError(undefined)
    setOpen(true)
  }

  async function submit(): Promise<void> {
    try {
      const record = advanced ? JSON.parse(json) as EntityRecord : draft
      if (!record) throw new Error('No record is being edited.')
      if (!record.id) throw new Error('Every record requires an id.')
      await save(record)
      setOpen(false)
    } catch (cause) {
      setError(cause)
    }
  }

  return (
    <div className="workbench">
      <div className="workbench-toolbar">
        <span>{records.length} configured records</span>
        <Button onClick={() => edit()}>
          <Plus size={16} /> Add record
        </Button>
      </div>
      <div className="record-grid">
        {records.map((record) => (
          <Card key={record.id}>
            <div className="record-header">
              <div>
                <strong>{String(record.name ?? record.title ?? record.id)}</strong>
                <span>{record.id}</span>
              </div>
              <span className={`active-dot ${record.active === false ? 'off' : ''}`} />
            </div>
            <div className="definition-preview">{Object.entries(record).filter(([key, value]) => key !== 'id' && ['string', 'number', 'boolean'].includes(typeof value)).slice(0, 6).map(([key, value]) => <div key={key}><span>{key.replaceAll('_', ' ')}</span><strong>{String(value)}</strong></div>)}</div>
            <div className="record-actions">
              <Button variant="secondary" onClick={() => edit(record)}>
                Edit definition
              </Button>
              <Button variant="ghost" onClick={() => void remove(record.id)}>
                <Trash2 size={16} />
              </Button>
            </div>
          </Card>
        ))}
        {!records.length && <Empty>No records in this configuration group.</Empty>}
      </div>
      <Modal open={open} onOpenChange={setOpen} title={`Edit ${entity}`} description="Changes are persisted immediately after validation.">
        <div className="structured-editor-toggle"><Button variant={!advanced ? 'primary' : 'ghost'} onClick={() => setAdvanced(false)}>Form editor</Button><Button variant={advanced ? 'primary' : 'ghost'} onClick={() => setAdvanced(true)}>Advanced JSON</Button></div>
        {advanced ? <TextArea label="Record JSON" value={json} rows={22} onChange={(event) => setJson(event.target.value)} /> : draft && <div className="structured-definition-form">{Object.entries(draft).map(([key, value]) => <label className="field" key={key}><span>{key.replaceAll('_', ' ')}</span>{key === 'id' ? <input value={String(value)} disabled /> : typeof value === 'boolean' ? <input type="checkbox" checked={value} onChange={(event) => setDraft({ ...draft, [key]: event.target.checked })} /> : typeof value === 'number' ? <input type="number" step="any" value={value} onChange={(event) => setDraft({ ...draft, [key]: Number(event.target.value) })} /> : typeof value === 'object' ? <textarea rows={4} defaultValue={JSON.stringify(value, null, 2)} onBlur={(event) => { try { setDraft({ ...draft, [key]: JSON.parse(event.target.value) }) } catch { setError(new Error(`${key} must be valid JSON.`)) } }} /> : String(value).length > 100 ? <textarea rows={3} value={String(value)} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })} /> : <input value={String(value)} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })} />}</label>)}</div>}
        <ErrorNotice error={error} />
        <div className="dialog-actions">
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button onClick={() => void submit()}>Save record</Button>
        </div>
      </Modal>
    </div>
  )
}

function DashboardWidgetStudio() {
  const { records, save } = useEntities('dashboardWidgets')
  const ordered = [...records].sort((a, b) => Number(a.sortOrder ?? 0) - Number(b.sortOrder ?? 0))
  async function move(id: string, direction: -1 | 1): Promise<void> {
    const index = ordered.findIndex((record) => record.id === id)
    const target = ordered[index + direction]
    const current = ordered[index]
    if (!target || !current) return
    await save({ ...current, sortOrder: Number(target.sortOrder ?? index + direction) })
    await save({ ...target, sortOrder: Number(current.sortOrder ?? index) })
  }

  return <div className="widget-studio">
    <div className="notice">Dashboard controls live here. Reorder or hide widgets without placing configuration controls on the dashboard.</div>
    {ordered.map((record) => <Card key={record.id}>
      <div><strong>{String(record.title)}</strong><span>{String(record.type).replaceAll('_', ' ')}</span></div>
      <StatusBadge tone={record.active === false ? 'neutral' : 'good'}>{record.active === false ? 'hidden' : 'visible'}</StatusBadge>
      <Button variant="ghost" aria-label={`Move ${String(record.title)} up`} onClick={() => void move(record.id, -1)}><ArrowUp size={14} /></Button>
      <Button variant="ghost" aria-label={`Move ${String(record.title)} down`} onClick={() => void move(record.id, 1)}><ArrowDown size={14} /></Button>
      <Button variant="secondary" onClick={() => void save({ ...record, active: record.active === false })}>{record.active === false ? <Eye size={15} /> : <EyeOff size={15} />}{record.active === false ? 'Show' : 'Hide'}</Button>
    </Card>)}
  </div>
}

export function ConfigPage() {
  const preset = usePreset()
  const queryClient = useQueryClient()
  const [transferOpen, setTransferOpen] = useState(false)
  const [transferMode, setTransferMode] = useState<'import' | 'export'>('export')
  const [transferJson, setTransferJson] = useState('')
  const [error, setError] = useState<unknown>()
  const summary = useMemo(() => {
    const configured = preset.data as unknown as Record<string, unknown[]> | undefined
    return groups
      .map((group) => {
        const records = group.entity === 'missionTemplates' ? preset.data?.missions : configured?.[group.entity]
        return `${group.label}: ${records?.length ?? '-'}`
      })
      .join(' / ')
  }, [preset.data])

  async function openExport(): Promise<void> {
    const pack = await window.transcendence.presets.exportCurrent()
    setTransferMode('export')
    setTransferJson(JSON.stringify(pack, null, 2))
    setTransferOpen(true)
  }

  function openImport(): void {
    setTransferMode('import')
    setTransferJson('')
    setError(undefined)
    setTransferOpen(true)
  }

  async function importPack(): Promise<void> {
    try {
      const pack = presetPackSchema.parse(JSON.parse(transferJson)) as PresetPack
      await window.transcendence.presets.importPack(pack)
      await queryClient.invalidateQueries()
      setTransferOpen(false)
    } catch (cause) {
      setError(cause)
    }
  }

  async function copyExport(): Promise<void> {
    await navigator.clipboard.writeText(transferJson)
  }

  async function reset(): Promise<void> {
    await window.transcendence.presets.reset()
    await queryClient.invalidateQueries()
  }

  return (
    <>
      <PageHeader
        eyebrow="OPINIONATED WORKFLOW / CUSTOM MEASUREMENT"
        title="Config Studio"
        description={summary}
        actions={
          <>
            <Button variant="secondary" onClick={() => void openExport()}>
              <Download size={16} /> Export
            </Button>
            <Button variant="secondary" onClick={openImport}>
              <Upload size={16} /> Import
            </Button>
            <Button variant="danger" onClick={() => void reset()}>
              <RotateCcw size={16} /> Reset default
            </Button>
            <Link className="button button-secondary" to="/floors">
              <Calculator size={16} /> Preview calculations
            </Link>
          </>
        }
      />
      <Tabs.Root className="tabs" defaultValue="domains">
        <Tabs.List className="tabs-list">
          {groups.map((group) => (
            <Tabs.Trigger key={group.entity} className="tabs-trigger" value={group.entity}>
              {group.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        {groups.map((group) => (
          <Tabs.Content key={group.entity} value={group.entity}>
            {group.entity === 'dashboardWidgets' ? <DashboardWidgetStudio /> : <EntityWorkbench entity={group.entity} />}
          </Tabs.Content>
        ))}
      </Tabs.Root>
      <Modal
        open={transferOpen}
        onOpenChange={setTransferOpen}
        title={transferMode === 'export' ? 'Export preset pack' : 'Import preset pack'}
        description="Preset packs are versioned JSON and exclude personal execution data."
      >
        <TextArea
          label="Preset JSON"
          value={transferJson}
          rows={24}
          readOnly={transferMode === 'export'}
          onChange={(event) => setTransferJson(event.target.value)}
        />
        <ErrorNotice error={error} />
        <div className="dialog-actions">
          {transferMode === 'export' ? (
            <Button onClick={() => void copyExport()}>
              <Copy size={16} /> Copy JSON
            </Button>
          ) : (
            <Button onClick={() => void importPack()}>Validate and import</Button>
          )}
        </div>
      </Modal>
    </>
  )
}

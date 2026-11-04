import { useState } from 'react'
import { BrainCircuit, Flame, Plus, ShieldCheck, Trash2 } from 'lucide-react'
import { localDateKey } from '@shared/dates'
import { useEntities, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, Field, PageHeader, StatusBadge, TextArea } from '../components/ui'

function lines(value: FormDataEntryValue | null): string[] {
  return String(value ?? '')
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean)
}

function lineText(value: unknown): string {
  return Array.isArray(value) ? value.map(String).join('\n') : String(value ?? '')
}

type DriveVacuumDraft = {
  whyChain: string
  painIfUnchanged: string
  identityAtStake: string
  nextProof: string
}

function DriveVacuumEditor({ initial, saved, onDirty, onSave }: {
  initial: DriveVacuumDraft
  saved: boolean
  onDirty: () => void
  onSave: (draft: DriveVacuumDraft) => Promise<void>
}) {
  const [draft, setDraft] = useState(initial)
  const whyLines = draft.whyChain.split('\n').map((item) => item.trim()).filter(Boolean)

  function update(field: keyof DriveVacuumDraft, value: string): void {
    setDraft((current) => ({ ...current, [field]: value }))
    onDirty()
  }

  return <form className="drive-vacuum-editor" onSubmit={(event) => { event.preventDefault(); void onSave(draft) }}>
    <section className="drive-vacuum-primary-input">
      <header>
        <span>01</span>
        <div><strong>The reasons that move you</strong><small>One reason per line. These are the only lines shown in the dedicated Why HUD.</small></div>
      </header>
      <textarea aria-label="Why this matters — one reason per line" autoFocus rows={9} value={draft.whyChain} onChange={(event) => update('whyChain', event.target.value)} placeholder={'Freedom for my family.\nBuild proof that I finish what I start.\nCreate a life I never need to escape from.'} required />
      <footer><span>{whyLines.length} {whyLines.length === 1 ? 'line' : 'lines'} ready for the HUD</span><small>Use deliberate line breaks—the HUD preserves them.</small></footer>
    </section>

    <aside className="drive-vacuum-preview" aria-label="Why HUD preview">
      <header><Flame size={16} /><div><span>HUD preview</span><strong>MY WHY</strong></div></header>
      <div>{whyLines.length
        ? whyLines.map((item, index) => <article key={`${index}:${item}`}><span>{String(index + 1).padStart(2, '0')}</span><p>{item}</p></article>)
        : <p className="drive-vacuum-preview-empty">Your Why lines will appear here.</p>}</div>
    </aside>

    <section className="drive-vacuum-support-grid">
      <label>
        <span>02 · Cost of staying the same</span>
        <strong>Pain if nothing changes</strong>
        <textarea rows={5} value={draft.painIfUnchanged} onChange={(event) => update('painIfUnchanged', event.target.value)} placeholder="What becomes unacceptable if you keep drifting?" />
      </label>
      <label>
        <span>03 · Person on the line</span>
        <strong>Identity at stake</strong>
        <textarea rows={5} value={draft.identityAtStake} onChange={(event) => update('identityAtStake', event.target.value)} placeholder="Who are you proving yourself to be?" />
      </label>
      <label className="drive-vacuum-next-proof">
        <span>04 · Make it real</span>
        <strong>Next proof</strong>
        <input value={draft.nextProof} onChange={(event) => update('nextProof', event.target.value)} placeholder="The next visible action that proves your Why" />
      </label>
    </section>

    <footer className="drive-vacuum-savebar">
      <div><Flame size={14} /><span>Your dedicated HUD shows the Why lines above; resistance keeps the supporting context close.</span></div>
      <div><Button type="submit"><Flame size={16} /> Save my Why</Button>{saved && <StatusBadge tone="good">Saved</StatusBadge>}</div>
    </footer>
  </form>
}

export function OnboardingPage() {
  const profiles = useEntities('profiles')
  const wars = useEntities('wars')
  const becoming = useEntities('becomingSelf')
  const profile = profiles.records[0]
  const war = wars.records.find((item) => item.status === 'active') ?? wars.records[0]
  const self = becoming.records[0]
  const [saved, setSaved] = useState(false)

  async function submit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const startDate = String(data.get('startDate'))
    const endDate = String(data.get('endDate'))
    await profiles.save({
      ...(profile ?? {}),
      id: String(profile?.id ?? 'profile_primary'),
      name: String(data.get('name')),
      currentWar: String(data.get('warTitle')),
      onboardingComplete: true
    })
    await wars.save({
      ...(war ?? {}),
      id: String(war?.id ?? 'war_primary'),
      title: String(data.get('warTitle')),
      outcome: String(data.get('outcome')),
      startDate,
      endDate,
      status: 'active'
    })
    await becoming.save({
      ...(self ?? {}),
      id: String(self?.id ?? 'becoming_primary'),
      warId: String(war?.id ?? 'war_primary'),
      title: String(data.get('selfTitle')),
      identityStatement: String(data.get('identityStatement')),
      standards: lines(data.get('standards')),
      intolerables: lines(data.get('intolerables')),
      proofOfBecoming: lines(data.get('proof'))
    })
    setSaved(true)
  }

  return (
    <>
      <PageHeader
        eyebrow="ONBOARDING / SELF PROFILE"
        title="Define the war and the person who can win it"
        description="Identity is accepted only when daily evidence supports it."
      />
      <form className="form-grid" onSubmit={(event) => void submit(event)}>
        <Card>
          <h2>Current profile</h2>
          <Field label="Name" name="name" defaultValue={String(profile?.name ?? '')} required />
          <Field label="90-day war" name="warTitle" defaultValue={String(war?.title ?? '')} required />
          <TextArea label="Concrete outcome" name="outcome" defaultValue={String(war?.outcome ?? '')} rows={4} required />
          <div className="two-column">
            <Field label="Start date" name="startDate" type="date" defaultValue={String(war?.startDate ?? '')} required />
            <Field label="End date" name="endDate" type="date" defaultValue={String(war?.endDate ?? '')} required />
          </div>
        </Card>
        <Card>
          <h2>Becoming Self</h2>
          <Field label="Identity title" name="selfTitle" defaultValue={String(self?.title ?? '')} required />
          <TextArea label="Identity statement" name="identityStatement" defaultValue={String(self?.identityStatement ?? '')} rows={4} required />
          <TextArea label="Standards, one per line" name="standards" defaultValue={(self?.standards as string[] | undefined)?.join('\n')} rows={5} />
          <TextArea label="Intolerables, one per line" name="intolerables" defaultValue={(self?.intolerables as string[] | undefined)?.join('\n')} rows={5} />
          <TextArea label="Behavioral proof, one per line" name="proof" defaultValue={(self?.proofOfBecoming as string[] | undefined)?.join('\n')} rows={5} />
        </Card>
        <div className="full-width form-submit">
          <Button type="submit">Save operating identity</Button>
          {saved && <StatusBadge tone="good">Saved</StatusBadge>}
        </div>
      </form>
    </>
  )
}

export function RealityDesignerPage() {
  const maps = useEntities('beliefMaps')
  const evidence = useEntities('beliefEvidence')
  const [selected, setSelected] = useState('')

  async function addBelief(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await maps.save({
      id: `belief_${crypto.randomUUID()}`,
      component: String(data.get('component')),
      currentBelief: String(data.get('currentBelief')),
      alignedBelief: String(data.get('alignedBelief')),
      strength: Number(data.get('strength')),
      goalAlignment: String(data.get('goalAlignment')),
      plannedExperience: String(data.get('plannedExperience')),
      active: true
    })
    event.currentTarget.reset()
  }

  async function addEvidence(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await evidence.save({
      id: `evidence_${crypto.randomUUID()}`,
      beliefMapId: selected,
      evidenceType: String(data.get('evidenceType')),
      description: String(data.get('description')),
      weight: Number(data.get('weight')),
      date: localDateKey()
    })
    event.currentTarget.reset()
  }

  return (
    <>
      <PageHeader
        eyebrow="REALITY DESIGNER"
        title="Map beliefs against behavioral evidence"
        description="Beliefs are working hypotheses. Confirm or deny them through safe, observable experiences."
      />
      <div className="split-layout">
        <Card>
          <h2>Add belief map</h2>
          <form className="stack-form" onSubmit={(event) => void addBelief(event)}>
            <Field label="Component" name="component" placeholder="Sales, health, focus…" required />
            <TextArea label="Current belief" name="currentBelief" rows={3} required />
            <TextArea label="Goal-aligned belief" name="alignedBelief" rows={3} required />
            <Field label="Current strength (0-100)" name="strength" type="number" min="0" max="100" defaultValue="50" required />
            <label className="field">
              <span>Goal alignment</span>
              <select name="goalAlignment" defaultValue="misaligned">
                <option value="misaligned">Misaligned</option>
                <option value="mixed">Mixed</option>
                <option value="aligned">Aligned</option>
              </select>
            </label>
            <TextArea label="Safe planned experience" name="plannedExperience" rows={3} required />
            <Button type="submit">
              <Plus size={16} /> Add belief
            </Button>
          </form>
        </Card>
        <div className="stack-list">
          {maps.records.map((map) => {
            const linked = evidence.records.filter((item) => item.beliefMapId === map.id)
            const confirming = linked.filter((item) => item.evidenceType === 'confirming').length
            const denying = linked.filter((item) => item.evidenceType === 'denying').length
            return (
              <Card key={map.id} className={selected === map.id ? 'selected-card' : ''}>
                <button className="card-select" onClick={() => setSelected(map.id)}>
                  <BrainCircuit size={20} />
                  <div>
                    <strong>{String(map.component)}</strong>
                    <span>{String(map.currentBelief)}</span>
                  </div>
                </button>
                <div className="belief-shift">
                  <span>{String(map.currentBelief)}</span>
                  <strong>→</strong>
                  <span>{String(map.alignedBelief)}</span>
                </div>
                <div className="record-actions">
                  <StatusBadge tone="bad">{confirming} confirms current</StatusBadge>
                  <StatusBadge tone="good">{denying} denies current</StatusBadge>
                  <Button variant="ghost" onClick={() => void maps.remove(map.id)}>
                    <Trash2 size={15} />
                  </Button>
                </div>
              </Card>
            )
          })}
          {!maps.records.length && <Empty>Add the first component that affects your active war.</Empty>}
        </div>
      </div>
      {selected && (
        <Card className="section-card">
          <h2>Record evidence</h2>
          <form className="inline-form" onSubmit={(event) => void addEvidence(event)}>
            <select name="evidenceType" defaultValue="denying">
              <option value="confirming">Confirms current belief</option>
              <option value="denying">Denies current belief</option>
              <option value="aligned_proof">Proves aligned belief</option>
            </select>
            <input name="description" placeholder="What objectively happened?" required />
            <input name="weight" type="number" min="1" max="10" defaultValue="5" required />
            <Button type="submit">Log evidence</Button>
          </form>
        </Card>
      )}
    </>
  )
}

export function DriveVacuumPage() {
  const driveMaps = useWorkspaceRecords('db_drive_vacuum')
  const legacyDriveMaps = useEntities('driveVacuums')
  const [saved, setSaved] = useState(false)
  const driveMap = driveMaps.records.find((record) => record.status === 'Active') ?? driveMaps.records[0]
  const legacyDriveMap = legacyDriveMaps.records.find((record) => record.active === true) ?? legacyDriveMaps.records[0]
  const formKey = driveMap ? `canonical:${driveMap.id}` : legacyDriveMap ? `legacy:${legacyDriveMap.id}` : 'empty'
  const whyChain = driveMap ? lineText(driveMap.whyChain) : lineText(legacyDriveMap?.whyChain)
  const painIfUnchanged = driveMap
    ? String(driveMap.painIfUnchanged ?? '')
    : String(legacyDriveMap?.danger ?? legacyDriveMap?.emotionalFuel ?? '')
  const identityAtStake = driveMap
    ? String(driveMap.identityAtStake ?? '')
    : String(legacyDriveMap?.coreDrive ?? '')
  const nextProof = driveMap
    ? String(driveMap.nextProof ?? '')
    : String(legacyDriveMap?.healthyUse ?? '')

  async function saveDraft(draft: DriveVacuumDraft): Promise<void> {
    await driveMaps.save({
      ...(driveMap ?? {}),
      id: driveMap?.id ?? 'drive_vacuum_primary',
      title: String(driveMap?.title ?? 'My Why / Drive Vacuum'),
      status: 'Active',
      whyChain: draft.whyChain.split('\n').map((item) => item.trim()).filter(Boolean).join('\n'),
      painIfUnchanged: draft.painIfUnchanged.trim(),
      identityAtStake: draft.identityAtStake.trim(),
      nextProof: draft.nextProof.trim()
    })
    setSaved(true)
  }

  return (
    <>
      <PageHeader
        eyebrow="WHY / DRIVE VACUUM"
        title="Why / Drive vacuum"
        description="Build a why you can feel in five seconds: the lines you need when comfort starts negotiating."
      />
      <DriveVacuumEditor
        key={formKey}
        initial={{ whyChain, painIfUnchanged, identityAtStake, nextProof }}
        saved={saved}
        onDirty={() => setSaved(false)}
        onSave={saveDraft}
      />
    </>
  )
}

export function SacrificeAuditPage() {
  const sacrifices = useEntities('sacrifices')

  async function submit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await sacrifices.save({
      id: `sacrifice_${crypto.randomUUID()}`,
      title: String(data.get('title')),
      category: String(data.get('category')),
      reason: String(data.get('reason')),
      actionToday: String(data.get('actionToday')),
      finalBoss: data.get('finalBoss') === 'on',
      status: 'active'
    })
    event.currentTarget.reset()
  }

  async function markRelapse(record: Record<string, unknown> & { id: string }): Promise<void> {
    await sacrifices.save({ ...record, status: 'relapsed', relapsedAt: new Date().toISOString() })
    await window.transcendence.entities.upsert('driftEvents', {
      id: `drift_sacrifice_${crypto.randomUUID()}`,
      date: localDateKey(),
      type: 'sacrifice_relapse',
      severity: record.finalBoss ? 'high' : 'medium',
      note: record.title
    })
  }

  return (
    <>
      <PageHeader
        eyebrow="SACRIFICE AUDIT"
        title="Remove competing behaviors safely and concretely"
        description="No destructive acts, health damage, or social isolation. Choose reversible environmental controls and clear boundaries."
      />
      <div className="split-layout">
        <Card>
          <h2>Add sacrifice</h2>
          <form className="stack-form" onSubmit={(event) => void submit(event)}>
            <Field label="Behavior to remove" name="title" required />
            <Field label="Category" name="category" placeholder="distraction, spending, sleep…" required />
            <TextArea label="Why it competes with the war" name="reason" rows={3} required />
            <TextArea label="Safe action today" name="actionToday" rows={3} required />
            <label className="check-row">
              <input type="checkbox" name="finalBoss" /> Final Boss sacrifice
            </label>
            <Button type="submit">
              <ShieldCheck size={16} /> Add commitment
            </Button>
          </form>
        </Card>
        <div className="stack-list">
          {sacrifices.records.map((record) => (
            <Card key={record.id} tone={record.status === 'relapsed' ? 'danger' : 'default'}>
              <div className="card-heading">
                <div>
                  <h3>{String(record.title)}</h3>
                  <span>{String(record.category)}</span>
                </div>
                {Boolean(record.finalBoss) && <StatusBadge tone="warning">FINAL BOSS</StatusBadge>}
              </div>
              <p>{String(record.actionToday)}</p>
              <div className="record-actions">
                <StatusBadge tone={record.status === 'active' ? 'good' : 'bad'}>{String(record.status)}</StatusBadge>
                <Button variant="danger" onClick={() => void markRelapse(record)}>
                  Log relapse
                </Button>
                <Button variant="ghost" onClick={() => void sacrifices.remove(record.id)}>
                  <Trash2 size={15} />
                </Button>
              </div>
            </Card>
          ))}
          {!sacrifices.records.length && <Empty>No sacrifice commitments configured.</Empty>}
        </div>
      </div>
    </>
  )
}

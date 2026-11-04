import { useState } from 'react'
import { CalendarCheck2, CheckCircle2, LockKeyhole } from 'lucide-react'
import { localDateKey } from '@shared/dates'
import { useEntities } from '../hooks'
import { Button, Card, Empty, Field, PageHeader, StatusBadge, TextArea } from '../components/ui'

export function NightReviewPage() {
  const reviews = useEntities('dailyReviews')
  const today = localDateKey()
  const existing = reviews.records.find((review) => review.date === today)
  const [closeResult, setCloseResult] = useState<{ closed: boolean; reasons: string[] }>()

  async function submit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await reviews.save({
      id: `daily_review_${today}`,
      date: today,
      movedGoal: String(data.get('movedGoal')),
      fakeWork: String(data.get('fakeWork')),
      resistancePattern: String(data.get('resistancePattern')),
      sacrificeStatus: String(data.get('sacrificeStatus')),
      lesson: String(data.get('lesson')),
      tomorrowBottleneck: String(data.get('tomorrowBottleneck')),
      becomingProof: String(data.get('becomingProof')),
      dayClassification: String(data.get('dayClassification')),
      createdAt: existing?.createdAt ?? new Date().toISOString()
    })
    await window.transcendence.execution.advanceRobotState('review_required')
    setCloseResult(await window.transcendence.execution.closeDay())
  }

  return (
    <>
      <PageHeader
        eyebrow="NIGHT REVIEW"
        title="The day cannot close without evidence"
        description="Required metrics, identity votes, recovery check, and this review are hard gates."
      />
      <div className="split-layout">
        <Card>
          <form className="stack-form" onSubmit={(event) => void submit(event)}>
            <TextArea label="What moved the goal?" name="movedGoal" rows={3} defaultValue={String(existing?.movedGoal ?? '')} required />
            <TextArea label="What was fake work?" name="fakeWork" rows={3} defaultValue={String(existing?.fakeWork ?? '')} required />
            <TextArea label="Primary resistance pattern" name="resistancePattern" rows={3} defaultValue={String(existing?.resistancePattern ?? '')} />
            <TextArea label="Sacrifice status" name="sacrificeStatus" rows={2} defaultValue={String(existing?.sacrificeStatus ?? '')} />
            <TextArea label="Proof of Becoming Self" name="becomingProof" rows={3} defaultValue={String(existing?.becomingProof ?? '')} required />
            <TextArea label="Lesson" name="lesson" rows={3} defaultValue={String(existing?.lesson ?? '')} required />
            <TextArea label="Tomorrow's bottleneck" name="tomorrowBottleneck" rows={3} defaultValue={String(existing?.tomorrowBottleneck ?? '')} required />
            <label className="field">
              <span>Day classification</span>
              <select name="dayClassification" defaultValue={String(existing?.dayClassification ?? 'maintained')}>
                <option value="transcended">Transcended</option>
                <option value="maintained">Maintained</option>
                <option value="drifted">Drifted</option>
                <option value="recovered">Recovered</option>
              </select>
            </label>
            <Button type="submit">
              <LockKeyhole size={17} /> Save review and attempt close
            </Button>
          </form>
        </Card>
        <Card tone={closeResult?.closed ? 'success' : closeResult ? 'danger' : 'default'}>
          {closeResult ? (
            closeResult.closed ? (
              <>
                <CheckCircle2 size={42} />
                <h2>Day closed</h2>
                <p>All configured evidence gates are satisfied.</p>
              </>
            ) : (
              <>
                <LockKeyhole size={42} />
                <h2>Day remains open</h2>
                <ul className="trace-list">
                  {closeResult.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </>
            )
          ) : (
            <Empty>Submit the review to evaluate day-close gates.</Empty>
          )}
        </Card>
      </div>
    </>
  )
}

export function WeeklyReviewPage() {
  const reviews = useEntities('weeklyReviews')
  const [weekStart, setWeekStart] = useState(() => {
    const date = new Date()
    date.setDate(date.getDate() - ((date.getDay() + 6) % 7))
    return localDateKey(date)
  })
  const [result, setResult] = useState<Record<string, unknown>>()

  async function run(): Promise<void> {
    const review = await window.transcendence.execution.runWeeklyReview(weekStart)
    setResult(review)
    await reviews.refetch()
  }

  async function confirm(): Promise<void> {
    if (!result) return
    await reviews.save({ ...(result as any), status: 'confirmed', confirmedAt: new Date().toISOString() })
    setResult((current) => ({ ...current, status: 'confirmed' }))
  }

  return (
    <>
      <PageHeader
        eyebrow="WEEKLY FLOOR REVIEW"
        title="Strategy changes happen here, not during the day"
        description="Review evidence, confirm floor flips, select the next mission, and activate one rule for the next week."
        actions={
          <>
            <Field label="Week starting" type="date" value={weekStart} onChange={(event) => setWeekStart(event.target.value)} />
            <Button onClick={() => void run()}>
              <CalendarCheck2 size={17} /> Run review
            </Button>
          </>
        }
      />
      {result ? (
        <Card className="review-report">
          <div className="card-heading">
            <h2>{String(result.weekStart)} to {String(result.weekEnd)}</h2>
            <StatusBadge tone={result.status === 'confirmed' ? 'good' : 'warning'}>{String(result.status)}</StatusBadge>
          </div>
          <dl className="definition-list">
            <dt>Level</dt>
            <dd>{String(result.currentLevel)} → {String(result.newLevel)}</dd>
            <dt>Floor flipped</dt>
            <dd>{result.floorFlipped ? 'Yes' : 'No'}</dd>
            <dt>Lagging floor</dt>
            <dd>{String(result.mainLaggingDomain || 'None')}</dd>
            <dt>Resistance pattern</dt>
            <dd>{String(result.mainResistancePattern || 'No evidence')}</dd>
            <dt>Sacrifice leak</dt>
            <dd>{String(result.sacrificeLeak || 'None')}</dd>
            <dt>Next floor</dt>
            <dd>{String(result.nextFloorStatement)}</dd>
            <dt>One rule next week</dt>
            <dd>{String(result.oneRuleNextWeek)}</dd>
          </dl>
          {result.status !== 'confirmed' && <Button onClick={() => void confirm()}>Confirm weekly strategy</Button>}
        </Card>
      ) : (
        <Empty>Run the deterministic weekly review to produce a draft.</Empty>
      )}
    </>
  )
}

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BedDouble, Camera, Database, Dumbbell, Flame, RefreshCw, Sparkles } from 'lucide-react'
import type { MealEstimateResponse } from '@shared/contracts'
import { localDateKey } from '@shared/dates'
import { Button, Card, Empty, ErrorNotice, Field, Metric, PageHeader, TextArea } from '../components/ui'
import { useEntities, useWorkspaceRecords } from '../hooks'

const todayKey = () => localDateKey()

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

export function FitnessPage() {
  const date = todayKey()
  const queryClient = useQueryClient()
  const summary = useQuery({ queryKey: ['command-center', 'fitness'], queryFn: () => window.transcendence.execution.commandCenter() })
  const meals = useWorkspaceRecords('db_meals')
  const fitness = useWorkspaceRecords('db_fitness')
  const observations = useEntities('observations')
  const [inputs, setInputs] = useState<Record<string, string>>({})
  const [mealText, setMealText] = useState('')
  const [imageDataUrl, setImageDataUrl] = useState<string>()
  const [estimate, setEstimate] = useState<MealEstimateResponse>()
  const [error, setError] = useState<unknown>()
  const [fitnessLogError, setFitnessLogError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const data = summary.data?.fitness
  const profile = fitness.records[0]
  const workoutThisWeek = observations.records.filter((item) => item.metricId === 'workout_done' && item.booleanValue === true).length

  async function log(metricId: string, raw: string): Promise<void> {
    if (!raw.trim()) return
    const numericValue = Number(raw)
    if (!Number.isFinite(numericValue)) return
    if (metricId === 'body_fat_percent' && (numericValue < 0 || numericValue > 100)) {
      setFitnessLogError(new Error('Body fat must be between 0% and 100%.'))
      return
    }
    if (['shoulder_width_cm', 'waist_circumference_cm'].includes(metricId) && numericValue <= 0) {
      setFitnessLogError(new Error('Shoulder width and waist measurements must be greater than 0 cm.'))
      return
    }
    setFitnessLogError(undefined)
    await window.transcendence.metrics.log({
      id: `fitness_${date}_${metricId}`,
      metricId,
      date,
      numericValue,
      booleanValue: null,
      textValue: null,
      source: 'fitness_page'
    })
    setInputs((current) => ({ ...current, [metricId]: '' }))
    await queryClient.invalidateQueries()
  }

  async function estimateMeal(apply: boolean): Promise<void> {
    setBusy(true)
    setError(undefined)
    try {
      const result = await window.transcendence.integrations.estimateMeal({ date, text: mealText, imageDataUrl, apply })
      setEstimate(result)
      if (apply) {
        setMealText('')
        setImageDataUrl(undefined)
        await queryClient.invalidateQueries()
      }
    } catch (nextError) {
      setError(nextError)
    } finally {
      setBusy(false)
    }
  }

  async function saveProfile(patch: Record<string, unknown>): Promise<void> {
    await fitness.save({
      ...profile,
      id: profile?.id ?? 'fitness_profile_default',
      title: String(profile?.title ?? 'Default fitness profile'),
      status: String(profile?.status ?? 'Active'),
      heightCm: Number(profile?.heightCm ?? data?.heightCm ?? 170),
      age: Number(profile?.age ?? data?.age ?? 21),
      sex: String(profile?.sex ?? data?.sex ?? 'male'),
      neatStepMultiplier: Number(profile?.neatStepMultiplier ?? 0.05),
      baseNeat: Number(profile?.baseNeat ?? 200),
      thermicFoodRatio: Number(profile?.thermicFoodRatio ?? 0.1),
      targetDeficit: Number(profile?.targetDeficit ?? 700),
      notificationsEnabled: profile?.notificationsEnabled ?? true,
      calorieReminderTime: String(profile?.calorieReminderTime ?? '20:30'),
      workoutReminderTime: String(profile?.workoutReminderTime ?? '18:00'),
      aiModel: String(profile?.aiModel ?? 'gpt-5-mini'),
      ...patch
    })
    await queryClient.invalidateQueries()
  }

  return <div className="fitness-page">
    <PageHeader
      eyebrow="FITNESS OPERATING SYSTEM"
      title="Fitness"
      description="Track body composition, activity, calories, and protein. V-taper ratio, BMR, NEAT, and calorie deficit are calculated automatically."
      actions={<><Link to="/sleep"><Button variant="secondary"><BedDouble size={14} /> Sleep</Button></Link><Link to="/database/db_fitness"><Button variant="secondary"><Database size={14} /> Fitness DB</Button></Link><Link to="/database/db_meals"><Button variant="secondary"><Database size={14} /> Meals DB</Button></Link></>}
    />

    <div className="fitness-grid">
      <Card className="fitness-status-card">
        <h2>Today</h2>
        <div className="metric-grid">
          <Metric label="Deficit" value={data?.deficit === null || data?.deficit === undefined ? 'Missing' : `${data.deficit} kcal`} detail={data?.deficit && data.deficit > 0 ? 'In deficit' : 'Not confirmed'} tone={data?.deficit && data.deficit > 0 ? 'good' : 'neutral'} />
          <Metric label="BMR" value={data?.bmr === null || data?.bmr === undefined ? 'Missing' : `${data.bmr} kcal`} detail={`${data?.heightCm ?? 170} cm · age ${data?.age ?? 21}`} />
          <Metric label="NEAT" value={data?.neat === null || data?.neat === undefined ? 'Missing' : `${data.neat} kcal`} detail="steps * 0.05 + 200" />
          <Metric label="Body fat" value={data?.bodyFatPercent === null || data?.bodyFatPercent === undefined ? 'Not logged' : `${data.bodyFatPercent}%`} detail="latest measurement today" />
          <Metric label="Shoulder width" value={data?.shoulderWidthCm === null || data?.shoulderWidthCm === undefined ? 'Not logged' : `${data.shoulderWidthCm} cm`} detail="straight across today" />
          <Metric label="Waist" value={data?.waistCm === null || data?.waistCm === undefined ? 'Not logged' : `${data.waistCm} cm`} detail="latest measurement today" />
          <Metric label="V-taper ratio" value={data?.shoulderWidthToWaistRatio === null || data?.shoulderWidthToWaistRatio === undefined ? 'Missing shoulder width or waist' : data.shoulderWidthToWaistRatio.toFixed(3)} detail="shoulder width ÷ waist" />
          <Metric label="Workout this week" value={workoutThisWeek} detail="completed workout logs" tone={workoutThisWeek ? 'good' : 'neutral'} />
        </div>
        <p className="fitness-formula">{data?.formula ?? 'BMR + NEAT + Burned + (Calories * 0.1) - Calories'}</p>
        {data?.missingInputs.length ? <p className="fitness-warning">Missing today: {data.missingInputs.join(', ')}</p> : <p className="fitness-success">Deficit calculation is complete for today.</p>}
      </Card>

      <Card className="fitness-log-card">
        <h2>Quick Fitness Log</h2>
        <div className="fitness-log-grid">
          {([
            ['body_weight_kg', 'Weight (kg)'],
            ['body_fat_percent', 'Body fat (%)'],
            ['shoulder_width_cm', 'Shoulder width (cm)'],
            ['waist_circumference_cm', 'Waist (cm)'],
            ['fitness_steps', 'Steps'],
            ['calories_intake', 'Calories eaten'],
            ['calories_burned', 'Calories burned'],
            ['protein_grams', 'Protein (g)']
          ] as const).map(([metricId, label]) => <Field key={metricId} label={label} type="number" min={metricId === 'body_fat_percent' ? 0 : ['shoulder_width_cm', 'waist_circumference_cm'].includes(metricId) ? 0.1 : undefined} max={metricId === 'body_fat_percent' ? 100 : undefined} step="any" value={inputs[metricId] ?? ''} onChange={(event) => setInputs({ ...inputs, [metricId]: event.target.value })} onBlur={(event) => void log(metricId, event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void log(metricId, event.currentTarget.value) }} hint="autosaves on blur or Enter" />)}
        </div>
        <p className="fitness-formula">V-taper ratio is calculated automatically from Shoulder Width ÷ Waist.</p>
        <ErrorNotice error={fitnessLogError} />
      </Card>

      <Card className="ai-meal-card">
        <h2><Sparkles size={18} /> AI Calories Tracker</h2>
        <label className="field">
          <span>AI model</span>
          <input list="fitness-page-ai-models" defaultValue={String(profile?.aiModel ?? 'gpt-5-mini')} onBlur={(event) => void saveProfile({ aiModel: event.target.value || 'gpt-5-mini' })} />
          <datalist id="fitness-page-ai-models"><option value="gpt-5-mini" /><option value="gpt-4.1-mini" /><option value="gpt-4o-mini" /><option value="gpt-5.5" /></datalist>
          <small>Editable. Used for food text and image estimates.</small>
        </label>
        <TextArea label="What did you eat?" value={mealText} onChange={(event) => setMealText(event.target.value)} placeholder={'Example:\nBreakfast: eggs + rice, 450 kcal, 30g protein\nLunch: chicken bowl, roughly 800 kcal\nDinner: upload image + describe portions'} />
        <label className="field">
          <span>Upload food image</span>
          <input type="file" accept="image/*" onChange={async (event) => {
            const file = event.target.files?.[0]
            setImageDataUrl(file ? await readFileAsDataUrl(file) : undefined)
          }} />
          <small>{imageDataUrl ? 'Image attached for estimation.' : 'Optional. Uses your OpenAI key if available.'}</small>
        </label>
        <div className="dialog-actions">
          <Button variant="secondary" disabled={busy || (!mealText.trim() && !imageDataUrl)} onClick={() => void estimateMeal(false)}><Camera size={14} /> Estimate only</Button>
          <Button disabled={busy || (!mealText.trim() && !imageDataUrl)} onClick={() => void estimateMeal(true)}><Flame size={14} /> Estimate + add to today</Button>
        </div>
        <ErrorNotice error={error} />
        {estimate && <div className="meal-estimate-result">
          <strong>{estimate.calories} kcal · {estimate.proteinGrams}g protein</strong>
          <span>{estimate.carbsGrams}g carbs · {estimate.fatGrams}g fat · {Math.round(estimate.confidence * 100)}% confidence · {estimate.source}</span>
          <p>{estimate.notes}</p>
          {!!estimate.meals?.length && <div className="meal-breakdown">
            {estimate.meals.map((meal, index) => <div key={`${meal.name}:${index}`}>
              <strong>{meal.name}</strong>
              <span>{meal.calories} kcal - {meal.proteinGrams}g protein - {Math.round(meal.confidence * 100)}% confidence</span>
              {meal.notes && <p>{meal.notes}</p>}
            </div>)}
          </div>}
          <ul>{estimate.items.map((item, index) => <li key={`${item.name}:${index}`}>{item.name} · {item.quantity} · {item.calories} kcal · {item.proteinGrams}g protein</li>)}</ul>
        </div>}
      </Card>

      <Card>
        <h2><Dumbbell size={18} /> Workout Logger</h2>
        <p>Log workout completion and calories burned separately. Burned calories are part of the deficit formula; workout completion can still feed habits, goals, recovery, and identity evidence.</p>
        <div className="dialog-actions">
          <Button onClick={async () => {
            await window.transcendence.metrics.log({ id: `fitness_${date}_workout_done`, metricId: 'workout_done', date, numericValue: null, booleanValue: true, textValue: null, source: 'fitness_page' })
            await queryClient.invalidateQueries()
          }}>Workout done</Button>
          <Link to="/database/db_metrics"><Button variant="secondary"><RefreshCw size={14} /> Configure energy costs</Button></Link>
        </div>
      </Card>

      <Card>
        <h2>Recent Meals</h2>
        <div className="stack-list">{meals.records.slice(0, 6).map((meal) => <div className="list-row" key={meal.id}><div><strong>{String(meal.title)}</strong><span>{String(meal.date ?? '')} · {Number(meal.calories ?? 0)} kcal · {Number(meal.proteinGrams ?? 0)}g protein</span></div><Link to="/database/db_meals">Edit</Link></div>)}{!meals.records.length && <Empty>No meal logs yet.</Empty>}</div>
      </Card>

      <Card className="fitness-profile-card">
        <h2>Profile Settings</h2>
        <p>Set the profile used for BMR, NEAT, reminders, and AI food estimation. These autosave into the Fitness DB.</p>
        <div className="fitness-profile-controls">
          <Field label="Height (cm)" type="number" step="any" defaultValue={String(profile?.heightCm ?? data?.heightCm ?? 170)} onBlur={(event) => void saveProfile({ heightCm: Number(event.target.value || 170) })} />
          <Field label="Age" type="number" step="1" defaultValue={String(profile?.age ?? data?.age ?? 21)} onBlur={(event) => void saveProfile({ age: Number(event.target.value || 21) })} />
          <label className="field">
            <span>BMR sex</span>
            <select defaultValue={String(profile?.sex ?? data?.sex ?? 'male')} onChange={(event) => void saveProfile({ sex: event.target.value })}>
              <option value="male">Male (+5)</option>
              <option value="female">Female (-161)</option>
            </select>
            <small>Uses the Mifflin-St Jeor sex constant.</small>
          </label>
          <Field label="NEAT step multiplier" type="number" step="any" defaultValue={String(profile?.neatStepMultiplier ?? 0.05)} onBlur={(event) => void saveProfile({ neatStepMultiplier: Number(event.target.value || 0.05) })} />
          <Field label="Base NEAT" type="number" step="any" defaultValue={String(profile?.baseNeat ?? 200)} onBlur={(event) => void saveProfile({ baseNeat: Number(event.target.value || 200) })} />
          <Field label="Thermic food ratio" type="number" step="any" defaultValue={String(profile?.thermicFoodRatio ?? 0.1)} onBlur={(event) => void saveProfile({ thermicFoodRatio: Number(event.target.value || 0.1) })} />
          <Field label="Target deficit" type="number" step="any" defaultValue={String(profile?.targetDeficit ?? 700)} onBlur={(event) => void saveProfile({ targetDeficit: Number(event.target.value || 700) })} />
        </div>
        <Link to="/database/db_fitness"><Button variant="secondary">Open Fitness Controls</Button></Link>
      </Card>
    </div>
  </div>
}

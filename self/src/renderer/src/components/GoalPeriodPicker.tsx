import { useQuery } from '@tanstack/react-query'
import type { EntityRecord } from '@shared/contracts'
import { dateValueKey, localDateKey } from '@shared/dates'
import { periodMonthInPlanningYear, planningYearForDate, planningYearStartDate, PLANNING_YEAR_START_DATE_SETTING, quarterInPlanningYear } from '@shared/planning-period'

export function GoalPeriodPicker({ values, setValues, kind }: { values: EntityRecord; setValues: (next: EntityRecord) => void; kind: 'outcome' | 'input' }) {
  const settings = useQuery({ queryKey: ['settings', 'planning-year'], queryFn: () => window.transcendence.settings.get(), staleTime: 60_000 })
  const { month: startMonth, day: startDay } = planningYearStartDate(settings.data?.[PLANNING_YEAR_START_DATE_SETTING])
  const today = localDateKey()
  const mode = String(values.planningPeriodKind ?? 'custom')
  const quarterYear = planningYearForDate(today, startMonth, startDay)
  const monthYear = planningYearForDate(today, startMonth, startDay)
  const currentYear = mode === 'quarter' ? quarterYear : monthYear
  const year = Number(values.planningPeriodYear ?? currentYear)
  const currentMonthIndex = Array.from({ length: 12 }, (_, month) => month).find((month) => {
    const range = periodMonthInPlanningYear(monthYear, month, startMonth, startDay)
    return today >= range.start && today <= range.end
  }) ?? 0
  const currentQuarterIndex = [1, 2, 3, 4].find((quarter) => {
    const range = quarterInPlanningYear(quarterYear, quarter, startMonth, startDay)
    return today >= range.start && today <= range.end
  }) ?? 1
  const index = Number(values.planningPeriodIndex ?? (mode === 'quarter' ? currentQuarterIndex : currentMonthIndex))
  const range = mode === 'quarter' ? quarterInPlanningYear(year, Math.max(1, Math.min(4, index)), startMonth, startDay)
    : mode === 'month' ? periodMonthInPlanningYear(year, Math.max(0, Math.min(11, index)), startMonth, startDay) : undefined
  const actualEnd = dateValueKey(values.endDate ?? values.deadline) ?? ''
  const customized = Boolean(range && (values.planningPeriodCustomized === true || dateValueKey(values.startDate) !== range.start || actualEnd !== range.end))

  function applyPreset(nextMode: string, nextYear: number, nextIndex: number): void {
    if (nextMode === 'custom') return setValues({ ...values, planningPeriodKind: 'custom', planningPeriodYear: undefined, planningPeriodIndex: undefined, planningPeriodCustomized: false })
    const selected = nextMode === 'quarter' ? quarterInPlanningYear(nextYear, nextIndex, startMonth, startDay) : periodMonthInPlanningYear(nextYear, nextIndex, startMonth, startDay)
    setValues({ ...values, planningPeriodKind: nextMode, planningPeriodYear: nextYear, planningPeriodIndex: nextIndex, planningPeriodCustomized: false,
      startDate: selected.start, deadline: selected.end, ...(kind === 'input' ? { endDate: selected.end } : {}) })
  }

  return <section className="goal-period-picker">
    <div className="goal-period-heading"><strong>Planning period</strong><small>{kind === 'input' ? 'Metric evidence uses these dates.' : 'Place this outcome on your War Map.'}</small></div>
    <div className="goal-period-controls">
      <label><span>Plan</span><select value={mode} onChange={(event) => applyPreset(event.target.value, event.target.value === 'quarter' ? quarterYear : monthYear, event.target.value === 'quarter' ? currentQuarterIndex : currentMonthIndex)}><option value="custom">Custom dates</option><option value="month">Month</option><option value="quarter">Quarter</option></select></label>
      {mode !== 'custom' && <><label><span>Year starts</span><select value={year} onChange={(event) => applyPreset(mode, Number(event.target.value), index)}>{Array.from({ length: 9 }, (_, offset) => currentYear - 4 + offset).concat(Number.isInteger(year) ? [year] : []).filter((value, position, list) => list.indexOf(value) === position).sort((a, b) => a - b).map((value) => <option key={value} value={value}>{value}</option>)}</select></label><label><span>{mode === 'quarter' ? 'Quarter' : 'Month'}</span><select value={index} onChange={(event) => applyPreset(mode, year, Number(event.target.value))}>{mode === 'quarter' ? [1, 2, 3, 4].map((quarter) => <option key={quarter} value={quarter}>{quarterInPlanningYear(year, quarter, startMonth, startDay).label}</option>) : Array.from({ length: 12 }, (_, month) => <option key={month} value={month}>{periodMonthInPlanningYear(year, month, startMonth, startDay).label}</option>)}</select></label></>}
      <label><span>From</span><input type="date" value={dateValueKey(values.startDate) ?? ''} onChange={(event) => setValues({ ...values, startDate: event.target.value || undefined, planningPeriodCustomized: mode !== 'custom' })} /></label>
      <label><span>Until</span><input type="date" value={actualEnd} onChange={(event) => setValues({ ...values, deadline: event.target.value || undefined, ...(kind === 'input' ? { endDate: event.target.value || undefined } : {}), planningPeriodCustomized: mode !== 'custom' })} /></label>
    </div>
    {customized && <small className="goal-period-note">Dates customized · shown in every month they overlap.</small>}
  </section>
}

import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { HudKpiGoalGroup } from '@shared/hud'
import { distributeHudKpiGroups } from '@shared/hud-kpi-overview'

export function HudKpiOverview({ today, week, renderToday, renderWeek }: {
  today: HudKpiGoalGroup[]
  week: HudKpiGoalGroup[]
  renderToday: (group: HudKpiGoalGroup) => ReactNode
  renderWeek: (group: HudKpiGoalGroup) => ReactNode
}) {
  const overviewRef = useRef<HTMLDivElement>(null)
  const [columnCount, setColumnCount] = useState(2)
  const todayColumns = distributeHudKpiGroups(today, columnCount)
  const weekColumns = distributeHudKpiGroups(week, columnCount)
  useLayoutEffect(() => {
    const overview = overviewRef.current
    if (!overview) return
    const resize = (): void => setColumnCount(Math.max(1, Math.min(3, Math.floor((overview.clientWidth + 9) / 259))))
    const observer = new ResizeObserver(resize)
    observer.observe(overview)
    resize()
    return () => observer.disconnect()
  }, [])

  return <div className="hud-kpi-overview" ref={overviewRef}>
    {today.length > 0 && <>
      <div className="hud-kpi-overview-hint"><span>Today · {today.filter((group) => !group.unassigned).length} goals</span><small>All today's metrics</small></div>
      <div className="hud-kpi-today-cards" style={{ gridTemplateColumns: `repeat(${Math.max(1, todayColumns.length)}, minmax(0, 1fr))` }}>{todayColumns.map((groups, index) => <div className="hud-kpi-today-column" key={index}>{groups.map((group) => <div key={group.id}>{renderToday(group)}</div>)}</div>)}</div>
    </>}
    <div className="hud-kpi-overview-hint"><span>This week · {week.filter((group) => !group.unassigned).length} goals</span><small>All weekly metrics</small></div>
    <div className="hud-kpi-week-cards" style={{ gridTemplateColumns: `repeat(${Math.max(1, weekColumns.length)}, minmax(0, 1fr))` }}>{weekColumns.map((groups, index) => <div className="hud-kpi-week-column" key={index}>{groups.map((group) => <div key={group.id}>{renderWeek(group)}</div>)}</div>)}</div>
    {!week.length && today.length > 0 && <p className="hud-glance-empty">No weekly KPIs available.</p>}
    {!today.length && !week.length && <p className="hud-glance-empty">No daily or weekly KPIs available.</p>}
  </div>
}

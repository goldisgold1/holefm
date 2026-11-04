import { Layers3 } from 'lucide-react'
import type { CSSProperties, ReactNode } from 'react'
import type { AreaProgress } from '@shared/contracts'

function number(value: number): string {
  return Math.max(0, Math.round(value)).toLocaleString()
}

export function AreaMasteryCards({ areas, compact = false }: { areas: AreaProgress[]; compact?: boolean }) {
  return <div className={`area-mastery-cards${compact ? ' is-compact' : ''}`}>
    {areas.map((area) => {
      const progress = area.requiredXp > 0 ? Math.max(0, Math.min(100, area.currentXp / area.requiredXp * 100)) : 0
      const remaining = Math.max(0, area.requiredXp - area.currentXp)
      return <article className="area-mastery-tile" key={area.id} style={{ '--area-color': area.color } as CSSProperties}>
        <header><div><i /><strong>{area.title}</strong></div><b>LV {area.level}</b></header>
        <div className="area-mastery-level-copy"><span><strong>{number(area.currentXp)}</strong> / {number(area.requiredXp)} XP</span><small>this level</small></div>
        <div className="area-mastery-progress" role="progressbar" aria-label={`${area.title} Level ${area.level} progress`} aria-valuemin={0} aria-valuemax={area.requiredXp} aria-valuenow={area.currentXp}><i style={{ width: `${progress}%` }} /></div>
        <footer><span>{number(remaining)} XP to LV {area.level + 1}</span><small>{number(area.totalXp)} lifetime · {area.metricIds.length} metric{area.metricIds.length === 1 ? '' : 's'}</small></footer>
      </article>
    })}
    {!areas.length && <p className="area-mastery-empty">No active Areas yet.</p>}
  </div>
}

export function AreaMasteryStrip({ areas, variant, action }: { areas: AreaProgress[]; variant: 'dashboard' | 'hud'; action?: ReactNode }) {
  return <section className={`area-mastery-strip area-mastery-strip--${variant}${variant === 'dashboard' ? ' card' : ''}`}>
    <header className="area-mastery-strip-header">
      <div><Layers3 size={14} /><span><b>Area mastery</b><strong>Where your verified XP is compounding.</strong></span></div>
      {action}
    </header>
    <AreaMasteryCards areas={areas} compact={variant === 'hud'} />
  </section>
}

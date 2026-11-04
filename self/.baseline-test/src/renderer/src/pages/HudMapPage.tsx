import { Map as MapIcon, X } from 'lucide-react'
import { TasksProjectsPlanner } from './TasksProjectsPage'
import { resolveScheme, useUiStore } from '../store'
import { closeHudWarMap } from '@shared/hud-window-actions'

export function HudMapPage() {
  const theme = resolveScheme(useUiStore((state) => state.scheme))
  return <div className="hud-map-window" data-ui-theme={theme}>
    <header className="hud-map-titlebar">
      <div><MapIcon size={17} /><strong>War Map</strong><small>Tasks, projects & goals</small></div>
      <button type="button" aria-label="Close Map and return to HUD" title="Back to HUD · Esc" onClick={closeHudWarMap}><X size={17} /></button>
    </header>
    <main><TasksProjectsPlanner overlay /></main>
  </div>
}

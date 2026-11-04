import { resolveScheme, useUiStore, WALLPAPERS, type AppDensity, type AppMotion, type AppScheme, type GodModeTheme } from '../store'

const schemes: Array<{ id: AppScheme; label: string }> = [
  { id: 'system', label: 'System' },
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' }
]
const densities: Array<{ id: AppDensity; label: string }> = [
  { id: 'compact', label: 'Compact' },
  { id: 'comfortable', label: 'Comfortable' },
  { id: 'spacious', label: 'Spacious' }
]
const motions: Array<{ id: AppMotion; label: string }> = [
  { id: 'full', label: 'Full' },
  { id: 'reduced', label: 'Reduced' }
]
const celebrations: Array<{ id: GodModeTheme; label: string }> = [
  { id: 'flame', label: 'Flame horns' },
  { id: 'cat', label: 'Cat ears' }
]

function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: Array<{ id: T; label: string }>; onChange: (value: T) => void }) {
  return (
    <div className="h-segmented" role="radiogroup" aria-label={label}>
      {options.map((option) => (
        <button key={option.id} type="button" role="radio" className="h-seg" aria-checked={option.id === value} onClick={() => onChange(option.id)}>{option.label}</button>
      ))}
    </div>
  )
}

/** HoleAI-style Preferences: theme, sidebar background, density, motion and celebration style. Saved per device. */
export function AppearancePreferences() {
  const scheme = useUiStore((state) => state.scheme)
  const setScheme = useUiStore((state) => state.setScheme)
  const wallpaper = useUiStore((state) => state.wallpaper)
  const setWallpaper = useUiStore((state) => state.setWallpaper)
  const density = useUiStore((state) => state.density)
  const setDensity = useUiStore((state) => state.setDensity)
  const motion = useUiStore((state) => state.motion)
  const setMotion = useUiStore((state) => state.setMotion)
  const godModeTheme = useUiStore((state) => state.godModeTheme)
  const setGodModeTheme = useUiStore((state) => state.setGodModeTheme)
  const resolved = resolveScheme(scheme)

  return (
    <section className="h-group" id="appearance">
      <h2 className="h-group-title">Appearance</h2>
      <div className="h-list">
        <div className="h-row">
          <div className="h-row-label"><b>Theme</b><span>Light, dark, or match your computer’s setting.</span></div>
          <div className="h-row-ctl"><Segmented label="Theme" value={scheme} options={schemes} onChange={setScheme} /></div>
        </div>
        <div className="h-row is-stacked">
          <div className="h-row-label"><b>Background</b><span>The gradient behind the sidebar. Each one has a light and a dark version, and switches with the theme.</span></div>
          <div className="h-swatches" role="radiogroup" aria-label="Background">
            {WALLPAPERS.map((option) => (
              <button key={option.id} type="button" role="radio" aria-checked={option.id === wallpaper}
                className={`h-swatch${option.id === wallpaper ? ' is-on' : ''}`} onClick={() => setWallpaper(option.id)}>
                <span className="h-swatch-art" aria-hidden="true">
                  <span style={{ background: `linear-gradient(to bottom, ${option[resolved][0]}, ${option[resolved][1]})` }} />
                  <span style={{ background: `linear-gradient(to bottom, ${option[resolved === 'dark' ? 'light' : 'dark'][0]}, ${option[resolved === 'dark' ? 'light' : 'dark'][1]})` }} />
                </span>
                <span className="h-swatch-name">{option.name}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="h-row">
          <div className="h-row-label"><b>Density</b><span>How much fits on screen in tables, cards and the War Map.</span></div>
          <div className="h-row-ctl"><Segmented label="Density" value={density} options={densities} onChange={setDensity} /></div>
        </div>
        <div className="h-row">
          <div className="h-row-label"><b>Motion</b><span>Reduced turns off animations and transitions.</span></div>
          <div className="h-row-ctl"><Segmented label="Motion" value={motion} options={motions} onChange={setMotion} /></div>
        </div>
        <div className="h-row">
          <div className="h-row-label"><b>God Mode & celebrations</b><span>The animation shown around God Mode sessions and completed goals.</span></div>
          <div className="h-row-ctl"><Segmented label="Celebration style" value={godModeTheme} options={celebrations} onChange={setGodModeTheme} /></div>
        </div>
      </div>
    </section>
  )
}

import type { HudMode } from '../shared/contracts.js'

export type HudWindowBounds = {
  x: number
  y: number
  width: number
  height: number
}

export type HudWindowGeometry = {
  width: number
  height: number
  minWidth: number
  minHeight: number
  maxWidth: number
  maxHeight: number
  resizable: boolean
}

export const HUD_WINDOW_SCALE_MIN = 0.85
export const HUD_WINDOW_SCALE_MAX = 1.35

export const HUD_WINDOW_GEOMETRY: Record<HudMode, HudWindowGeometry> = {
  // Timer mirrors a desktop menubar widget: one thin always-on-top strip.
  // Transient menus and completion prompts may grow its height, never width.
  timer: { width: 480, height: 40, minWidth: 480, minHeight: 40, maxWidth: 480, maxHeight: 620, resizable: false },
  // Compact stays fixed-width, but its programmatic height may grow to fit
  // enlarged HUD text and transient notices without exposing resize handles.
  compact: { width: 850, height: 66, minWidth: 850, minHeight: 54, maxWidth: 850, maxHeight: 900, resizable: false },
  goals: { width: 680, height: 290, minWidth: 560, minHeight: 110, maxWidth: 1100, maxHeight: 760, resizable: true },
  kpis: { width: 1000, height: 330, minWidth: 560, minHeight: 110, maxWidth: 1400, maxHeight: 840, resizable: true },
  expanded: { width: 480, height: 760, minWidth: 420, minHeight: 260, maxWidth: 900, maxHeight: 1050, resizable: true }
}

export function isHudMode(value: unknown): value is HudMode {
  return value === 'timer' || value === 'compact' || value === 'goals' || value === 'kpis' || value === 'expanded'
}

export function normalizeHudWindowScale(value: unknown, fallback = 1): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  return Math.max(HUD_WINDOW_SCALE_MIN, Math.min(HUD_WINDOW_SCALE_MAX, value))
}

export function scaledHudSize(mode: HudMode, windowScale: number): Pick<HudWindowBounds, 'width' | 'height'> {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  const scale = normalizeHudWindowScale(windowScale)
  const scaledWidth = Math.round(geometry.width * scale)
  const scaledHeight = Math.round(geometry.height * scale)
  return {
    width: geometry.resizable ? Math.max(geometry.minWidth, scaledWidth) : scaledWidth,
    height: geometry.resizable ? Math.max(geometry.minHeight, scaledHeight) : scaledHeight
  }
}

export function scaledHudLimits(mode: HudMode, windowScale: number): {
  minWidth: number
  minHeight: number
  maxWidth: number
  maxHeight: number
} {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  const scale = normalizeHudWindowScale(windowScale)
  if (mode === 'compact' || mode === 'timer') {
    const size = scaledHudSize(mode, scale)
    return {
      minWidth: size.width,
      minHeight: size.height,
      maxWidth: size.width,
      maxHeight: Math.max(size.height, Math.round(geometry.maxHeight * scale))
    }
  }
  if (!geometry.resizable) {
    const size = scaledHudSize(mode, scale)
    return { minWidth: size.width, minHeight: size.height, maxWidth: size.width, maxHeight: size.height }
  }
  return {
    minWidth: geometry.minWidth,
    minHeight: geometry.minHeight,
    maxWidth: Math.max(geometry.minWidth, Math.round(geometry.maxWidth * scale)),
    maxHeight: Math.max(geometry.minHeight, Math.round(geometry.maxHeight * scale))
  }
}

export function isHudContentMeasurement(value: unknown): value is { width: number; height: number } {
  if (!value || typeof value !== 'object') return false
  const candidate = value as { width?: unknown; height?: unknown }
  return typeof candidate.width === 'number' && Number.isFinite(candidate.width) && candidate.width > 0
    && typeof candidate.height === 'number' && Number.isFinite(candidate.height) && candidate.height > 0
}

export function fittedHudContentSize(
  mode: HudMode,
  windowScale: number,
  content: { width: number; height: number }
): Pick<HudWindowBounds, 'width' | 'height'> {
  if (!isHudContentMeasurement(content)) return scaledHudSize(mode, windowScale)
  const scale = normalizeHudWindowScale(windowScale)
  const limits = scaledHudLimits(mode, scale)
  if (mode === 'compact' || mode === 'timer') {
    return {
      width: limits.minWidth,
      height: Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(content.height * scale)))
    }
  }
  return {
    width: Math.max(limits.minWidth, Math.min(limits.maxWidth, Math.round(content.width * scale))),
    height: Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(content.height * scale)))
  }
}

export function fitHudBoundsFromTopRight(
  mode: HudMode,
  windowScale: number,
  content: { width: number; height: number },
  anchor: { right: number; top: number },
  workArea: HudWindowBounds
): HudWindowBounds {
  const size = fittedHudContentSize(mode, windowScale, content)
  return clampHudBoundsToWorkArea({
    x: Math.round(anchor.right - size.width),
    y: Math.round(anchor.top),
    ...size
  }, mode, windowScale, workArea)
}

export function hudBoundsFromTopRight(
  mode: HudMode,
  windowScale: number,
  anchor: { right: number; top: number }
): HudWindowBounds {
  const size = scaledHudSize(mode, windowScale)
  return {
    x: Math.round(anchor.right - size.width),
    y: Math.round(anchor.top),
    ...size
  }
}

export function clampHudBoundsToWorkArea(
  bounds: HudWindowBounds,
  mode: HudMode,
  windowScale: number,
  workArea: HudWindowBounds
): HudWindowBounds {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  const scaled = scaledHudSize(mode, windowScale)
  const limits = scaledHudLimits(mode, windowScale)
  const requestedWidth = geometry.resizable
    ? Math.max(limits.minWidth, Math.min(limits.maxWidth, Math.round(bounds.width)))
    : scaled.width
  const requestedHeight = geometry.resizable || mode === 'compact' || mode === 'timer'
    ? Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(bounds.height)))
    : scaled.height
  const width = Math.min(requestedWidth, workArea.width)
  const height = Math.min(requestedHeight, workArea.height)
  const maximumX = workArea.x + workArea.width - width
  const maximumY = workArea.y + workArea.height - height
  return {
    x: Math.min(Math.max(Math.round(bounds.x), workArea.x), maximumX),
    y: Math.min(Math.max(Math.round(bounds.y), workArea.y), maximumY),
    width,
    height
  }
}

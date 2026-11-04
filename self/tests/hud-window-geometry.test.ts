import { describe, expect, it } from 'vitest'
import {
  clampHudBoundsToWorkArea,
  fitHudBoundsFromTopRight,
  fittedHudContentSize,
  HUD_WINDOW_GEOMETRY,
  hudBoundsFromTopRight,
  isHudContentMeasurement,
  isHudMode,
  normalizeHudWindowScale,
  scaledHudLimits,
  scaledHudSize
} from '../src/main/hud-window-geometry.js'

describe('native HUD window geometry', () => {
  it('defines every HUD mode with the requested base and minimum geometry', () => {
    expect(HUD_WINDOW_GEOMETRY).toEqual({
      timer: { width: 480, height: 40, minWidth: 480, minHeight: 40, maxWidth: 480, maxHeight: 620, resizable: false },
      compact: { width: 850, height: 66, minWidth: 850, minHeight: 54, maxWidth: 850, maxHeight: 900, resizable: false },
      goals: { width: 680, height: 290, minWidth: 560, minHeight: 110, maxWidth: 1100, maxHeight: 760, resizable: true },
      kpis: { width: 1000, height: 330, minWidth: 560, minHeight: 110, maxWidth: 1400, maxHeight: 840, resizable: true },
      expanded: { width: 480, height: 760, minWidth: 420, minHeight: 260, maxWidth: 900, maxHeight: 1050, resizable: true }
    })
    expect(['timer', 'compact', 'goals', 'kpis', 'expanded'].every(isHudMode)).toBe(true)
    expect(isHudMode('overview')).toBe(false)
  })

  it('clamps scale and applies it to base dimensions without violating panel minimums', () => {
    expect(normalizeHudWindowScale(0.1)).toBe(0.85)
    expect(normalizeHudWindowScale(2)).toBe(1.35)
    expect(normalizeHudWindowScale(Number.NaN, 1.2)).toBe(1.2)
    expect(scaledHudSize('compact', 0.85)).toEqual({ width: 723, height: 56 })
    expect(scaledHudSize('timer', 1)).toEqual({ width: 480, height: 40 })
    expect(scaledHudSize('goals', 1.2)).toEqual({ width: 816, height: 348 })
    expect(scaledHudSize('kpis', 1.35)).toEqual({ width: 1350, height: 446 })
    expect(scaledHudSize('expanded', 0.85)).toEqual({ width: 420, height: 646 })
    expect(scaledHudLimits('kpis', 1.2)).toEqual({ minWidth: 560, minHeight: 110, maxWidth: 1680, maxHeight: 1008 })
    expect(scaledHudLimits('compact', 1.2)).toEqual({ minWidth: 1020, minHeight: 79, maxWidth: 1020, maxHeight: 1080 })
    expect(scaledHudLimits('timer', 1.2)).toEqual({ minWidth: 576, minHeight: 48, maxWidth: 576, maxHeight: 744 })
  })

  it('keeps the top-right anchor when a mode or scale changes', () => {
    expect(hudBoundsFromTopRight('goals', 1.2, { right: 1900, top: 64 })).toEqual({
      x: 1084,
      y: 64,
      width: 816,
      height: 348
    })
  })

  it('keeps compact width fixed, permits content-driven height, and clamps all bounds inside the work area', () => {
    const workArea = { x: -1280, y: 0, width: 1280, height: 720 }
    expect(clampHudBoundsToWorkArea(
      { x: -100, y: 700, width: 999, height: 999 },
      'compact',
      1,
      workArea
    )).toEqual({ x: -850, y: 0, width: 850, height: 720 })

    expect(clampHudBoundsToWorkArea(
      { x: -100, y: 700, width: 999, height: 61 },
      'compact',
      1,
      workArea
    )).toEqual({ x: -850, y: 654, width: 850, height: 66 })

    expect(clampHudBoundsToWorkArea(
      { x: -2000, y: -100, width: 400, height: 100 },
      'goals',
      1,
      workArea
    )).toEqual({ x: -1280, y: 0, width: 560, height: 110 })
  })

  it('shrinks safely when a display is smaller than a mode minimum', () => {
    expect(clampHudBoundsToWorkArea(
      { x: 100, y: 100, width: 680, height: 330 },
      'kpis',
      1,
      { x: 0, y: 0, width: 480, height: 200 }
    )).toEqual({ x: 0, y: 0, width: 480, height: 200 })
  })

  it('fits intrinsic content below the old fixed heights while enforcing safe mode limits', () => {
    expect(fittedHudContentSize('compact', 1.2, { width: 120, height: 20 })).toEqual({ width: 1020, height: 79 })
    expect(fittedHudContentSize('timer', 1, { width: 420, height: 240 })).toEqual({ width: 480, height: 240 })
    expect(fittedHudContentSize('compact', 1, { width: 680, height: 61 })).toEqual({ width: 850, height: 66 })
    expect(fittedHudContentSize('compact', 1.2, { width: 680, height: 61 })).toEqual({ width: 1020, height: 79 })
    expect(fittedHudContentSize('goals', 1, { width: 680, height: 158 })).toEqual({ width: 680, height: 158 })
    expect(fittedHudContentSize('kpis', 1, { width: 200, height: 40 })).toEqual({ width: 560, height: 110 })
    expect(fittedHudContentSize('expanded', 1, { width: 480, height: 388 })).toEqual({ width: 480, height: 388 })
    expect(fittedHudContentSize('expanded', 1, { width: 4000, height: 5000 })).toEqual({ width: 900, height: 1050 })
  })

  it('applies the HUD window scale once to normalized renderer measurements', () => {
    expect(fittedHudContentSize('goals', 1.2, { width: 680, height: 158 })).toEqual({ width: 816, height: 190 })
    expect(fittedHudContentSize('expanded', 0.85, { width: 480, height: 388 })).toEqual({ width: 420, height: 330 })
  })

  it('preserves the top-right anchor while fitting and then clamps to the work area', () => {
    expect(fitHudBoundsFromTopRight(
      'kpis',
      1,
      { width: 680, height: 176 },
      { right: 1900, top: 64 },
      { x: 0, y: 0, width: 1920, height: 1040 }
    )).toEqual({ x: 1220, y: 64, width: 680, height: 176 })

    expect(fitHudBoundsFromTopRight(
      'expanded',
      1,
      { width: 900, height: 1050 },
      { right: 450, top: 700 },
      { x: 0, y: 0, width: 800, height: 600 }
    )).toEqual({ x: 0, y: 0, width: 800, height: 600 })
  })

  it('rejects missing, non-finite, and non-positive renderer measurements', () => {
    expect(isHudContentMeasurement({ width: 680, height: 158 })).toBe(true)
    expect(isHudContentMeasurement({ width: 0, height: 158 })).toBe(false)
    expect(isHudContentMeasurement({ width: 680, height: Number.NaN })).toBe(false)
    expect(isHudContentMeasurement(null)).toBe(false)
  })
})

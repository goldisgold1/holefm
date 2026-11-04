import { describe, expect, it } from 'vitest'
import {
  DEFAULT_HUD_DAY_END_TIME,
  DEFAULT_HUD_DAY_START_TIME,
  hudAgendaWindow,
  normalizeHudDayTime
} from '../src/shared/hud-day-window.js'

describe('HUD agenda day window', () => {
  it('accepts canonical 24-hour times and rejects malformed or out-of-range values', () => {
    expect(normalizeHudDayTime('00:00', DEFAULT_HUD_DAY_START_TIME)).toBe('00:00')
    expect(normalizeHudDayTime('23:59', DEFAULT_HUD_DAY_END_TIME)).toBe('23:59')
    expect(normalizeHudDayTime('7:30', DEFAULT_HUD_DAY_START_TIME)).toBe('06:00')
    expect(normalizeHudDayTime('24:00', DEFAULT_HUD_DAY_END_TIME)).toBe('23:00')
    expect(normalizeHudDayTime(null, DEFAULT_HUD_DAY_END_TIME)).toBe('23:00')
  })

  it('builds same-day boundaries in the configured timezone rather than host UTC', () => {
    const window = hudAgendaWindow(
      new Date('2026-08-24T07:45:00.000Z'),
      'Asia/Bangkok',
      '06:00',
      '23:00'
    )

    expect(window.date).toBe('2026-08-24')
    expect(window.start.toISOString()).toBe('2026-08-23T23:00:00.000Z')
    expect(window.end.toISOString()).toBe('2026-08-24T16:00:00.000Z')
    expect(window.rollover.toISOString()).toBe('2026-08-24T17:00:00.000Z')
  })

  it('keeps early-morning events in the operational day that began the night before', () => {
    const beforeOvernightEnd = hudAgendaWindow(
      new Date('2026-08-24T18:00:00.000Z'),
      'Asia/Bangkok',
      '22:00',
      '02:00'
    )
    expect(beforeOvernightEnd.date).toBe('2026-08-24')
    expect(beforeOvernightEnd.start.toISOString()).toBe('2026-08-24T15:00:00.000Z')
    expect(beforeOvernightEnd.end.toISOString()).toBe('2026-08-24T19:00:00.000Z')

    const afterOvernightEnd = hudAgendaWindow(
      new Date('2026-08-24T20:00:00.000Z'),
      'Asia/Bangkok',
      '22:00',
      '02:00'
    )
    expect(afterOvernightEnd.date).toBe('2026-08-25')
    expect(afterOvernightEnd.start.toISOString()).toBe('2026-08-25T15:00:00.000Z')
    expect(afterOvernightEnd.end.toISOString()).toBe('2026-08-25T19:00:00.000Z')
  })

  it('treats equal bounds as a full 24-hour operational day', () => {
    const window = hudAgendaWindow(
      new Date('2026-08-24T07:45:00.000Z'),
      'Asia/Bangkok',
      '00:00',
      '00:00'
    )

    expect(window.date).toBe('2026-08-24')
    expect(window.start.toISOString()).toBe('2026-08-23T17:00:00.000Z')
    expect(window.end.toISOString()).toBe('2026-08-24T17:00:00.000Z')
  })
})

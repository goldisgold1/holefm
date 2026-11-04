export const RESISTANCE_TYPES = [
  'fear',
  'instant_gratification',
  'doubt',
  'anxiety',
  'rationalisation',
  'learning',
  'research',
  'comfort',
  'perfection',
  'waiting',
  'justifying',
  'warped_priority',
  'distraction',
  'support',
  'vulnerability',
  'addiction',
  'criticism',
  'denial',
  'drama',
  'procrastination',
  'self_love',
  'self_loathing',
  'identity_trap',
  'routine',
  'entitlement',
  'judging',
  'burnout',
  'opinions',
  'uncertainty',
  'pain_avoidance'
] as const

export type ResistanceType = (typeof RESISTANCE_TYPES)[number]

export function isResistanceType(value: unknown): value is ResistanceType {
  return typeof value === 'string' && (RESISTANCE_TYPES as readonly string[]).includes(value)
}

export function resistanceTypeLabel(value: ResistanceType | string): string {
  return String(value)
    .split('_')
    .filter(Boolean)
    .map((part) => `${part.charAt(0).toUpperCase()}${part.slice(1)}`)
    .join(' ')
}

import type { UniversalGodModeExitChallenge } from '@shared/contracts'

const PASSWORD_GROUPS = [
  'ABCDEFGHJKLMNPQRSTUVWXYZ',
  'abcdefghijkmnopqrstuvwxyz',
  '23456789',
  '!@#$%&*+-=?'
] as const
const PASSWORD_ALPHABET = PASSWORD_GROUPS.join('')

function randomIndex(limit: number): number {
  const value = new Uint32Array(1)
  crypto.getRandomValues(value)
  return value[0]! % limit
}

export function generateGodModePassword(length = 20): string {
  const characters = PASSWORD_GROUPS.map((group) => group[randomIndex(group.length)])
  while (characters.length < length) characters.push(PASSWORD_ALPHABET[randomIndex(PASSWORD_ALPHABET.length)])
  for (let index = characters.length - 1; index > 0; index -= 1) {
    const swap = randomIndex(index + 1)
    ;[characters[index], characters[swap]] = [characters[swap], characters[index]]
  }
  return characters.join('')
}

export function godModeReflectionSentenceCount(value: string): number {
  return value
    .trim()
    .split(/(?<=[.!?])(?:\s+|$)/)
    .filter((sentence) => sentence.replace(/\s+/g, ' ').trim().length >= 12)
    .length
}

export function godModeExitReady(difficulty: 1 | 2 | 3, confirmation: string, reflection: string, password: string): boolean {
  if (difficulty === 1) return confirmation.trim().toUpperCase() === 'GIVE UP'
  if (godModeReflectionSentenceCount(reflection) < 10) return false
  return difficulty !== 3 || password.length === 20
}

export function godModeExitChallenge(difficulty: 1 | 2 | 3, confirmation: string, reflection: string, password: string): UniversalGodModeExitChallenge {
  if (difficulty === 1) return { confirmation }
  if (difficulty === 2) return { reflection }
  return { reflection, password }
}

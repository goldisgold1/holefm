import { createContext, useContext } from 'react'
import type { OrgRole, ServerStatus } from './server-api'

export type ServerSession = {
  status: ServerStatus
  refresh: () => Promise<ServerStatus>
  signOut: () => Promise<void>
}

export const ServerSessionContext = createContext<ServerSession | null>(null)

/** The signed-in account and organization when running against a server; null in the desktop app. */
export function useServerSession(): ServerSession | null {
  return useContext(ServerSessionContext)
}

export function inviteCodeFromHash(): string | undefined {
  const match = /^#\/join\/([A-Za-z0-9-]{20,40})/.exec(window.location.hash)
  return match?.[1]
}

export const ROLE_LABEL: Record<OrgRole, string> = { owner: 'Owner', admin: 'Admin', member: 'Member' }

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts.at(-1)![0] : parts[0]?.[1] ?? '')).toUpperCase() || '?'
}

/** A stable avatar color per name, from HoleAI's avatar palette. */
export function avatarColor(seed: string): string {
  // Deeper shades so white initials stay readable (3:1 or better).
  const palette = ['#2563eb', '#7c3aed', '#db2777', '#c2410c', '#047857', '#0e7490', '#dc2626', '#4f46e5']
  let hash = 0
  for (const character of seed) hash = (hash * 31 + character.charCodeAt(0)) >>> 0
  return palette[hash % palette.length]!
}

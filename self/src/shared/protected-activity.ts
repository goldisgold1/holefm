const PROTECTED_ACTIVITY_EXECUTABLES = new Set([
  'transcendenceos.exe',
  'hole.fm.exe',
  'electron.exe',
  'activitywatch.exe',
  'activitywatch-ui.exe',
  'aw-qt.exe',
  'aw-server.exe',
  'aw-watcher-afk.exe',
  'aw-watcher-window.exe'
])

/**
 * Tracking infrastructure and TranscendenceOS itself must never be treated as
 * a user distraction. Rules remain user-configurable for ordinary apps, but a
 * broad title/app rule cannot close the tracker that enforces GOD MODE.
 */
export function isProtectedActivityApp(app: string): boolean {
  const executable = [...app].filter((character) => {
    const code = character.charCodeAt(0)
    return code >= 32 && code !== 127
  }).join('').trim().toLocaleLowerCase()
  return PROTECTED_ACTIVITY_EXECUTABLES.has(executable)
}

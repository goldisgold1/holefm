import { randomUUID } from 'node:crypto'
import { existsSync, statSync } from 'node:fs'
import { basename, extname, resolve } from 'node:path'
import type { SoundtrackState, SoundtrackTrack } from '../shared/contracts.js'
import type { AppDatabase } from './database.js'

const LIBRARY_KEY = 'soundtrack_library_v1'
const PLAYER_KEY = 'soundtrack_player_v1'

type StoredSoundtrack = Omit<SoundtrackTrack, 'available' | 'streamUrl'> & { sourcePath: string }
type StoredPlayer = { currentTrackId?: string; volume: number }

function parseJson<T>(value: string | undefined, fallback: T): T {
  try { return value ? JSON.parse(value) as T : fallback } catch { return fallback }
}

function cleanVolume(value: unknown): number {
  const numeric = Number(value)
  return Number.isFinite(numeric) ? Math.max(0, Math.min(1, numeric)) : 0.65
}

export class SoundtrackService {
  private tracks: StoredSoundtrack[]
  private currentTrackId?: string
  private volume: number
  private playing = false

  constructor(
    private readonly database: AppDatabase,
    private readonly onChanged: (state: SoundtrackState) => void,
    private readonly streamUrl: (trackId: string) => string = (trackId) => `transcendence-media://track/${encodeURIComponent(trackId)}`
  ) {
    this.tracks = parseJson<StoredSoundtrack[]>(database.getSetting(LIBRARY_KEY), [])
      .filter((track) => track && typeof track.id === 'string' && typeof track.sourcePath === 'string')
      .filter((track) => extname(track.sourcePath).toLowerCase() === '.mp3')
    const player = parseJson<StoredPlayer>(database.getSetting(PLAYER_KEY), { volume: 0.65 })
    this.currentTrackId = this.tracks.some((track) => track.id === player.currentTrackId)
      ? player.currentTrackId
      : this.tracks.find((track) => existsSync(track.sourcePath))?.id
    this.volume = cleanVolume(player.volume)
    this.persist()
  }

  state(): SoundtrackState {
    return {
      tracks: this.tracks.map((track) => ({
        id: track.id,
        title: track.title,
        fileName: track.fileName,
        addedAt: track.addedAt,
        available: existsSync(track.sourcePath),
        streamUrl: this.streamUrl(track.id)
      })),
      currentTrackId: this.currentTrackId,
      playing: this.playing,
      volume: this.volume
    }
  }

  importFiles(filePaths: string[]): SoundtrackState {
    const knownPaths = new Set(this.tracks.map((track) => resolve(track.sourcePath).toLocaleLowerCase()))
    for (const inputPath of filePaths) {
      const sourcePath = resolve(String(inputPath ?? ''))
      if (extname(sourcePath).toLowerCase() !== '.mp3' || !existsSync(sourcePath)) continue
      try { if (!statSync(sourcePath).isFile()) continue } catch { continue }
      const comparable = sourcePath.toLocaleLowerCase()
      if (knownPaths.has(comparable)) continue
      const fileName = basename(sourcePath)
      this.tracks.push({
        id: randomUUID(),
        title: basename(fileName, extname(fileName)),
        fileName,
        sourcePath,
        addedAt: new Date().toISOString()
      })
      knownPaths.add(comparable)
    }
    if (!this.currentTrackId) this.currentTrackId = this.availableTracks()[0]?.id
    this.persistAndNotify()
    return this.state()
  }

  remove(trackId: string): SoundtrackState {
    const index = this.tracks.findIndex((track) => track.id === trackId)
    if (index < 0) return this.state()
    const wasCurrent = this.currentTrackId === trackId
    this.tracks.splice(index, 1)
    if (wasCurrent) {
      const available = this.availableTracks()
      this.currentTrackId = available[index % Math.max(1, available.length)]?.id ?? available[0]?.id
      if (!this.currentTrackId) this.playing = false
    }
    this.persistAndNotify()
    return this.state()
  }

  select(trackId: string, play = true): SoundtrackState {
    const track = this.tracks.find((item) => item.id === trackId && existsSync(item.sourcePath))
    if (!track) throw new Error('That MP3 is unavailable. Re-add it from Settings if the file moved.')
    this.currentTrackId = track.id
    this.playing = play
    this.persistAndNotify()
    return this.state()
  }

  setPlaying(playing: boolean): SoundtrackState {
    if (playing) {
      const current = this.tracks.find((track) => track.id === this.currentTrackId && existsSync(track.sourcePath))
      this.currentTrackId = current?.id ?? this.availableTracks()[0]?.id
      if (!this.currentTrackId) throw new Error('Add an MP3 in Settings first.')
    }
    this.playing = playing
    this.persistAndNotify()
    return this.state()
  }

  setVolume(volume: number): SoundtrackState {
    this.volume = cleanVolume(volume)
    this.persistAndNotify()
    return this.state()
  }

  next(): SoundtrackState {
    return this.move(1)
  }

  previous(): SoundtrackState {
    return this.move(-1)
  }

  mediaPath(trackId: string): string | undefined {
    const track = this.tracks.find((item) => item.id === trackId)
    if (!track || !existsSync(track.sourcePath)) return undefined
    try { return statSync(track.sourcePath).isFile() ? track.sourcePath : undefined } catch { return undefined }
  }

  private move(direction: 1 | -1): SoundtrackState {
    const available = this.availableTracks()
    if (!available.length) {
      this.currentTrackId = undefined
      this.playing = false
      this.persistAndNotify()
      return this.state()
    }
    const currentIndex = available.findIndex((track) => track.id === this.currentTrackId)
    const startIndex = currentIndex < 0 ? (direction === 1 ? -1 : 0) : currentIndex
    this.currentTrackId = available[(startIndex + direction + available.length) % available.length]!.id
    this.persistAndNotify()
    return this.state()
  }

  private availableTracks(): StoredSoundtrack[] {
    return this.tracks.filter((track) => existsSync(track.sourcePath))
  }

  private persist(): void {
    this.database.setSetting(LIBRARY_KEY, JSON.stringify(this.tracks))
    this.database.setSetting(PLAYER_KEY, JSON.stringify({ currentTrackId: this.currentTrackId, volume: this.volume }))
  }

  private persistAndNotify(): void {
    this.persist()
    this.onChanged(this.state())
  }
}

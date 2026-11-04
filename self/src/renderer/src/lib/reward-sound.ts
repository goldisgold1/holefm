/**
 * One compact RPG pickup cue for a verified progression event. XP and Coins
 * intentionally share this single sound so a reward never produces two alerts.
 */
export function playRewardEarnedSound(): void {
  const AudioContextClass = window.AudioContext
  if (!AudioContextClass) return

  try {
    const context = new AudioContextClass()
    const start = context.currentTime
    const master = context.createGain()
    master.gain.setValueAtTime(0.0001, start)
    master.gain.exponentialRampToValueAtTime(0.105, start + 0.018)
    master.gain.setValueAtTime(0.105, start + 0.25)
    master.gain.exponentialRampToValueAtTime(0.0001, start + 0.72)
    master.connect(context.destination)

    // A fast rising chord communicates XP gain while remaining part of one cue.
    const notes = [659.25, 880, 1174.66]
    notes.forEach((frequency, index) => {
      const noteStart = start + index * 0.07
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.type = index === notes.length - 1 ? 'sine' : 'triangle'
      oscillator.frequency.setValueAtTime(frequency, noteStart)
      oscillator.frequency.exponentialRampToValueAtTime(frequency * 1.025, noteStart + 0.18)
      gain.gain.setValueAtTime(0.0001, noteStart)
      gain.gain.exponentialRampToValueAtTime(index === notes.length - 1 ? 0.32 : 0.24, noteStart + 0.012)
      gain.gain.exponentialRampToValueAtTime(0.0001, noteStart + 0.22)
      oscillator.connect(gain).connect(master)
      oscillator.start(noteStart)
      oscillator.stop(noteStart + 0.24)
    })

    // Two overlapping overtones give the same pickup a restrained coin sparkle.
    ;[1760, 2637.02].forEach((frequency, index) => {
      const pingStart = start + 0.17
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.type = 'sine'
      oscillator.frequency.setValueAtTime(frequency, pingStart)
      oscillator.frequency.exponentialRampToValueAtTime(frequency * 0.97, pingStart + 0.42)
      gain.gain.setValueAtTime(0.0001, pingStart)
      gain.gain.exponentialRampToValueAtTime(index === 0 ? 0.28 : 0.16, pingStart + 0.008)
      gain.gain.exponentialRampToValueAtTime(0.0001, pingStart + 0.46)
      oscillator.connect(gain).connect(master)
      oscillator.start(pingStart)
      oscillator.stop(pingStart + 0.48)
    })

    void context.resume().catch(() => undefined)
    window.setTimeout(() => { void context.close().catch(() => undefined) }, 900)
  } catch {
    // Audio feedback must never interfere with earning or displaying a reward.
  }
}

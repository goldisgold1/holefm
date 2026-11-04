import { useEffect, useRef, useState } from 'react'
import fireOverlay from '../assets/celebrations/completion-fire-v1.png'
import nekoLeft from '../assets/celebrations/completion-neko-left-v1.png'
import nekoRight from '../assets/celebrations/completion-neko-right-v1.png'

export type CompletionTarget = {
  key: string
  label: string
  completion: number | null | undefined
}

function playCompletionSound(theme: 'flame' | 'cat'): () => void {
  const AudioContextClass = window.AudioContext
  if (!AudioContextClass) return () => undefined
  const context = new AudioContextClass()
  const output = context.createGain()
  output.gain.setValueAtTime(0.0001, context.currentTime)
  output.gain.exponentialRampToValueAtTime(theme === 'cat' ? 0.19 : 0.13, context.currentTime + 0.025)
  output.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + (theme === 'cat' ? 1.05 : 2.25))
  output.connect(context.destination)

  if (theme === 'cat') {
    const voice = context.createOscillator()
    const warmth = context.createOscillator()
    const voiceGain = context.createGain()
    const warmthGain = context.createGain()
    voice.type = 'triangle'
    warmth.type = 'sine'
    voice.frequency.setValueAtTime(690, context.currentTime)
    voice.frequency.exponentialRampToValueAtTime(920, context.currentTime + 0.19)
    voice.frequency.exponentialRampToValueAtTime(525, context.currentTime + 0.78)
    warmth.frequency.setValueAtTime(345, context.currentTime)
    warmth.frequency.exponentialRampToValueAtTime(460, context.currentTime + 0.19)
    warmth.frequency.exponentialRampToValueAtTime(265, context.currentTime + 0.78)
    voiceGain.gain.setValueAtTime(0.0001, context.currentTime)
    voiceGain.gain.exponentialRampToValueAtTime(0.52, context.currentTime + 0.04)
    voiceGain.gain.setValueAtTime(0.44, context.currentTime + 0.42)
    voiceGain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.92)
    warmthGain.gain.setValueAtTime(0.0001, context.currentTime)
    warmthGain.gain.exponentialRampToValueAtTime(0.2, context.currentTime + 0.05)
    warmthGain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.82)
    voice.connect(voiceGain).connect(output)
    warmth.connect(warmthGain).connect(output)
    voice.start()
    warmth.start()
    voice.stop(context.currentTime + 0.95)
    warmth.stop(context.currentTime + 0.85)
  } else {
    const duration = 2.35
    const buffer = context.createBuffer(1, Math.ceil(context.sampleRate * duration), context.sampleRate)
    const data = buffer.getChannelData(0)
    let rolling = 0
    for (let index = 0; index < data.length; index += 1) {
      const white = Math.random() * 2 - 1
      rolling = rolling * 0.955 + white * 0.045
      const crackle = Math.random() > 0.997 ? (Math.random() * 1.7) : 0
      data[index] = Math.max(-1, Math.min(1, rolling * 2.8 + crackle))
    }
    const source = context.createBufferSource()
    const lowPass = context.createBiquadFilter()
    const presence = context.createBiquadFilter()
    source.buffer = buffer
    lowPass.type = 'lowpass'
    lowPass.frequency.value = 1850
    lowPass.Q.value = 0.45
    presence.type = 'peaking'
    presence.frequency.value = 620
    presence.Q.value = 0.7
    presence.gain.value = 5
    source.connect(lowPass).connect(presence).connect(output)
    source.start()
    source.stop(context.currentTime + duration)
  }

  void context.resume()
  return () => { void context.close() }
}

export function CompletionCelebration({ burstKey, label, theme = 'flame' }: { burstKey: string; label?: string; theme?: 'flame' | 'cat' }) {
  if (!burstKey) return null
  return <div className="completion-celebration" data-celebration-theme={theme} key={burstKey} aria-live="polite" aria-atomic="true">
    <div className="completion-fire-celebration" aria-hidden="true"><img src={fireOverlay} alt="" /></div>
    <div className="completion-neko-celebration" aria-hidden="true">
      <img className="completion-neko-side is-left" src={nekoLeft} alt="" />
      <img className="completion-neko-side is-right" src={nekoRight} alt="" />
    </div>
    {label && <div className="completion-celebration-label"><em>Goal breached</em><strong>100%</strong><span>{label}</span></div>}
  </div>
}

export function CompletionCelebrationOverlayPage() {
  const hashQuery = window.location.hash.includes('?') ? window.location.hash.slice(window.location.hash.indexOf('?') + 1) : ''
  const parameters = new URLSearchParams(hashQuery)
  const label = parameters.get('label')?.slice(0, 180) || 'Goal completed'
  const theme = parameters.get('theme') === 'cat' ? 'cat' : 'flame'
  const [fallbackBurstKey] = useState(() => String(Date.now()))
  const burstKey = parameters.get('nonce') || fallbackBurstKey

  useEffect(() => {
    document.documentElement.classList.add('celebration-overlay-document')
    const stopSound = playCompletionSound(theme)
    return () => {
      stopSound()
      document.documentElement.classList.remove('celebration-overlay-document')
    }
  }, [burstKey, theme])

  return <main className="celebration-overlay-page">
    <CompletionCelebration burstKey={burstKey} label={label} theme={theme} />
  </main>
}

// This module intentionally co-locates the overlay component and its tiny
// renderer hook because they share the same celebration contract and assets.
// eslint-disable-next-line react-refresh/only-export-components
export function useCompletionCelebration(targets: CompletionTarget[]): {
  burstKey: string
  label?: string
  celebrate: (label: string) => void
} {
  const previousRef = useRef<Map<string, number> | undefined>(undefined)
  const timeoutRef = useRef<number | undefined>(undefined)
  const [burst, setBurst] = useState<{ key: string; label?: string }>({ key: '' })

  const celebrate = (label: string): void => {
    if (timeoutRef.current) window.clearTimeout(timeoutRef.current)
    setBurst({ key: `${Date.now()}_${Math.random()}`, label })
    timeoutRef.current = window.setTimeout(() => setBurst({ key: '' }), 2_300)
  }

  useEffect(() => {
    const next = new Map(targets.map((target) => [target.key, Math.max(0, Number(target.completion) || 0)]))
    const previous = previousRef.current
    previousRef.current = next
    if (!previous || previous.size === 0) return
    const completed = targets.filter((target) => (previous.get(target.key) ?? 0) < 100 && (next.get(target.key) ?? 0) >= 100)
    const firstCompleted = completed[0]
    if (firstCompleted) celebrate(completed.length === 1 ? firstCompleted.label : `${completed.length} goals completed`)
  // Each renderer builds a fresh target array from the latest authoritative snapshot.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targets.map((target) => `${target.key}:${Math.max(0, Number(target.completion) || 0)}`).join('|')])

  useEffect(() => () => { if (timeoutRef.current) window.clearTimeout(timeoutRef.current) }, [])

  return { burstKey: burst.key, label: burst.label, celebrate }
}

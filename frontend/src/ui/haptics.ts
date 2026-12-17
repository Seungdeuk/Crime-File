import { loadPrefs } from '../api/session.ts'

export type FeedbackKind = 'found' | 'done' | 'round' | 'reveal' | 'error'

const BUZZ: Record<FeedbackKind, number[]> = { found: [30, 60, 30], done: [20], round: [40], reveal: [60, 80, 120], error: [80, 60, 80] }
/** 효과음은 음원 파일 없이 짧은 음 두세 개로 만든다 (Hz). */
const TONES: Record<FeedbackKind, number[]> = { found: [660, 880], done: [520], round: [440, 550], reveal: [220, 165, 110], error: [200, 160] }

export const canVibrate = (): boolean => typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function'

let audio: AudioContext | null = null
function context(): AudioContext | null {
  if (typeof window === 'undefined' || typeof window.AudioContext !== 'function') return null
  audio ??= new window.AudioContext()
  return audio
}

/** 브라우저는 터치 뒤에만 소리를 허용한다. 설정을 켤 때와 화면을 처음 누를 때 부른다. */
export function unlockSound(): void {
  if (loadPrefs().sound) void context()?.resume().catch(() => {})
}
if (typeof document !== 'undefined') document.addEventListener('pointerdown', unlockSound, { once: true })

function beep(kind: FeedbackKind): void {
  const ctx = context()
  if (!ctx || ctx.state !== 'running') return
  TONES[kind].forEach((hz, i) => {
    const at = ctx.currentTime + i * 0.11
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.frequency.value = hz
    gain.gain.setValueAtTime(0.08, at)
    gain.gain.exponentialRampToValueAtTime(0.001, at + 0.1)
    osc.connect(gain).connect(ctx.destination)
    osc.start(at)
    osc.stop(at + 0.11)
  })
}

/** 진동(지원 기기만. iPhone Safari 는 지원하지 않는다)과 효과음. 둘 다 장식이며 실패해도 무시한다. */
export function feedback(kind: FeedbackKind): void {
  const prefs = loadPrefs()
  try {
    // 아직 한 번도 누르지 않은 화면에서는 브라우저가 진동을 막으므로 부르지 않는다.
    if (prefs.vibrate && canVibrate() && navigator.userActivation?.hasBeenActive !== false) navigator.vibrate(BUZZ[kind])
    if (prefs.sound) beep(kind)
  } catch {
    /* 지원하지 않는 환경 */
  }
}

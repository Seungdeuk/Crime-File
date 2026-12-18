// Token storage per room code. Never log these values.
import { clearImageCache } from '../components/imageCache.ts'

export interface StoredSession {
  token: string
  playerId: string
  seatNo: number
}

const key = (code: string) => `crimefile:${code.toUpperCase()}`

export function loadSession(code: string): StoredSession | null {
  try {
    const raw = localStorage.getItem(key(code))
    if (!raw) return null
    const v: unknown = JSON.parse(raw)
    if (
      typeof v === 'object' &&
      v !== null &&
      typeof (v as StoredSession).token === 'string' &&
      typeof (v as StoredSession).playerId === 'string'
    ) {
      const s = v as StoredSession
      return { token: s.token, playerId: s.playerId, seatNo: Number(s.seatNo) || 0 }
    }
  } catch {
    // ignore corrupt storage
  }
  return null
}

export function saveSession(code: string, s: StoredSession): void {
  // 같은 방의 토큰이 바뀌면(복구·다시 참가) 이전 토큰으로 받은 이미지를 버린다.
  const prev = loadSession(code)
  if (prev && prev.token !== s.token) clearImageCache()
  const { token, playerId, seatNo } = s
  localStorage.setItem(key(code), JSON.stringify({ token, playerId, seatNo, at: Date.now() }))
}

/** 이 방에 마지막으로 들어간 시각을 갱신한다 ('이어하기' 에서 최근 방을 고르기 위함). */
export function touchSession(code: string): void {
  const s = loadSession(code)
  if (s) saveSession(code, s)
}

/** 저장된 입장 정보가 있는 방 가운데 가장 최근에 들어간 방 코드. */
export function recentRoomCode(): string | null {
  let best: { code: string; at: number } | null = null
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const code = /^crimefile:([A-Z0-9]{4,12})$/.exec(localStorage.key(i) ?? '')?.[1]
      if (!code || !loadSession(code)) continue
      const at = Number((JSON.parse(localStorage.getItem(key(code)) ?? '{}') as { at?: unknown }).at) || 0
      if (!best || at > best.at) best = { code, at }
    }
  } catch {
    return null
  }
  return best?.code ?? null
}

export function clearSession(code: string): void {
  localStorage.removeItem(key(code))
  clearImageCache()
}

/** 대기실 안내를 이 기기에서 한 번 봤는지. 저장소를 쓸 수 없으면 매번 보여 준다. (키는 방 코드 형식과 겹치지 않는다.) */
const TUTORIAL_KEY = 'crimefile:tutorial-seen'

export function tutorialSeen(): boolean {
  try {
    return localStorage.getItem(TUTORIAL_KEY) === '1'
  } catch {
    return false
  }
}

export function markTutorialSeen(): void {
  try {
    localStorage.setItem(TUTORIAL_KEY, '1')
  } catch {
    // 저장하지 못해도 안내를 닫는 데는 지장이 없다
  }
}

/** 이 기기의 소리·진동 설정. 효과음은 기본 꺼짐. */
export interface Prefs {
  sound: boolean
  vibrate: boolean
}
const PREFS_KEY = 'crimefile:prefs'

export function loadPrefs(): Prefs {
  try {
    const v = JSON.parse(localStorage.getItem(PREFS_KEY) ?? '{}') as Partial<Prefs>
    return { sound: v.sound === true, vibrate: v.vibrate !== false }
  } catch {
    return { sound: false, vibrate: true }
  }
}

export function savePrefs(p: Prefs): void {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(p))
  } catch {
    // 저장하지 못하면 이번 화면에서만 적용되지 않는다
  }
}

/** "글로 조사하기": 장소 그림 대신 살펴볼 곳 목록을 쓰는 이 기기의 설정. 기본 꺼짐. */
const TEXT_INVESTIGATE_KEY = 'crimefile:text-investigate'

export function loadTextInvestigate(): boolean {
  try {
    return localStorage.getItem(TEXT_INVESTIGATE_KEY) === '1'
  } catch {
    return false
  }
}

export function saveTextInvestigate(on: boolean): void {
  try {
    localStorage.setItem(TEXT_INVESTIGATE_KEY, on ? '1' : '0')
  } catch {
    // 저장하지 못하면 이번 화면에서만 적용된다
  }
}

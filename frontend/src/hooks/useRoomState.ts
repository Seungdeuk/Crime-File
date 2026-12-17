import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, get } from '../api/client.ts'
import type { StateDTO } from '../api/types.ts'

/** connecting: 처음 연결을 확인하는 중(끊김이 아님). reconnecting: 연결됐다가 끊겨 다시 연결 중. */
export type ConnStatus = 'connecting' | 'connected' | 'reconnecting' | 'polling'
/** 방 상태를 아직 못 받았거나 방 자체가 사라졌을 때 Room 이 ErrorScreen 으로 보여 줄 사유. */
export type RoomLoadError = 'room_not_found' | 'room_expired' | 'offline' | 'reconnecting'

const POLL_MS = 3000
const BACKOFF_MIN = 1000
const BACKOFF_MAX = 10000
// 서버는 25초마다 ping 을 보낸다. 이 시간 동안 아무 메시지도 없으면 끊어진 소켓으로 보고 새로 연결한다.
const STALE_MS = 60000
const STALE_CHECK_MS = 10000
// 웹소켓이 이 시간 안에 열리지 않으면 기다리지 않고 폴링을 병행한다 (웹소켓이 막힌 망에서 15초 넘게 빈 화면이 되지 않도록).
export const CONNECT_GRACE_MS = 4000
/** 네트워크 실패가 이 횟수 이상 연속되면 '오프라인' 으로 안내한다. */
export const OFFLINE_AFTER = 3

function parseServerMessage(raw: unknown): { type: 'state'; payload: StateDTO } | { type: 'ping' } | null {
  if (typeof raw !== 'string') return null
  let v: unknown
  try {
    v = JSON.parse(raw)
  } catch {
    return null
  }
  if (typeof v !== 'object' || v === null) return null
  const t = (v as { type?: unknown }).type
  if (t === 'ping') return { type: 'ping' }
  if (t === 'state') {
    const p = (v as { payload?: unknown }).payload
    if (typeof p === 'object' && p !== null && typeof (p as StateDTO).version === 'number') {
      return { type: 'state', payload: p as StateDTO }
    }
  }
  return null
}

export interface RoomStateHook {
  state: StateDTO | null
  status: ConnStatus
  /** serverTime - Date.now() at the last received state (ms). */
  clockOffset: number
  refresh: () => void
  applyState: (s: StateDTO) => void
  /** 방을 못 찾음·만료(치명적, 폴링 중단) 또는 아직 상태가 없을 때의 네트워크 실패. null 이면 정상. */
  loadError: RoomLoadError | null
  /** loadError 를 지우고 연결을 처음부터 다시 시도한다. */
  retry: () => void
}

export function useRoomState(code: string, token: string, onAuthLost: () => void): RoomStateHook {
  const [state, setState] = useState<StateDTO | null>(null)
  const [status, setStatus] = useState<ConnStatus>('connecting')
  const [loadError, setLoadError] = useState<RoomLoadError | null>(null)
  const [epoch, setEpoch] = useState(0)
  const [clockOffset, setClockOffset] = useState(0)
  const authLostRef = useRef(onAuthLost)
  const pollOnceRef = useRef<() => void>(() => {})

  useEffect(() => {
    authLostRef.current = onAuthLost
  }, [onAuthLost])

  const applyState = useCallback((s: StateDTO) => {
    setState((prev) => (prev && s.version < prev.version ? prev : s))
    setClockOffset(s.serverTime - Date.now())
  }, [])

  useEffect(() => {
    let stopped = false
    let ws: WebSocket | null = null
    let wsOpen = false
    let attempt = 0
    let retryTimer: number | undefined
    let pollTimer: number | undefined
    let polling = false
    let lastMsgAt = Date.now()
    let netFails = 0
    let graceTimer: number | undefined
    let staleTimer: number | undefined

    const shutdown = () => {
      stopped = true
      window.clearTimeout(retryTimer)
      window.clearTimeout(graceTimer)
      window.clearInterval(staleTimer)
      if (pollTimer !== undefined) window.clearInterval(pollTimer)
      pollTimer = undefined
      polling = false
      if (ws) {
        ws.onclose = null
        ws.close()
        ws = null
      }
    }

    const pollOnce = async () => {
      try {
        const s = await get<StateDTO>(`/rooms/${encodeURIComponent(code)}/state`, token)
        if (stopped) return
        netFails = 0
        setLoadError(null)
        applyState(s)
        if (!wsOpen) setStatus('polling')
      } catch (e) {
        if (stopped) return
        if (e instanceof ApiError && e.status === 401) {
          authLostRef.current()
        } else if (e instanceof ApiError && (e.status === 404 || e.status === 410)) {
          // 방이 없거나 만료됨: 다시 물어봐도 소용없으므로 연결·폴링을 멈추고 안내 화면으로 올린다.
          setLoadError(e.status === 410 || /expire/i.test(e.code) ? 'room_expired' : 'room_not_found')
          shutdown()
        } else if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) {
          // 네트워크 실패(0)와 서버 다운·프록시 오류(502/503/504 등 5xx)는 모두 '연결 불가' 로 센다.
          netFails += 1
          // 웹소켓도 없는 상태에서 조회까지 실패하면 '주기적 갱신 중(계속 진행 가능)' 이 아니라 끊긴 것이다.
          if (!wsOpen) setStatus('reconnecting')
          setLoadError(netFails >= OFFLINE_AFTER ? 'offline' : 'reconnecting')
        }
      }
    }
    pollOnceRef.current = () => void pollOnce()

    const startPolling = () => {
      if (polling) return
      polling = true
      void pollOnce()
      pollTimer = window.setInterval(() => void pollOnce(), POLL_MS)
    }
    const stopPolling = () => {
      polling = false
      if (pollTimer !== undefined) window.clearInterval(pollTimer)
      pollTimer = undefined
    }

    const connect = () => {
      if (stopped) return
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return
      window.clearTimeout(retryTimer)
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      let sock: WebSocket
      try {
        sock = new WebSocket(`${proto}//${window.location.host}/api/rooms/${encodeURIComponent(code)}/ws`)
      } catch {
        // 웹소켓을 만들 수 없는 환경: 화면을 비우지 않고 폴링만으로 계속한다. 가끔 다시 시도.
        ws = null
        setStatus('polling')
        startPolling()
        retryTimer = window.setTimeout(connect, BACKOFF_MAX)
        return
      }
      ws = sock
      lastMsgAt = Date.now()
      sock.onopen = () => {
        sock.send(JSON.stringify({ type: 'auth', token }))
      }
      sock.onmessage = (ev: MessageEvent<unknown>) => {
        const msg = parseServerMessage(ev.data)
        if (!msg) return
        lastMsgAt = Date.now()
        if (msg.type === 'ping') {
          if (sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify({ type: 'pong' }))
          return
        }
        wsOpen = true
        attempt = 0
        netFails = 0
        window.clearTimeout(graceTimer)
        stopPolling()
        setLoadError(null)
        setStatus('connected')
        applyState(msg.payload)
      }
      sock.onclose = (ev: CloseEvent) => {
        if (ws !== sock) return // 이미 새 소켓으로 교체됨: 늦게 온 close 는 무시
        ws = null
        const wasOpen = wsOpen
        wsOpen = false
        if (stopped) return
        if (ev.code === 4001) {
          authLostRef.current()
          return
        }
        // 실제로 열려 있던 연결이 끊긴 경우에만 '재연결 중'. 열리지도 못하고 바로 실패한 재시도는 상태 문구를
        // 바꾸지 않는다(폴링 모드로 들어간 뒤 '재연결 중' ↔ '주기적 갱신 중' 이 깜빡이지 않게).
        if (wasOpen) setStatus('reconnecting')
        startPolling()
        const delay = Math.min(BACKOFF_MIN * 2 ** attempt, BACKOFF_MAX)
        attempt += 1
        window.clearTimeout(retryTimer)
        retryTimer = window.setTimeout(connect, delay)
      }
      sock.onerror = () => {
        // onclose follows and handles reconnect
      }
    }

    const replaceSocket = () => {
      if (stopped || !ws) return
      const dead = ws
      dead.onclose = null
      dead.close()
      ws = null
      wsOpen = false
      setStatus('reconnecting')
      startPolling()
      attempt = 0
      connect()
    }
    // 모바일에서 백그라운드/네트워크 전환 뒤 반쯤 죽은 소켓을 감지해 교체한다
    const dropStaleSocket = () => {
      if (Date.now() - lastMsgAt > STALE_MS) replaceSocket()
    }
    staleTimer = window.setInterval(dropStaleSocket, STALE_CHECK_MS)

    const retryNow = () => {
      if (stopped) return
      dropStaleSocket()
      if (!wsOpen) {
        attempt = 0
        window.clearTimeout(retryTimer)
        connect()
        void pollOnce()
      }
    }
    // 오프라인이었다가 돌아오면 기존 소켓은 믿을 수 없다(끊긴 줄 모르고 최대 60초를 기다리게 된다): 바로 새로 연결한다.
    const onOnline = () => {
      if (stopped) return
      if (ws && wsOpen) {
        replaceSocket()
        return
      }
      retryNow()
    }
    const onOffline = () => {
      if (!stopped) setStatus('reconnecting')
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        retryNow()
        void pollOnce() // 깨어난 직후 한 번은 항상 최신 상태를 확인한다
      }
    }

    connect()
    // 첫 연결이 오래 걸리면(웹소켓 차단 등) 끊김 표시 없이 폴링으로 먼저 화면을 채운다.
    graceTimer = window.setTimeout(() => {
      if (!stopped && !wsOpen) startPolling()
    }, CONNECT_GRACE_MS)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)

    return () => {
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
      shutdown()
    }
  }, [code, token, applyState, epoch])

  const refresh = useCallback(() => pollOnceRef.current(), [])
  const retry = useCallback(() => {
    setLoadError(null)
    setStatus('connecting')
    setEpoch((n) => n + 1)
  }, [])

  return { state, status, clockOffset, refresh, applyState, loadError, retry }
}

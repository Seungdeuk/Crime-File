import { useCallback, useRef, useState } from 'react'
import { ApiError, post } from '../api/client.ts'
import { gameErrorMessage } from '../api/game.ts'
import type { ActionResponse, StateDTO } from '../api/types.ts'

export interface GameAction {
  busy: boolean
  error: string | null
  clearError: () => void
  /**
   * POST /rooms/{code}{path}. Resolves true on success. A returned state (also for duplicate:true) is applied.
   * `onError` 가 true 를 돌려주면 호출한 쪽이 안내를 맡은 것으로 보고 `error` 를 채우지 않는다.
   */
  run: (path: string, body?: Record<string, unknown>, onError?: (e: unknown) => boolean, onData?: (data: unknown) => void) => Promise<boolean>
}

export function useGameAction(
  code: string,
  token: string,
  onState: (s: StateDTO) => void,
  refresh: () => void,
): GameAction {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const busyRef = useRef(false)

  const run = useCallback(
    async (path: string, body: Record<string, unknown> = {}, onError?: (e: unknown) => boolean, onData?: (data: unknown) => void): Promise<boolean> => {
      if (busyRef.current) return false
      busyRef.current = true
      setBusy(true)
      setError(null)
      try {
        const r = await post<Partial<ActionResponse> | null>(`/rooms/${encodeURIComponent(code)}${path}`, body, token)
        if (r && typeof r === 'object' && r.state) onState(r.state)
        onData?.(r)
        return true
      } catch (e) {
        if (!onError?.(e)) setError(gameErrorMessage(e))
        // 409 usually means our view is stale (phase moved on, paused...). Re-sync from the server.
        if (e instanceof ApiError && e.status === 409) refresh()
        return false
      } finally {
        busyRef.current = false
        setBusy(false)
      }
    },
    [code, token, onState, refresh],
  )

  const clearError = useCallback(() => setError(null), [])
  return { busy, error, clearError, run }
}

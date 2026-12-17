import { useCallback, useEffect, useRef, useState } from 'react'
import { saveEvidenceMemo, type BoardDTO } from '../api/board.ts'
import { ApiError, errorMessage, isTransient } from '../api/client.ts'

export const MEMO_MAX = 500
const DEBOUNCE_MS = 800
const RETRY_MS = 6000

export type MemoStatus = 'idle' | 'dirty' | 'saving' | 'saved' | 'error'

export interface EvidenceMemos {
  textOf: (ref: string) => string
  statusOf: (ref: string) => MemoStatus
  errorOf: (ref: string) => string | null
  set: (ref: string, text: string) => void
  applyServer: (list: BoardDTO['memos']) => void
}

// 서버는 \n·\t 외의 제어문자를 거절한다 (개인 메모와 같은 규칙).
// eslint-disable-next-line no-control-regex
const BAD_CHARS = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\ud800-\udfff]/g
const clean = (s: string) => s.replace(/\r\n?/g, '\n').replace(BAD_CHARS, '').slice(0, MEMO_MAX)

function memoError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code === 'game_finished') return '게임이 끝나 메모를 저장할 수 없습니다.'
    if (e.code === 'invalid_note') return `저장할 수 없는 글자가 있거나 ${MEMO_MAX}자를 넘었습니다.`
  }
  return errorMessage(e)
}

interface Entry {
  draft: string
  saved: string
  status: MemoStatus
  error: string | null
  busy: boolean
  timer?: number
}

/**
 * 증거별 메모의 자동 저장. 증거(ref)마다 따로 지연 저장하고, 같은 증거의 요청은 겹쳐 보내지 않는다.
 * 일시 장애만 다시 시도하며, 화면을 가리거나 떠날 때 남은 입력을 한 번 더 보낸다.
 */
export function useEvidenceMemos(code: string, token: string, writable: boolean): EvidenceMemos {
  const entries = useRef(new Map<string, Entry>())
  const [, setTick] = useState(0)
  const alive = useRef(true)
  const writableRef = useRef(writable)
  useEffect(() => {
    writableRef.current = writable
  }, [writable])

  const render = useCallback(() => {
    if (alive.current) setTick((n) => n + 1)
  }, [])
  const entry = useCallback((ref: string): Entry => {
    let e = entries.current.get(ref)
    if (!e) {
      e = { draft: '', saved: '', status: 'idle', error: null, busy: false }
      entries.current.set(ref, e)
    }
    return e
  }, [])

  const flushRef = useRef<(ref: string, keepalive?: boolean) => Promise<void>>(async () => {})
  const flush = useCallback(
    async (ref: string, keepalive = false): Promise<void> => {
      const e = entry(ref)
      window.clearTimeout(e.timer)
      if (e.busy || !writableRef.current || e.draft === e.saved) return
      e.busy = true
      e.status = 'saving'
      e.error = null
      render()
      const text = e.draft
      let retry = true
      let failed = false
      try {
        await saveEvidenceMemo(code, token, ref, text, keepalive)
        e.saved = text
        e.status = e.draft === text ? 'saved' : 'dirty'
      } catch (err) {
        failed = true
        retry = isTransient(err)
        e.status = 'error'
        e.error = memoError(err)
      } finally {
        e.busy = false
      }
      render()
      if (e.draft === e.saved || (failed && !retry && e.draft === text)) return
      // 화면을 떠난 뒤에는 예약하지 않고, 저장 중에 더 쓴 내용만 바로 한 번 더 보낸다.
      if (!alive.current) {
        if (!failed) await flushRef.current(ref, true)
        return
      }
      e.timer = window.setTimeout(() => void flushRef.current(ref), failed ? RETRY_MS : DEBOUNCE_MS)
    },
    [code, token, entry, render],
  )
  useEffect(() => {
    flushRef.current = flush
  }, [flush])

  const set = useCallback(
    (ref: string, raw: string) => {
      if (!writableRef.current) return
      const e = entry(ref)
      e.draft = clean(raw)
      e.status = 'dirty'
      e.error = null
      window.clearTimeout(e.timer)
      e.timer = window.setTimeout(() => void flushRef.current(ref), DEBOUNCE_MS)
      render()
    },
    [entry, render],
  )

  const applyServer = useCallback(
    (list: BoardDTO['memos']) => {
      const server = new Map((list ?? []).map((m) => [m.ref, m.text]))
      for (const ref of new Set([...entries.current.keys(), ...server.keys()])) {
        const e = entry(ref)
        const text = server.get(ref) ?? ''
        // 아직 저장되지 않은 입력은 덮어쓰지 않는다.
        if (e.draft === e.saved) e.draft = text
        e.saved = text
      }
      render()
    },
    [entry, render],
  )

  useEffect(() => {
    alive.current = true
    const map = entries.current
    const flushAll = () => {
      for (const ref of map.keys()) void flushRef.current(ref, true)
    }
    const onHide = () => {
      if (document.visibilityState === 'hidden') flushAll()
    }
    const onOnline = () => {
      for (const ref of map.keys()) void flushRef.current(ref)
    }
    const warn = (ev: BeforeUnloadEvent) => {
      if (!writableRef.current || ![...map.values()].some((e) => e.draft !== e.saved)) return
      ev.preventDefault()
      ev.returnValue = ''
    }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', flushAll)
    window.addEventListener('online', onOnline)
    window.addEventListener('beforeunload', warn)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', flushAll)
      window.removeEventListener('online', onOnline)
      window.removeEventListener('beforeunload', warn)
      alive.current = false
      flushAll()
    }
  }, [])

  return {
    textOf: (ref) => entries.current.get(ref)?.draft ?? '',
    statusOf: (ref) => entries.current.get(ref)?.status ?? 'idle',
    errorOf: (ref) => entries.current.get(ref)?.error ?? null,
    set,
    applyServer,
  }
}

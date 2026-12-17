import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, errorMessage, isTransient } from '../api/client.ts'
import { useAutoRetry } from './useAutoRetry.ts'
import { getBoard, saveNote, setStar, setSuspect, type BoardDTO } from '../api/board.ts'
import { useEvidenceMemos, type EvidenceMemos } from './useEvidenceMemos.ts'

export type SaveStatus = 'idle' | 'dirty' | 'saving' | 'saved' | 'conflict' | 'error'

export const DEBOUNCE_MS = 800
/** 저장 실패(오프라인 등) 뒤 자동 재시도 간격. 느슨하게 잡아 서버·배터리에 부담을 주지 않는다. */
export const RETRY_MS = 6000
export const NOTE_MAX = 4000

// Server rejects control characters other than \n and \t; drop them (e.g. from pasted text) before sending.
// eslint-disable-next-line no-control-regex
const BAD_CHARS = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\ud800-\udfff]/g
export function cleanNote(s: string): string {
  return s.replace(/\r\n?/g, '\n').replace(BAD_CHARS, '').slice(0, NOTE_MAX)
}

export interface BoardHook {
  loaded: boolean
  loadError: string | null
  note: string
  setNote: (text: string) => void
  saveStatus: SaveStatus
  saveError: string | null
  /** Conflict handling: keep my draft (overwrite server) or take the server's text. */
  keepMine: () => void
  takeServer: () => void
  /** 저장 실패 뒤 지금 바로 다시 저장. */
  retrySave: () => void
  starred: ReadonlySet<string>
  toggleStar: (ref: string) => void
  starError: string | null
  suspectId: string | null
  pickSuspect: (id: string | null) => void
  suspectError: string | null
  /** 증거별 메모. */
  memos: EvidenceMemos
  reload: () => void
}

export function useBoard(code: string, token: string, enabled: boolean, writable: boolean): BoardHook {
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [loadRetryable, setLoadRetryable] = useState(false)
  const [loadFailures, setLoadFailures] = useState(0)
  const [note, setNoteState] = useState('')
  const [saveStatus, setSaveStatus] = useState<SaveStatus>('idle')
  const [saveError, setSaveError] = useState<string | null>(null)
  const [starred, setStarred] = useState<ReadonlySet<string>>(new Set())
  const [starError, setStarError] = useState<string | null>(null)
  const [suspectId, setSuspectId] = useState<string | null>(null)
  const [suspectError, setSuspectError] = useState<string | null>(null)

  const draftRef = useRef('')
  const savedRef = useRef('') // last text known to be on the server
  const revRef = useRef(0)
  const inFlight = useRef(false)
  const timer = useRef<number | undefined>(undefined)
  const conflict = useRef(false)
  const alive = useRef(true)
  const unmounted = useRef(false)
  const suspectSeq = useRef(0)
  const suspectSaved = useRef<string | null>(null)
  const suspectChain = useRef<Promise<unknown>>(Promise.resolve())
  const writableRef = useRef(writable)
  const starBusy = useRef<Set<string>>(new Set())
  const starredRef = useRef<ReadonlySet<string>>(new Set())

  useEffect(() => {
    writableRef.current = writable
  }, [writable])

  const memos = useEvidenceMemos(code, token, writable)
  const { applyServer: applyMemos } = memos

  const applyServer = useCallback((b: BoardDTO, takeNote: boolean) => {
    revRef.current = b.noteRev
    savedRef.current = b.note
    if (takeNote) {
      draftRef.current = b.note
      setNoteState(b.note)
    }
    starredRef.current = new Set(b.starred)
    setStarred(starredRef.current)
    suspectSaved.current = b.suspectId ?? null
    setSuspectId(b.suspectId ?? null)
  }, [])

  const load = useCallback(async () => {
    try {
      const b = await getBoard(code, token)
      if (!alive.current) return
      applyServer(b, draftRef.current === savedRef.current)
      applyMemos(b.memos)
      setLoaded(true)
      setLoadError(null)
    } catch (e) {
      if (!alive.current) return
      setLoadError(errorMessage(e))
      setLoadRetryable(isTransient(e))
      setLoadFailures((n) => n + 1)
    }
  }, [code, token, applyServer, applyMemos])

  useEffect(() => {
    alive.current = true
    const t = window.setTimeout(() => {
      if (enabled) void load()
    }, 0)
    return () => {
      window.clearTimeout(t)
      alive.current = false
    }
  }, [enabled, load])

  // 장애 중에 보드를 열었으면 복구되는 대로 다시 불러온다 (못 불러온 동안에는 메모를 쓸 수 없다).
  useAutoRetry(enabled && loadError !== null && loadRetryable, () => void load(), loadFailures)

  const flushRef = useRef<() => Promise<void>>(async () => {})
  const flush = useCallback(async (keepalive = false): Promise<void> => {
    window.clearTimeout(timer.current)
    if (inFlight.current || conflict.current || !writableRef.current) return
    if (draftRef.current === savedRef.current) return
    inFlight.current = true
    setSaveStatus('saving')
    setSaveError(null)
    const text = draftRef.current
    let failed = false
    try {
      const b = await saveNote(code, token, text, revRef.current, keepalive)
      revRef.current = b.noteRev
      savedRef.current = b.note
      if (!alive.current) {
        // 저장하는 사이에 화면을 떠났다면, 그 사이 더 쓴 마지막 입력을 새 버전으로 한 번 더 저장한다.
        if (unmounted.current && draftRef.current !== savedRef.current && !conflict.current && writableRef.current) {
          void saveNote(code, token, draftRef.current, revRef.current, true).catch(() => {})
        }
        return
      }
      setSaveStatus(draftRef.current === savedRef.current ? 'saved' : 'dirty')
    } catch (e) {
      if (!alive.current) return
      if (e instanceof ApiError && e.code === 'note_conflict') {
        conflict.current = true
        try {
          const b = await getBoard(code, token)
          if (alive.current) {
            revRef.current = b.noteRev
            savedRef.current = b.note
            starredRef.current = new Set(b.starred)
            setStarred(starredRef.current)
            suspectSaved.current = b.suspectId ?? null
            setSuspectId(b.suspectId ?? null)
            // 앞선 저장이 서버에는 반영됐는데 응답만 잃은 경우(장애 중): 내용이 같으면 충돌이 아니다.
            if (b.note === text) conflict.current = false
          }
        } catch {
          /* keep the draft; the user can retry */
        }
        if (conflict.current) setSaveStatus('conflict')
        else setSaveStatus(draftRef.current === savedRef.current ? 'saved' : 'dirty')
      } else {
        failed = true
        setSaveStatus('error')
        setSaveError(errorMessage(e))
      }
    } finally {
      inFlight.current = false
    }
    if (alive.current && !conflict.current && draftRef.current !== savedRef.current) {
      timer.current = window.setTimeout(() => void flushRef.current(), failed ? RETRY_MS : DEBOUNCE_MS)
    }
  }, [code, token])

  useEffect(() => {
    flushRef.current = flush
  }, [flush])

  const setNote = useCallback(
    (raw: string) => {
      if (!writableRef.current) return
      const text = cleanNote(raw)
      draftRef.current = text
      setNoteState(text)
      if (conflict.current) return
      setSaveStatus('dirty')
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => void flush(), DEBOUNCE_MS)
    },
    [flush],
  )

  const keepMine = useCallback(() => {
    conflict.current = false
    setSaveStatus('dirty')
    void flush()
  }, [flush])

  const takeServer = useCallback(() => {
    conflict.current = false
    draftRef.current = savedRef.current
    setNoteState(savedRef.current)
    setSaveStatus('saved')
  }, [])

  const retrySave = useCallback(() => {
    void flush()
  }, [flush])

  // 서버에 없는 입력이 있는 채로(저장 중·재시도 중·실패·충돌) 새로 고침·닫기를 하면 브라우저가 한 번 확인한다.
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (!writableRef.current || draftRef.current === savedRef.current) return
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])

  // 연결이 돌아오면 바로 다시 저장한다.
  useEffect(() => {
    const onOnline = () => void flushRef.current()
    window.addEventListener('online', onOnline)
    return () => window.removeEventListener('online', onOnline)
  }, [])

  // Save pending text when the page is hidden or the board unmounts (best effort).
  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === 'hidden') void flush(true)
    }
    const onPageHide = () => void flush(true)
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', onPageHide)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', onPageHide)
      window.clearTimeout(timer.current)
    }
  }, [flush])

  // 화면(보드)을 떠날 때 남은 입력을 저장한다. 이미 저장 중이면 그 저장이 끝난 뒤 flush 가 최신 값을 다시 저장한다.
  useEffect(() => {
    unmounted.current = false
    return () => {
      unmounted.current = true
      window.clearTimeout(timer.current)
      if (draftRef.current !== savedRef.current && !conflict.current && writableRef.current && !inFlight.current) {
        void saveNote(code, token, draftRef.current, revRef.current, true).catch(() => {})
      }
    }
  }, [code, token])

  const toggleStar = useCallback(
    (ref: string) => {
      if (!writableRef.current || starBusy.current.has(ref)) return
      starBusy.current.add(ref)
      const want = !starredRef.current.has(ref)
      const apply = (on: boolean) => {
        const next = new Set(starredRef.current)
        if (on) next.add(ref)
        else next.delete(ref)
        starredRef.current = next
        setStarred(next)
      }
      apply(want)
      setStarError(null)
      setStar(code, token, ref, want)
        .then((b) => {
          if (!alive.current) return
          starredRef.current = new Set(b.starred)
          setStarred(starredRef.current)
        })
        .catch((e: unknown) => {
          if (!alive.current) return
          setStarError(errorMessage(e))
          apply(!want)
        })
        .finally(() => starBusy.current.delete(ref))
    },
    [code, token],
  )

  const pickSuspect = useCallback(
    (id: string | null) => {
      if (!writableRef.current) return
      const seq = ++suspectSeq.current
      setSuspectId(id)
      setSuspectError(null)
      // 연속으로 눌러도 서버에는 누른 순서대로 보내고, 화면에는 가장 마지막에 고른 것만 반영한다.
      suspectChain.current = suspectChain.current
        .catch(() => {})
        .then(() => setSuspect(code, token, id))
        .then((b) => {
          suspectSaved.current = b.suspectId ?? null
          if (alive.current && seq === suspectSeq.current) setSuspectId(suspectSaved.current)
        })
        .catch((e: unknown) => {
          if (!alive.current || seq !== suspectSeq.current) return
          setSuspectError(errorMessage(e))
          setSuspectId(suspectSaved.current)
        })
    },
    [code, token],
  )

  return {
    loaded,
    loadError,
    note,
    setNote,
    saveStatus,
    saveError,
    keepMine,
    takeServer,
    retrySave,
    starred,
    toggleStar,
    starError,
    suspectId,
    pickSuspect,
    suspectError,
    memos,
    reload: () => void load(),
  }
}

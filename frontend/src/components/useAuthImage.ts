import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { useAutoRetry } from '../hooks/useAutoRetry.ts'
import {
  acquireImage,
  imageCacheGeneration,
  imageKey,
  peekImage,
  releaseImage,
  storeImage,
  subscribeImageCache,
  type CachedImage,
} from './imageCache.ts'

/** 모든 실패 상황(네트워크, 404, 권한 없음, 형식 오류)에 같은 문구를 쓴다. 경로·ID·파일명·사유를 넣지 않는다. */
export const IMAGE_FAIL_TEXT = '이미지를 불러오지 못했습니다.'

type Loaded = { key: string; objectUrl: string | null; failed: boolean; transient?: boolean }

// 같은 개인 이미지의 동시 다운로드만 합친다. 해제와 재시도는 화면마다 독립적이다.
const downloads = new Map<string, Promise<Blob>>()
class PermanentImageError extends Error {}

function download(key: string, url: string, token: string): Promise<Blob> {
  const existing = downloads.get(key)
  if (existing) return existing
  const pending = fetch(url, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store' })
    .then((res) => {
      if (res.status >= 500) throw new Error('image')
      if (!res.ok || !res.headers.get('Content-Type')?.startsWith('image/')) throw new PermanentImageError()
      return res.blob()
    })
    .finally(() => downloads.delete(key))
  downloads.set(key, pending)
  return pending
}

/**
 * 요소가 화면에 보일 때 true 가 된다(한 번 true 가 되면 유지). IntersectionObserver 가 없는 환경에서는
 * 즉시 true. `eager` 이면 관찰 없이 true.
 */
export function useInView<T extends Element>(eager = false): [(el: T | null) => void, boolean] {
  const [seen, setSeen] = useState(eager)
  const obs = useRef<IntersectionObserver | null>(null)
  const ref = useCallback(
    (el: T | null) => {
      obs.current?.disconnect()
      obs.current = null
      if (!el || seen) return
      if (typeof IntersectionObserver === 'undefined') {
        setSeen(true)
        return
      }
      const o = new IntersectionObserver(
        (entries) => {
          if (entries.some((e) => e.isIntersecting)) {
            setSeen(true)
            o.disconnect()
          }
        },
        { rootMargin: '200px 0px' },
      )
      o.observe(el)
      obs.current = o
    },
    [seen],
  )
  useEffect(() => () => obs.current?.disconnect(), [])
  return [ref, seen]
}

export interface AuthImage {
  objectUrl: string | null
  failed: boolean
  loading: boolean
  retry: () => void
}

/**
 * 방 이미지는 Bearer 토큰이 필요하므로 fetch 로 바이트를 받아 object URL 로 보여 준다.
 * 받은 것은 메모리 캐시(imageCache)에 두고 다시 쓴다. 브라우저 HTTP 캐시에는 남기지 않는다(no-store).
 * `enabled` 가 false 인 동안은 요청하지 않는다. 토큰은 같은 출처 `/api/` 경로로만 보낸다.
 */
export function useAuthImage(url: string, token: string, enabled = true): AuthImage {
  const [loaded, setLoaded] = useState<Loaded>({ key: '', objectUrl: null, failed: false })
  const [attempt, setAttempt] = useState(0)
  const generation = useSyncExternalStore(subscribeImageCache, imageCacheGeneration)
  const cacheKey = imageKey(token, url)
  const key = `${cacheKey}#${attempt}#${generation}`
  useEffect(() => {
    if (!enabled || !url.startsWith('/api/')) return
    let cancelled = false
    let held: CachedImage | null = acquireImage(cacheKey)
    const release = () => {
      cancelled = true
      if (held) releaseImage(held)
      held = null
    }
    if (held) {
      // 렌더에서 이미 캐시를 읽었다. 그 사이에 담긴 경우를 위해 한 박자 뒤에 상태에도 반영한다.
      const { objectUrl: cached } = held
      void Promise.resolve().then(() => {
        if (!cancelled) setLoaded({ key, objectUrl: cached, failed: false })
      })
      return release
    }
    // 네트워크 실패와 5xx(서버 재시작·프록시 오류)만 자동으로 다시 받는다. 실패는 캐시하지 않는다.
    download(`${generation}:${cacheKey}`, url, token)
      .then((blob) => {
        // 그 사이 캐시를 비웠으면(방을 떠남 등) 담지 않는다.
        if (cancelled || generation !== imageCacheGeneration()) return
        held = storeImage(cacheKey, blob)
        setLoaded({ key, objectUrl: held.objectUrl, failed: false })
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoaded({ key, objectUrl: null, failed: true, transient: !(err instanceof PermanentImageError) })
      })
    return release
  }, [url, token, enabled, key, cacheKey, generation])
  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  const bad = !url.startsWith('/api/')
  const cur = loaded.key === key ? loaded : null
  const failed = bad || (cur?.failed ?? false)
  // 이미 받은 그림은 첫 화면부터 바로 보여 준다(보이기 전에는 쓰지 않는다).
  const objectUrl = cur?.objectUrl ?? (enabled && !bad && !failed ? peekImage(cacheKey) : null)
  useAutoRetry(enabled && !bad && !!cur?.failed && !!cur.transient, retry, attempt)
  return { objectUrl, failed, loading: !failed && !objectUrl, retry }
}

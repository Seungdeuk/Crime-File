/**
 * 방 이미지의 메모리 캐시 (디스크·브라우저 저장소에 남기지 않는다). 키는 토큰+URL 이라 다른 참가자·다른 방과 섞이지 않는다.
 * 성공한 응답만 담고, 항목 수 상한을 넘으면 화면에서 쓰지 않는 것부터 오래된 순서로 해제한다(LRU).
 * `clearImageCache` 는 전부 해제하고 화면에 남아 있는 이미지에게 다시 받으라고 알린다.
 */
export const IMAGE_CACHE_MAX = 40

export interface CachedImage {
  objectUrl: string
  refs: number
}

const entries = new Map<string, CachedImage>() // 삽입 순서 = 오래 안 쓴 순서
const listeners = new Set<() => void>()
let generation = 0

/** 메모리 Map 의 조회 키일 뿐이다. 주소가 아니며 어디에도 보내거나 저장하지 않는다. */
export const imageKey = (token: string, url: string): string => [token, url].join(' ')
const revoke = (objectUrl: string) => URL.revokeObjectURL?.(objectUrl)

function trim() {
  for (const [key, e] of entries) {
    if (entries.size <= IMAGE_CACHE_MAX) return
    if (e.refs > 0) continue // 보이는 중인 것은 해제하지 않는다
    entries.delete(key)
    revoke(e.objectUrl)
  }
}

export function peekImage(key: string): string | null {
  return entries.get(key)?.objectUrl ?? null
}

/** 사용 시작. 있으면 최근 사용으로 옮긴다. 다 쓰면 releaseImage 를 부른다. */
export function acquireImage(key: string): CachedImage | null {
  const e = entries.get(key)
  if (!e) return null
  entries.delete(key)
  entries.set(key, e)
  e.refs += 1
  return e
}

/** 받은 바이트를 담고 사용 시작 상태로 돌려준다. 같은 키가 이미 있으면 그것을 쓴다. */
export function storeImage(key: string, blob: Blob): CachedImage {
  const found = acquireImage(key)
  if (found) return found
  const e = { objectUrl: URL.createObjectURL(blob), refs: 1 }
  entries.set(key, e)
  trim()
  return e
}

export function releaseImage(e: CachedImage): void {
  e.refs -= 1
  trim()
}

export function clearImageCache(): void {
  for (const e of entries.values()) revoke(e.objectUrl)
  entries.clear()
  generation += 1
  for (const l of [...listeners]) l()
}

export function subscribeImageCache(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const imageCacheGeneration = (): number => generation

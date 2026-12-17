import { useSyncExternalStore } from 'react'

/** 폰 폭(하단 탭·증거 바텀 시트를 쓰는 폭). styles 의 `max-width: 699px` 와 같은 값이다. */
export const PHONE_QUERY = '(max-width: 699px)'

function media(): MediaQueryList | null {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' ? window.matchMedia(PHONE_QUERY) : null
}

function subscribe(on: () => void): () => void {
  const m = media()
  m?.addEventListener?.('change', on)
  return () => m?.removeEventListener?.('change', on)
}

export function useIsPhone(): boolean {
  return useSyncExternalStore(subscribe, () => media()?.matches ?? false)
}

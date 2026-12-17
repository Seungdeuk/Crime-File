import { vi } from 'vitest'

/** fetch 모킹: 이미지 URL 은 성공/실패를 고를 수 있고, 요청 URL 을 기록한다. */
export function mockImageFetch(fail: (url: string) => boolean = () => false) {
  const calls: string[] = []
  const f = vi.fn(async (url: string) => {
    calls.push(url)
    if (fail(url)) return { ok: false, status: 404, headers: { get: () => 'application/json' }, blob: async () => new Blob() }
    return { ok: true, status: 200, headers: { get: () => 'image/png' }, blob: async () => new Blob(['x'], { type: 'image/png' }) }
  })
  vi.stubGlobal('fetch', f)
  URL.createObjectURL = vi.fn(() => 'blob:mock')
  URL.revokeObjectURL = vi.fn()
  return { calls, fetch: f }
}

type IOCallback = (entries: { isIntersecting: boolean }[]) => void
/** IntersectionObserver 모킹: show() 를 부르면 관찰 중인 모든 요소가 보이게 된다. */
export function mockIntersectionObserver() {
  const observers: { cb: IOCallback; disconnect: () => void }[] = []
  class IO {
    cb: IOCallback
    constructor(cb: IOCallback) {
      this.cb = cb
      observers.push({ cb, disconnect: () => {} })
    }
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  vi.stubGlobal('IntersectionObserver', IO)
  return {
    count: () => observers.length,
    show: () => observers.forEach((o) => o.cb([{ isIntersecting: true }])),
  }
}

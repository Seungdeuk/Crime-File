export function navigate(path: string, state: unknown = null): void {
  window.history.pushState(state, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

const CODE_RE = /^\/r\/([A-Za-z0-9]{4,12})\/?$/
const EPISODE_RE = /^\/episodes\/([^/]+)\/?$/

export type Route = { name: 'home' } | { name: 'room'; code: string } | { name: 'episode'; id: string }

export function parseRoute(pathname: string): Route {
  const m = CODE_RE.exec(pathname)
  if (m) return { name: 'room', code: m[1].toUpperCase() }
  const e = EPISODE_RE.exec(pathname)
  if (e) {
    try {
      return { name: 'episode', id: decodeURIComponent(e[1]) }
    } catch {
      return { name: 'home' }
    }
  }
  return { name: 'home' }
}

/** Room status value for the lobby is assumed to be 'lobby' (case-insensitive). */
export function isLobbyStatus(status: string): boolean {
  return status.toLowerCase() === 'lobby'
}

/** 옛 `/?episode=` 링크는 해당 사건의 소개 화면 주소로 바꾼다. */
export function currentPath(): string {
  if (window.location.pathname === '/') {
    const id = new URLSearchParams(window.location.search).get('episode')
    if (id) window.history.replaceState(window.history.state, '', episodePath(id))
  }
  return window.location.pathname
}

export const episodePath = (id: string): string => `/episodes/${encodeURIComponent(id)}`

/** 목록에서 보던 위치. 소개 화면에서 돌아오면 되돌린다. */
let listScroll = 0
export const savedListScroll = (): number => listScroll

export function openEpisode(id: string): void {
  listScroll = window.scrollY
  // 브라우저의 자동 복원은 목록을 다 불러오기 전에 일어나므로 끄고 직접 되돌린다.
  if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual'
  navigate(episodePath(id), { fromList: true })
}

export function backToList(): void {
  if ((window.history.state as { fromList?: boolean } | null)?.fromList) window.history.back()
  else navigate('/')
}

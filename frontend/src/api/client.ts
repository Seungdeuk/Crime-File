import type { ApiErrorBody } from './types.ts'
import { randomUUID } from './uuid.ts'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly retryAfter: number | null

  constructor(status: number, code: string, message: string, retryAfter: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.retryAfter = retryAfter
  }
}

const NETWORK_CODE = 'network_error'
/** 응답이 이 시간 안에 오지 않으면 요청을 끊고 네트워크 오류와 같게 처리한다 (이미지·파일 업로드는 이 모듈을 쓰지 않는다). */
export const REQUEST_TIMEOUT_MS = 15000
const NETWORK_MESSAGE = '서버에 연결할 수 없습니다. 네트워크를 확인해 주세요.'

function isApiErrorBody(v: unknown): v is ApiErrorBody {
  if (typeof v !== 'object' || v === null || !('error' in v)) return false
  const e = (v as { error: unknown }).error
  return (
    typeof e === 'object' &&
    e !== null &&
    typeof (e as { code?: unknown }).code === 'string' &&
    typeof (e as { message?: unknown }).message === 'string'
  )
}

async function request<T>(
  method: 'GET' | 'POST',
  path: string,
  token: string | null,
  body?: unknown,
  keepalive = false,
): Promise<T> {
  const headers: Record<string, string> = {}
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS)
  let res: Response
  let data: unknown
  try {
    try {
      res = await fetch(`/api${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: 'no-store',
        signal: ctrl.signal,
        ...(keepalive ? { keepalive: true } : {}),
      })
    } catch {
      throw new ApiError(0, NETWORK_CODE, NETWORK_MESSAGE)
    }
    try {
      data = await res.json()
    } catch {
      // 본문을 읽는 중에 시간이 지나 끊긴 경우는 네트워크 오류로 본다.
      if (ctrl.signal.aborted) throw new ApiError(0, NETWORK_CODE, NETWORK_MESSAGE)
      data = null
    }
  } finally {
    clearTimeout(timer)
  }
  if (!res.ok) {
    const ra = Number(res.headers.get('Retry-After'))
    const retryAfter = Number.isFinite(ra) && ra > 0 ? ra : null
    if (isApiErrorBody(data)) {
      throw new ApiError(res.status, data.error.code, data.error.message, retryAfter)
    }
    throw new ApiError(res.status, 'http_error', `요청에 실패했습니다 (${res.status}).`, retryAfter)
  }
  return data as T
}

export function get<T>(path: string, token: string | null = null): Promise<T> {
  return request<T>('GET', path, token)
}

/** 잠깐의 장애(네트워크 끊김, 서버 재시작, 프록시 502/503/504, 일시적 500). 같은 요청을 다시 보내 볼 수 있다. */
export function isTransient(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false
  return e.status === 0 || [500, 502, 503, 504].includes(e.status)
}

/** 자동 재전송 대상: 일시 장애이면서, 서버가 '한참 뒤에 하라'(방 상한 등 긴 Retry-After)고 답한 것은 아닌 경우. DB 잠금의 503 server_busy(Retry-After 1)는 다시 보낸다. */
function shouldResend(e: unknown): boolean {
  if (!isTransient(e)) return false
  const { retryAfter } = e as ApiError
  return retryAfter === null || retryAfter <= 5
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

/**
 * State-changing POST. `opts.keepalive` 는 페이지를 떠나는 순간의 저장처럼 탭이 닫혀도 요청을 끝까지 보내야 할 때(본문 64KB 이하).
 * A fresh requestId is generated once per call and the SAME
 * requestId is re-sent when the network fails (contract §5) or the server answers a transient 5xx. Server replies with
 * duplicate:true are ordinary successes.
 */
export async function post<T>(
  path: string,
  body: Record<string, unknown>,
  token: string | null = null,
  opts: { keepalive?: boolean } = {},
): Promise<T> {
  const requestId = randomUUID()
  const payload = { ...body, requestId }
  const delays = [500, 1500, 3000]
  for (let attempt = 0; ; attempt++) {
    try {
      return await request<T>('POST', path, token, payload, opts.keepalive === true)
    } catch (e) {
      if (shouldResend(e) && attempt < delays.length) {
        await sleep(Math.max(delays[attempt], ((e as ApiError).retryAfter ?? 0) * 1000))
        continue
      }
      throw e
    }
  }
}

/** POST without requestId (contract: /recover takes only seatNo + recoveryCode). */
export async function postPlain<T>(path: string, body: Record<string, unknown>): Promise<T> {
  // 502/503 은 서버가 처리하지 못한 요청이므로 같은 내용으로 다시 보낸다. 네트워크 오류는 반영 여부를 알 수 없어(1회용 코드) 다시 보내지 않는다.
  const delays = [500, 1500, 3000]
  for (let attempt = 0; ; attempt++) {
    try {
      return await request<T>('POST', path, null, body)
    } catch (e) {
      if (e instanceof ApiError && (e.status === 502 || e.status === 503) && shouldResend(e) && attempt < delays.length) {
        await sleep(Math.max(delays[attempt], (e.retryAfter ?? 0) * 1000))
        continue
      }
      throw e
    }
  }
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code === 'rate_limited' || e.status === 429) {
      return e.retryAfter
        ? `시도가 너무 많습니다. ${e.retryAfter}초 후 다시 시도해 주세요.`
        : '시도가 너무 많습니다. 잠시 후 다시 시도해 주세요.'
    }
    if (e.status >= 500 && (e.code === 'http_error' || e.code === 'internal_error')) {
      return '서버에 잠시 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.'
    }
    return e.message
  }
  return '알 수 없는 오류가 발생했습니다.'
}

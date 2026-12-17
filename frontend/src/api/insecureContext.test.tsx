import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CopyButton } from '../components/CopyButton.tsx'
import { post } from './client.ts'
import { randomUUID } from './uuid.ts'

/** 비보안 컨텍스트(http://<사설망 주소>): crypto.randomUUID·navigator.clipboard 가 없다. */
const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const real = globalThis.crypto
const noRandomUUID = () => vi.stubGlobal('crypto', { getRandomValues: (a: Uint8Array<ArrayBuffer>) => real.getRandomValues(a) })

const sources = Object.entries(
  import.meta.glob('/src/**/*.{ts,tsx}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>,
).filter(([p]) => !/\.test\.tsx?$/.test(p) && !p.includes('/src/test/'))

describe('비보안 컨텍스트', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    delete (document as { execCommand?: unknown }).execCommand
  })

  it('randomUUID 가 없어도 중복 없는 v4 UUID 를 만든다', () => {
    noRandomUUID()
    const ids = Array.from({ length: 500 }, randomUUID)
    for (const id of ids) expect(id).toMatch(V4)
    expect(new Set(ids).size).toBe(500)
  })

  it('POST 의 requestId 가 만들어져 전송된다', async () => {
    noRandomUUID()
    const f = vi.fn(async (_u: string, _i: RequestInit) => ({ ok: true, status: 200, headers: new Headers(), json: async () => ({}) }) as Response)
    vi.stubGlobal('fetch', f)
    await post('/rooms', { nickname: 'n' })
    expect(JSON.parse(String(f.mock.calls[0][1].body)).requestId).toMatch(V4)
  })

  it('clipboard 가 없으면 execCommand 로 복사하고, 그것도 안 되면 실패를 알린다', async () => {
    vi.stubGlobal('navigator', {})
    let copied = ''
    document.execCommand = vi.fn(() => {
      copied = document.querySelector('textarea')?.value ?? ''
      return true
    })
    const { unmount } = render(<CopyButton text="초대링크" />)
    fireEvent.click(screen.getByRole('button'))
    expect(await screen.findByText('복사됨')).toBeInTheDocument()
    expect(copied).toBe('초대링크')
    expect(document.querySelector('textarea')).toBeNull()
    unmount()
    delete (document as { execCommand?: unknown }).execCommand
    render(<CopyButton text="x" />)
    fireEvent.click(screen.getByRole('button'))
    expect(await screen.findByText('복사 실패 (직접 선택해 주세요)')).toBeInTheDocument()
  })

  it('randomUUID 직접 호출은 uuid.ts 뿐이고 Math.random 은 쓰지 않는다', () => {
    const files = (re: RegExp) => sources.filter(([, t]) => re.test(t)).map(([p]) => p)
    expect(files(/crypto\.randomUUID/)).toEqual(['/src/api/uuid.ts'])
    expect(files(/Math\.random/)).toEqual([])
    expect(files(/crypto\.subtle|navigator\.(wakeLock|share|serviceWorker|mediaDevices)/)).toEqual([])
  })
})

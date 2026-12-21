import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { clearImageCache } from '../components/imageCache.ts'
import { useAuthImage } from '../components/useAuthImage.ts'
import { mockImageFetch } from '../test/imageMocks.ts'
import { saveSession } from './session.ts'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('동시에 요청한 개인 이미지는 같은 참가자와 캐시 세대에서만 한 번 받는다', async () => {
  const { calls } = mockImageFetch()
  const first = renderHook(() => useAuthImage('/api/test', 'one'))
  const second = renderHook(() => useAuthImage('/api/test', 'one'))
  const third = renderHook(() => useAuthImage('/api/test', 'two'))
  first.unmount()
  expect(calls).toHaveLength(2)
  act(() => clearImageCache())
  await waitFor(() => expect(second.result.current.objectUrl).toBeTruthy())
  expect(third.result.current.objectUrl).toBeTruthy()
  expect(calls).toHaveLength(4)
})

it('넓은 응답 객체를 넘겨도 재접속에 필요한 네 필드만 보관한다', () => {
  const response = { token: 'one', playerId: 'p', seatNo: 1, recoveryCode: 'private', note: 'secret' }
  saveSession('ABCDEF', response)
  const item = JSON.parse(localStorage.getItem('crimefile:ABCDEF')!)
  expect(Object.keys(item).sort()).toEqual(['at', 'playerId', 'seatNo', 'token'])
})

import { act, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { makePhase, makeState } from '../../test/gameState.ts'
import { MiniTimer } from './MiniTimer.tsx'

function headWith(bottom: () => number): HTMLElement {
  const head = document.createElement('header')
  const time = document.createElement('div')
  time.className = 'gm-status__time'
  time.getBoundingClientRect = () => ({ bottom: bottom() }) as DOMRect
  head.appendChild(time)
  return head
}

describe('MiniTimer (큰 글자에서 남은 시간)', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())
  const scroll = () => act(() => { window.dispatchEvent(new Event('scroll')) })

  it('상태 바 타이머가 위로 사라질 때만 보이고, 화면 읽기에서 숨기며 live 영역이 아니다', async () => {
    let bottom = 200
    const state = makeState({ phase: makePhase({ endsAt: Date.now() + 90_000, paused: false }) })
    const { container } = render(<MiniTimer state={state} clockOffset={0} head={headWith(() => bottom)} />)
    scroll()
    expect(container.querySelector('.gm-mini')).toBeNull()
    bottom = -10
    scroll()
    const mini = container.querySelector('.gm-mini')!
    expect(mini).toHaveTextContent('1:30')
    expect(mini).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('[aria-live],[role="status"],[role="timer"],[role="alert"]')).toBeNull()
    await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
    expect(mini).toHaveTextContent('1:29')
    bottom = 50
    scroll()
    expect(container.querySelector('.gm-mini')).toBeNull()
  })

  it('일시정지 상태와 멈춘 남은 시간을 보여 준다', () => {
    const state = makeState({ phase: makePhase({ paused: true, pausedRemainingMs: 61_000 }) })
    const { container } = render(<MiniTimer state={state} clockOffset={0} head={headWith(() => -1)} />)
    scroll()
    expect(container.querySelector('.gm-mini')).toHaveTextContent('일시정지1:01')
  })
})

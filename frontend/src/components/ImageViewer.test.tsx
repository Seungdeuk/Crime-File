import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mockImageFetch } from '../test/imageMocks.ts'
import { Sheet } from '../ui/index.tsx'
import ImageViewer, { FullScreenViewer } from './ImageViewer.tsx'

const IMG = { url: '/api/rooms/ABCD/assets/evidence/e-1.png', alt: '찢어진 영수증', transcript: '합계 12,000원' }

function scaleOf(): number {
  const img = screen.getByRole('img', { name: '찢어진 영수증' }) as HTMLImageElement
  const m = /scale\(([\d.]+)\)/.exec(img.style.transform)
  return m ? Number(m[1]) : NaN
}

describe('ImageViewer', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.style.overflow = ''
  })

  it('renders nothing for an empty list', () => {
    const { container } = render(<ImageViewer images={[]} token="t" />)
    expect(container).toBeEmptyDOMElement()
  })

  it('opens a modal dialog with transcript, locks body scroll, and returns focus on close', async () => {
    mockImageFetch()
    render(<ImageViewer images={[IMG]} token="t" />)
    const thumb = await screen.findByRole('button', { name: '찢어진 영수증 크게 보기' })
    thumb.focus()
    fireEvent.click(thumb)
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveTextContent('합계 12,000원')
    expect(document.body.style.overflow).toBe('hidden')
    expect(dialog).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.body.style.overflow).toBe('')
    expect(thumb).toHaveFocus()
  })

  it('zoom buttons and keyboard (+ - 0) change the scale; reset is available', async () => {
    mockImageFetch()
    render(<FullScreenViewer image={IMG} token="t" onClose={() => {}} />)
    await screen.findByRole('img', { name: '찢어진 영수증' })
    expect(scaleOf()).toBe(1)
    const zoomOut = screen.getByRole('button', { name: '축소' })
    expect(zoomOut).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: '확대' }))
    expect(scaleOf()).toBeCloseTo(1.5)
    expect(zoomOut).toBeEnabled()
    fireEvent.keyDown(document, { key: '+' })
    expect(scaleOf()).toBeCloseTo(2.25)
    fireEvent.keyDown(document, { key: '-' })
    expect(scaleOf()).toBeCloseTo(1.5)
    fireEvent.keyDown(document, { key: '0' })
    expect(scaleOf()).toBe(1)
    fireEvent.click(screen.getByRole('button', { name: '확대' }))
    fireEvent.click(screen.getByRole('button', { name: '원래 크기로' }))
    expect(scaleOf()).toBe(1)
  })

  it('double click toggles zoom and the wheel zooms', async () => {
    mockImageFetch()
    render(<FullScreenViewer image={IMG} token="t" onClose={() => {}} />)
    const img = await screen.findByRole('img', { name: '찢어진 영수증' })
    const stage = img.parentElement as HTMLElement
    fireEvent.doubleClick(stage, { clientX: 10, clientY: 10 })
    expect(scaleOf()).toBeGreaterThan(1)
    fireEvent.doubleClick(stage)
    expect(scaleOf()).toBe(1)
    fireEvent.wheel(stage, { deltaY: -300 })
    expect(scaleOf()).toBeGreaterThan(1)
  })

  it('한 번 누르면 원래 화면으로 돌아가고 두 번 누르거나 끌 때는 닫히지 않는다', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const close = vi.fn()
    const { unmount } = render(<FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={close} />)
    try {
      const img = screen.getByRole('img')
      fireEvent.click(img)
      fireEvent.click(img)
      fireEvent.doubleClick(img)
      vi.advanceTimersByTime(400)
      expect(scaleOf()).toBeGreaterThan(1)
      fireEvent.pointerDown(img, { pointerId: 1, clientX: 30, clientY: 30 })
      fireEvent.pointerMove(img, { pointerId: 1, clientX: 120, clientY: 30 })
      fireEvent.pointerUp(img, { pointerId: 1, clientX: 120, clientY: 30 })
      fireEvent.click(img)
      vi.advanceTimersByTime(400)
      expect(close).not.toHaveBeenCalled()
      fireEvent.pointerDown(img, { pointerId: 2, clientX: 20, clientY: 20 })
      fireEvent.pointerUp(img, { pointerId: 2, clientX: 20, clientY: 20 })
      fireEvent.click(img)
      vi.advanceTimersByTime(400)
      expect(close).toHaveBeenCalledTimes(1)
    } finally {
      unmount()
      vi.useRealTimers()
    }
  })

  it('확대 버튼은 뷰어를 유지하며 하단 안내 영역은 누르면 닫힌다', () => {
    const close = vi.fn()
    render(<FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={close} />)
    fireEvent.click(screen.getByRole('button', { name: '확대' }))
    expect(close).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText(/한 번 탭하면/))
    expect(close).toHaveBeenCalledOnce()
  })

  it('arrow keys do not throw at scale 1 and Escape calls onClose', async () => {
    mockImageFetch()
    const close = vi.fn()
    render(<FullScreenViewer image={IMG} token="t" onClose={close} />)
    await screen.findByRole('img', { name: '찢어진 영수증' })
    fireEvent.keyDown(document, { key: 'ArrowLeft' })
    fireEvent.click(screen.getByRole('button', { name: '확대' }))
    fireEvent.keyDown(document, { key: 'ArrowLeft' })
    expect(scaleOf()).toBeGreaterThan(1)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(close).toHaveBeenCalledOnce()
  })

  it('reuses an already loaded src without another request', () => {
    const net = mockImageFetch()
    render(<FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={() => {}} />)
    expect(screen.getByRole('img', { name: '찢어진 영수증' })).toHaveAttribute('src', 'blob:ready')
    expect(net.calls).toHaveLength(0)
  })

  it('shows a generic message and retry when the picture is gone (404/forbidden alike)', async () => {
    const net = mockImageFetch(() => true)
    render(<FullScreenViewer image={IMG} token="t" onClose={() => {}} />)
    const alert = await screen.findByRole('status')
    expect(alert).toHaveTextContent('이미지를 불러오지 못했습니다.')
    expect(alert.textContent).not.toMatch(/404|403|e-1|evidence|\/api/)
    // 판독 텍스트는 그대로 읽을 수 있다
    expect(screen.getByRole('dialog')).toHaveTextContent('합계 12,000원')
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))
    await waitFor(() => expect(net.calls).toHaveLength(2))
  })

  it('traps Tab inside the dialog', async () => {
    mockImageFetch()
    render(<FullScreenViewer image={IMG} token="t" onClose={() => {}} />)
    await screen.findByRole('img', { name: '찢어진 영수증' })
    const close = screen.getByRole('button', { name: '닫기' })
    close.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(document.activeElement).not.toBe(document.body)
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
  })
})

describe('FullScreenViewer 는 Sheet 안에서 열려도 층이 분리된다 (MED5)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.style.overflow = ''
  })

  // 실제 사용처럼 시트가 먼저 열려 있고, 그 안에서 뷰어가 나중에 열린다.
  function Both({ withViewer, closeSheet, closeViewer }: { withViewer: boolean; closeSheet: () => void; closeViewer: () => void }) {
    return (
      <Sheet open onClose={closeSheet} title="시트">
        <button type="button">시트 버튼</button>
        {withViewer && <FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={closeViewer} />}
      </Sheet>
    )
  }

  it('body 로 렌더되고, Esc 는 가장 위(뷰어)만 닫는다', () => {
    mockImageFetch()
    const closeSheet = vi.fn()
    const closeViewer = vi.fn()
    const { rerender } = render(<Both withViewer={false} closeSheet={closeSheet} closeViewer={closeViewer} />)
    rerender(<Both withViewer closeSheet={closeSheet} closeViewer={closeViewer} />)
    const viewer = screen.getByRole('dialog', { name: /크게 보기/ })
    expect(viewer.parentElement).toBe(document.body) // 시트 DOM 밖
    expect(screen.getByRole('dialog', { name: '시트' })).not.toContainElement(viewer)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(closeViewer).toHaveBeenCalledTimes(1)
    expect(closeSheet).not.toHaveBeenCalled()
  })

  it('뷰어가 열린 동안 시트가 Tab 포커스를 빼앗지 않고, 닫히면 Esc 가 다시 시트를 닫는다', () => {
    mockImageFetch()
    const closeSheet = vi.fn()
    const noop = vi.fn()
    const { rerender } = render(<Both withViewer={false} closeSheet={closeSheet} closeViewer={noop} />)
    rerender(<Both withViewer closeSheet={closeSheet} closeViewer={noop} />)
    const buttons = within(screen.getByRole('dialog', { name: /크게 보기/ })).getAllByRole('button').filter((b) => !(b as HTMLButtonElement).disabled)
    buttons[buttons.length - 1].focus()
    fireEvent.keyDown(document, { key: 'Tab' }) // 뷰어가 처리: 첫 버튼으로
    expect(document.activeElement).toBe(buttons[0])
    rerender(<Both withViewer={false} closeSheet={closeSheet} closeViewer={noop} />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(closeSheet).toHaveBeenCalledTimes(1)
  })
})

describe('이미지 뷰어의 방문 기록 정리', () => {
  it('뒤로 가기 직후 해제가 늦어져도 닫힌 항목을 다시 쌓지 않는다', async () => {
    const close = vi.fn()
    window.history.replaceState(null, '')
    const { unmount } = render(<FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={close} />)
    try {
      await waitFor(() => expect(window.history.state).toEqual({ cfDepth: 1 }))
      window.history.back()
      await waitFor(() => expect(close).toHaveBeenCalledTimes(1))
      expect(window.history.state).toBeNull()
    } finally {
      unmount()
    }
  })

  it('열자마자 해제하고 창이 사라져도 남은 작업이 history를 읽거나 타이머를 남기지 않는다', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'queueMicrotask'] })
    const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'window')!
    const push = vi.spyOn(window.history, 'pushState')
    const go = vi.spyOn(window.history, 'go')
    try {
      const { unmount } = render(<FullScreenViewer image={IMG} token="t" src="blob:ready" onClose={() => {}} />)
      unmount()
      expect(Reflect.deleteProperty(globalThis, 'window')).toBe(true)
      vi.runAllTicks()
      vi.runAllTimers()
      expect(vi.getTimerCount()).toBe(0)
      expect(push).not.toHaveBeenCalled()
      expect(go).not.toHaveBeenCalled()
    } finally {
      Object.defineProperty(globalThis, 'window', descriptor)
      vi.useRealTimers()
      push.mockRestore()
      go.mockRestore()
    }
  })
})

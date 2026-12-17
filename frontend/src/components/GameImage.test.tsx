import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockImageFetch, mockIntersectionObserver } from '../test/imageMocks.ts'
import { GameImage } from './GameImage.tsx'

const SECRET_URL = '/api/rooms/ABCD/assets/locprev/loc-secret-7.png'

describe('GameImage', () => {
  afterEach(() => vi.unstubAllGlobals())

  describe('lazy loading', () => {
    let io: ReturnType<typeof mockIntersectionObserver>
    beforeEach(() => {
      io = mockIntersectionObserver()
    })

    it('does not request the image until it becomes visible', async () => {
      const net = mockImageFetch()
      render(<GameImage image={{ url: SECRET_URL, alt: '복도' }} token="tok" />)
      expect(screen.getByRole('img', { name: /불러오는 중/ })).toBeInTheDocument()
      expect(net.calls).toHaveLength(0)
      act(() => io.show())
      await waitFor(() => expect(net.calls).toEqual([SECRET_URL]))
      expect(await screen.findByRole('img', { name: '복도' })).toHaveAttribute('src', 'blob:mock')
      expect((net.fetch.mock.calls[0] as unknown[])[1]).toMatchObject({ headers: { Authorization: 'Bearer tok' } })
    })

    it('eager images load without waiting', async () => {
      const net = mockImageFetch()
      render(<GameImage image={{ url: SECRET_URL }} token="tok" eager />)
      await waitFor(() => expect(net.calls).toHaveLength(1))
    })

    it('never requests non-api URLs', async () => {
      const net = mockImageFetch()
      render(<GameImage image={{ url: 'https://elsewhere.example/x.png' }} token="tok" eager />)
      expect(await screen.findByRole('status')).toBeInTheDocument()
      expect(net.calls).toHaveLength(0)
    })
  })

  it('shows a generic, spoiler-free failure text with retry (no path/id/filename)', async () => {
    const net = mockImageFetch((url) => url === SECRET_URL)
    const { container } = render(<GameImage image={{ url: SECRET_URL, alt: '서재 사진' }} token="tok" eager transcript="찢어진 메모: 열쇠" />)
    const alert = await screen.findByRole('status')
    expect(alert).toHaveTextContent('이미지를 불러오지 못했습니다.')
    expect(alert).toHaveTextContent('찢어진 메모: 열쇠') // 판독 텍스트는 실패해도 읽을 수 있다
    const html = container.innerHTML
    expect(html).not.toContain('loc-secret')
    expect(html).not.toContain('/api/')
    expect(html).not.toContain('.png')
    expect(html).not.toContain('ABCD')
    expect(net.calls).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))
    await waitFor(() => expect(net.calls).toHaveLength(2))
  })

  it('retry recovers when the second request succeeds', async () => {
    let n = 0
    mockImageFetch(() => ++n === 1)
    render(<GameImage image={{ url: SECRET_URL, alt: '복도' }} token="tok" eager />)
    fireEvent.click(await screen.findByRole('button', { name: '다시 시도' }))
    expect(await screen.findByRole('img', { name: '복도' })).toBeInTheDocument()
  })

  it('uses the alt text, falling back to fallbackAlt, and opens the viewer on tap', async () => {
    mockImageFetch()
    render(<GameImage image={{ url: SECRET_URL, alt: null }} token="tok" fallbackAlt="배치도" eager transcript="입구 - 복도 - 서재" />)
    const open = await screen.findByRole('button', { name: '배치도 크게 보기' })
    expect(screen.getByRole('img', { name: '배치도' })).toBeInTheDocument()
    fireEvent.click(open)
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveTextContent('입구 - 복도 - 서재')
  })

  it('uses object-fit contain classes (no cropping) and a non-zoomable mode', async () => {
    mockImageFetch()
    render(<GameImage image={{ url: SECRET_URL, alt: '복도' }} token="tok" eager zoomable={false} />)
    const img = await screen.findByRole('img', { name: '복도' })
    expect(img).toHaveClass('gi-img')
    expect(screen.queryByRole('button', { name: /크게 보기/ })).toBeNull()
  })
})

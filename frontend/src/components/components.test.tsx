import { CatalogInfo, Difficulty } from './CatalogInfo.tsx'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ConfirmButton } from './ConfirmButton.tsx'
import { ConnBanner } from './ConnBanner.tsx'
import { EpisodePoster } from './EpisodePoster.tsx'

describe('ConnBanner', () => {
  it('explains polling and reconnecting without internal details', () => {
    const { rerender } = render(<ConnBanner status="polling" />)
    expect(screen.getByRole('status')).toHaveTextContent('몇 초마다 화면을 갱신')
    rerender(<ConnBanner status="reconnecting" />)
    expect(screen.getByRole('status')).toHaveTextContent('다시 연결하는 중')
    rerender(<ConnBanner status="connected" />)
    expect(screen.getByRole('status')).toHaveTextContent('연결됨')
  })
})

describe('ConfirmButton', () => {
  it('asks first, then confirms; cancel aborts', () => {
    const f = vi.fn()
    render(<ConfirmButton label="삭제" confirmText="정말?" onConfirm={f} />)
    fireEvent.click(screen.getByText('삭제'))
    expect(f).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('취소'))
    fireEvent.click(screen.getByText('삭제'))
    fireEvent.click(screen.getByText('확인'))
    expect(f).toHaveBeenCalledOnce()
  })
})

describe('EpisodePoster', () => {
  it('falls back to typographic poster when the image fails', () => {
    const { container } = render(<EpisodePoster scenario={{ id: 'a', title: '제목', episode: 3, hasPoster: true }} />)
    fireEvent.error(container.querySelector('img')!)
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByRole('img', { name: '제목 표지' })).toHaveTextContent('제목')
    expect(container).not.toHaveTextContent(/EP\.\s*\d/i)
  })
})

describe('ConnBanner: 정상 연결에서는 숨기고 문제일 때만 배너 + 헤더 보정 변수', () => {
  it('hideWhenConnected 이면 connected 에서 아무것도 그리지 않는다', () => {
    const { container } = render(<ConnBanner status="connected" hideWhenConnected />)
    expect(container).toBeEmptyDOMElement()
  })

  it('처음 연결 확인 중에는 끊김이 아닌 중립 문구를 쓴다', () => {
    render(<ConnBanner status="connecting" />)
    expect(screen.getByRole('status')).toHaveTextContent('연결 확인 중')
    expect(screen.getByRole('status')).not.toHaveTextContent('재연결')
  })

  it('배너가 있는 동안 --cf-conn-h 를 설정하고, 숨기거나 사라지면 지운다', () => {
    const { rerender, unmount } = render(<ConnBanner status="polling" hideWhenConnected />)
    expect(document.documentElement.style.getPropertyValue('--cf-conn-h')).toMatch(/^\d+px$/)
    rerender(<ConnBanner status="connected" hideWhenConnected />)
    expect(document.documentElement.style.getPropertyValue('--cf-conn-h')).toBe('')
    rerender(<ConnBanner status="reconnecting" hideWhenConnected />)
    expect(document.documentElement.style.getPropertyValue('--cf-conn-h')).not.toBe('')
    unmount()
    expect(document.documentElement.style.getPropertyValue('--cf-conn-h')).toBe('')
  })
})

it.each([
  ['intro', '★☆☆☆☆', '입문'],
  ['beginner', '★★☆☆☆', '초급'],
  ['intermediate', '★★★☆☆', '중급'],
  ['advanced', '★★★★☆', '고급'],
  ['expert', '★★★★★', '전문가'],
])('난이도 %s의 별과 접근성 이름을 표시한다', (value, stars, label) => {
  render(<Difficulty value={value} />)
  expect(screen.getByRole('img', { name: '난이도 ' + label }).textContent).toBe(value === 'advanced' ? stars : stars + label)
})

it.each([
  ['거짓된 결혼식', '★★☆☆☆'],
  ['완벽한 얼굴', '★★★☆☆'],
  ['방송국 살인사건', '★★★★☆'],
  ['마지막 만찬: 침묵의 상속자들', '★★★★★'],
])('%s 목록과 상세의 편집 난이도를 별로 표시한다', (title, stars) => {
  const scenario = { title, id: 'test', episode: 1, publicSynopsis: '', genres: [], difficulty: 'advanced',
    estimatedMinutes: null, supportedPlayers: [5], props: [], rules: [] }
  const { rerender } = render(<CatalogInfo scenario={scenario} labelId="card" />)
  expect(screen.getByRole('img').textContent).toBe(stars)
  rerender(<CatalogInfo scenario={scenario} />)
  expect(screen.getByRole('img').textContent).toBe(stars)
})

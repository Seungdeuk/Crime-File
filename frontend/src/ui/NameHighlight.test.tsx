import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EvidenceBody } from '../components/EvidenceDetail.tsx'
import { makePlayer } from '../test/gameState.ts'
import { NameHighlights } from './NameHighlight.tsx'
import { SecondsGroup, Tm } from './TimeText.tsx'

const cast = (...names: string[]) => ({
  players: names.map((publicName, i) => makePlayer(i + 1, { publicName })),
})
const marked = () => Array.from(document.querySelectorAll('mark'), (e) => e.textContent)

describe('본문 이름 강조', () => {
  it('조사와 문장부호는 제외하고 성명과 구별되는 짧은 이름을 표시한다', () => {
    const text = '“한유진에게서도, 유진 씨와 윤지호가.” 한유진은 지호에게 갔다. 이유진과 유진상사.'
    const { container } = render(<NameHighlights state={cast('한유진', '윤지호')}><Tm text={text} /></NameHighlights>)
    expect(marked()).toEqual(['한유진', '유진', '윤지호', '한유진', '지호'])
    expect(container.textContent).toBe(text)
  })

  it('같은 이름은 성을 생략하면 표시하지 않고, 겹치는 이름과 특수문자는 원문대로 찾는다', () => {
    const text = '한유진과 이유진, 유진. A+B / A / AAB / <img>'
    const { container } = render(
      <NameHighlights state={cast('한유진', '이유진', 'A', 'A+B', '<img>')}><Tm text={text} /></NameHighlights>,
    )
    expect(marked()).toEqual(['한유진', '이유진', 'A+B', 'A', '<img>'])
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toBe(text)
  })

  it('대화 참여자와 발신자, 메시지에서 이름을 표시하고 초 단위 전환을 유지한다', () => {
    const content = {
      participants: ['한유진', '윤지호'],
      messages: [{ sender: '한유진', text: '윤지호가 12:05:23 도착' }],
    }
    const { container } = render(
      <NameHighlights state={cast('한유진', '윤지호')}>
        <SecondsGroup source={content}>
          <EvidenceBody card={{ title: '대화', content }} token="test" />
        </SecondsGroup>
      </NameHighlights>,
    )
    const expected = ['한유진', '윤지호', '한유진', '윤지호']
    expect(marked()).toEqual(expected)
    expect(container.querySelector('.cf-time')?.textContent).toBe('12:05')
    fireEvent.click(screen.getByRole('button', { name: '초 단위 보기' }))
    expect(container.querySelector('.cf-time')?.textContent).toBe('12:05:23')
    expect(marked()).toEqual(expected)
  })

  it('게임 밖이나 공개 이름이 없을 때는 강조하지 않는다', () => {
    render(<><Tm text="한유진" /><NameHighlights state={cast('  ')}><Tm text="참가자1" /></NameHighlights></>)
    expect(marked()).toEqual([])
  })
})

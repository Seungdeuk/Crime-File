import { jumpToStep } from './jumpToStep.ts'
import { useLayoutEffect, useRef, useState, type TouchEvent } from 'react'
import { StageAction } from './StageAction.tsx'
import type { StateDTO, TruthDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { characterLabel } from '../../game/names.ts'
import { Badge, Button, Doc, Marker } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { CharacterSecrets } from './result/CharacterSecrets.tsx'
import { EvidenceRecord } from './result/EvidenceRecord.tsx'
import { PuzzleRecord } from './result/PuzzleRecord.tsx'
import { RevealSection } from './result/Section.tsx'
import { prefersReducedMotion } from './result/useReducedMotion.ts'

/**
 * 서버가 FINISHED 에서 한 번에 보내는 진상(truth)을 한 단계씩 보여 준다.
 * 아직 열리지 않은 단계는 렌더링하지 않는다(숨김 DOM 없음). reduced-motion 이면 처음부터 전체 표시.
 * 단계: 동기·전말 → 타임라인 → 인물별 비밀 → 전체 증거 기록 → 퍼즐 기록 → 증거별 해설(반전·복선 회수) → 캐릭터별 엔딩
 * 인물별 비밀·전체 증거 기록·퍼즐 기록은 서버가 보낼 때만 단계가 생긴다.
 */
export function TruthPanel({ token, state, truth }: { token: string; state: StateDTO; truth: TruthDTO }) {
  const myId = state.you.characterId
  const labels: string[] = ['동기와 사건 전말']
  // 긴 전말은 원고의 문단 경계에서만 나눈다. 전체 읽기에서는 원문 순서를 그대로 유지한다.
  const storyPages = Math.max(1, truth.story.length)
  for (let i = 1; i < storyPages; i++) labels.push(`사건 전말 ${i + 1} / ${storyPages}`)
  if (truth.timeline.length > 0) labels.push('전체 타임라인')
  const secrets = truth.characterSecrets ?? []
  const record = truth.evidenceRecord ?? null
  if (secrets.length > 0) labels.push('인물별 숨겨진 비밀')
  if (record) labels.push('전체 증거 기록')
  const puzzles = truth.puzzles ?? []
  if (puzzles.length > 0) labels.push('퍼즐 기록')
  if (truth.keyEvidence.length > 0) labels.push('증거별 해설')
  labels.push('캐릭터별 엔딩')
  const total = labels.length
  // null은 전체 보기다. 한 장씩 읽을 때에는 현재 해설만 마운트한다.
  const [page, setPage] = useState<number | null>(() => prefersReducedMotion() ? null : 0)
  const index = page === null ? null : Math.min(page, total - 1)
  const has = (label: string) => index === null ? labels.includes(label) : labels[index] === label
  const endings = [...truth.endings].sort((a, b) => Number(b.characterId === myId) - Number(a.characterId === myId))
  const endingList = useRef<HTMLDivElement>(null)
  const [endingIndex, setEndingIndex] = useState(0)
  const previous = useRef(index)
  useLayoutEffect(() => {
    if (previous.current !== index) jumpToStep('.rs-truth')
    previous.current = index
  }, [index])
  const next = index !== null ? labels[index + 1] : null
  const go = (target: number) => {
    if (!labels[target]) return
    if (target === index) return jumpToStep('.rs-truth')
    setEndingIndex(0)
    setPage(target)
  }
  const move = (step: number) => {
    if (index !== null) go(index + step)
  }

  // 엔딩 카드 가로 스크롤과 확대 뷰어, 증거 필터, 텍스트 선택을 가로채지 않는다.
  const swipe = useRef<{ x: number; y: number } | null>(null)
  const begin = (e: TouchEvent<HTMLElement>) => {
    const t = e.touches[0]
    swipe.current = index !== null && e.touches.length === 1 &&
      !(e.target as Element).closest('button, a, summary, input, select, textarea, .rs-pages, [role="dialog"]')
      ? { x: t.clientX, y: t.clientY }
      : null
  }
  const finish = (e: TouchEvent<HTMLElement>) => {
    const start = swipe.current
    swipe.current = null
    if (!start || e.touches.length || e.changedTouches.length !== 1 || window.getSelection()?.toString()) return
    const dx = e.changedTouches[0].clientX - start.x
    const dy = e.changedTouches[0].clientY - start.y
    if (Math.abs(dx) >= 48 && Math.abs(dx) > 2 * Math.abs(dy)) move(dx < 0 ? 1 : -1)
  }

  return (
    <Doc
      stamp="사건 종결"
      className="rs-truth"
      aria-label="사건의 진상"
      onTouchStart={begin}
      onTouchEnd={finish}
      onTouchCancel={() => { swipe.current = null }}
    >
      <h2 className="cf-title">사건의 진상</h2>
      <div className="rs-reader">
        <span aria-live="polite">{index === null ? '전체 해설' : `해설 ${index + 1} / ${total}`}</span>
        <Button small onClick={() => {
          if (index === null) setEndingIndex(0)
          setPage(index === null ? 0 : null)
        }}>
          {index === null ? '한 장씩 보기' : '한 번에 모두 보기'}
        </Button>
      </div>
      {(index === null || index < storyPages) && (
        <RevealSection key={index ?? 'all'} title={index ? labels[index] : '범행 동기와 사건 전말'} animate>
          <SecondsGroup source={[truth.motive, truth.story]}>
            {(index === null || index === 0) && (
              <>
                {truth.truthImage && <GameImage image={truth.truthImage} token={token} fallbackAlt="사건의 진상" />}
                <h4>동기</h4>
                <p className="rs-story"><Tm text={truth.motive} /></p>
                {truth.story.length > 0 && <h4>전말{index === 0 && storyPages > 1 && ` 1 / ${storyPages}`}</h4>}
              </>
            )}
            {(index === null ? truth.story : truth.story.slice(index, index + 1)).map((p, i) => (
              <p className="rs-story" key={i}><Tm text={p} /></p>
            ))}
          </SecondsGroup>
        </RevealSection>
      )}

      {has('전체 타임라인') && (
        <RevealSection title="전체 타임라인" animate>
          <SecondsGroup source={truth.timeline}>
            <ul className="rs-timeline">
              {truth.timeline.map((t, i) => (
                <li key={i}>
                  <time><Tm text={t.time} /></time>
                  <span><Tm text={t.text} /></span>
                </li>
              ))}
            </ul>
          </SecondsGroup>
        </RevealSection>
      )}

      {has('인물별 숨겨진 비밀') && (
        <RevealSection title="인물별 숨겨진 비밀" animate>
          <SecondsGroup source={secrets}>
            <CharacterSecrets state={state} secrets={secrets} />
          </SecondsGroup>
        </RevealSection>
      )}

      {record && has('전체 증거 기록') && (
        <RevealSection title="전체 증거 기록" animate>
          <EvidenceRecord token={token} record={record} />
        </RevealSection>
      )}

      {has('퍼즐 기록') && (
        <RevealSection title="퍼즐 기록" animate>
          <SecondsGroup source={puzzles}>
            <PuzzleRecord token={token} puzzles={puzzles} />
          </SecondsGroup>
        </RevealSection>
      )}

      {has('증거별 해설') && (
        <RevealSection title="증거별 해설 (복선 회수)" animate>
          <SecondsGroup source={truth.keyEvidence}>
          <ul className="rs-evidence">
            {truth.keyEvidence.map((k, i) => (
              <li key={i}>
                <Marker>{i + 1}</Marker>
                <div>
                  <strong><Tm text={k.title} /></strong>
                  <p><Tm text={k.explanation} /></p>
                </div>
              </li>
            ))}
          </ul>
          </SecondsGroup>
        </RevealSection>
      )}

      {has('캐릭터별 엔딩') && (
        <RevealSection title="캐릭터별 엔딩" animate>
          <SecondsGroup source={endings.map((e) => e.text)}>
          {endings.length > 1 && (
            <div className="rs-people" role="group" aria-label="인물별 엔딩 선택">
              {endings.map((e, index) => (
                <Button small key={e.characterId} aria-pressed={endingIndex === index} onClick={() => {
                  const list = endingList.current
                  list?.scrollTo?.({ left: list.clientWidth * index, behavior: prefersReducedMotion() ? 'instant' : 'smooth' })
                }}>{characterLabel(state, e.characterId)}</Button>
              ))}
            </div>
          )}
          <div className="rs-pages" ref={endingList} onScroll={({ currentTarget }) => {
            if (currentTarget.clientWidth) setEndingIndex(Math.round(currentTarget.scrollLeft / currentTarget.clientWidth))
          }}>
          {endings.map((e) => {
            const mine = e.characterId === myId
            return (
              <div key={e.characterId} className={`rs-ending${mine ? ' rs-ending--mine' : ''}`}>
                <strong>
                  {characterLabel(state, e.characterId)}
                  {mine && <Badge tone="host">내 엔딩</Badge>}
                </strong>
                {e.image && <GameImage image={e.image} token={token} fallbackAlt={`${characterLabel(state, e.characterId)}의 엔딩`} />}
                <p><Tm text={e.text} /></p>
              </div>
            )
          })}
          </div>
          </SecondsGroup>
        </RevealSection>
      )}

      <StageAction status={
        <label className="rs-contents">
          <span>목차 ▾</span>
          {index !== null && <span aria-label="해설 페이지">{index + 1} / {total}</span>}
          <select aria-label="해설 목차" value="" onChange={e => {
            if (e.target.value !== '') go(Number(e.target.value))
          }}>
            <option disabled value="">해설 한 장으로 이동</option>
            {labels.map((title, i) => <option key={title} value={i}>{i + 1}. {title}</option>)}
          </select>
        </label>
      }>
          {index !== null && index > 0 && <Button className="rs-prev" onClick={() => move(-1)}>이전</Button>}
          {next && <Button tone="primary" className="rs-next" onClick={() => move(1)}>다음: {next}</Button>}
          {!next && <Button className="rs-next" onClick={() => jumpToStep('.rs-truth')}>해설 맨 위로</Button>}
      </StageAction>
    </Doc>
  )
}

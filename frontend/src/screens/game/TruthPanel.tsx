import { jumpToStep } from './jumpToStep.ts'
import { useLayoutEffect, useRef, useState } from 'react'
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
  const [shown, setShown] = useState(() => (prefersReducedMotion() ? total : 1))
  const visible = Math.min(shown, total)
  const has = (label: string) => labels.indexOf(label) !== -1 && labels.indexOf(label) < visible
  const endings = [...truth.endings].sort((a, b) => Number(b.characterId === myId) - Number(a.characterId === myId))
  const endingList = useRef<HTMLDivElement>(null)
  const [endingIndex, setEndingIndex] = useState(0)
  const previous = useRef(visible)
  useLayoutEffect(() => {
    if (visible > previous.current) jumpToStep(`.rs-truth > .rs-section:nth-of-type(${previous.current + 1})`)
    previous.current = visible
  }, [visible])
  const next = visible < total ? labels[visible] : null

  return (
    <Doc stamp="사건 종결" className="rs-truth" aria-label="사건의 진상">
      <h2 className="cf-title">사건의 진상</h2>
      {has('동기와 사건 전말') && (
        <RevealSection title="범행 동기와 사건 전말" animate>
          <SecondsGroup source={[truth.motive, truth.story]}>
            {truth.truthImage && <GameImage image={truth.truthImage} token={token} fallbackAlt="사건의 진상" />}
            <h4>동기</h4>
            <p><Tm text={truth.motive} /></p>
            <h4>전말</h4>
            {truth.story.map((p, i) => (
              <p key={i}><Tm text={p} /></p>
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

      {next && (
        <StageAction>
          <Button tone="primary" onClick={() => setShown(visible + 1)}>
            다음: {next}
          </Button>
          <Button onClick={() => setShown(total)}>한 번에 모두 보기</Button>
        </StageAction>
      )}
    </Doc>
  )
}

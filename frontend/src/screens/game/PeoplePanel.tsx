import { useState } from 'react'
import { CharacterMemo } from '../../components/CharacterMemo.tsx'
import { ProfileImage } from '../../components/ProfileImage.tsx'
import { EvidenceDetail } from '../../components/EvidenceDetail.tsx'
import { evidenceTitle, relatedEvidence } from '../../components/evidenceUtils.ts'
import { boardAvailable, playerLabel } from '../../game/names.ts'
import type { ImageDTO, StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { characterLabel } from '../../game/names.ts'
import { Badge, Button, Card, Icon, Sheet } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { PeopleMap } from './PeopleMap.tsx'

function Figure({ image, token, alt, caption }: { image: ImageDTO | null | undefined; token: string; alt: string; caption: string }) {
  if (!image) return null
  return (
    <figure className="gm-figure">
      <GameImage image={image} token={token} fallbackAlt={alt} />
      <figcaption>{caption}</figcaption>
    </figure>
  )
}

/** 사건 자료(피해자 초상화, 브리핑 이미지, 라운드 이미지). */
/** skip: 같은 이미지를 진행 탭이 이미 보여 줄 때 중복 마운트(=중복 요청)를 피한다. 'all' 은 전부, 'currentRound' 는 이번 라운드 이미지만 뺀다. */
export type SkipImages = 'all' | 'currentRound'

export function CaseImages({
  token,
  state,
  onlyCurrentRound = false,
  skip,
}: {
  token: string
  state: StateDTO
  onlyCurrentRound?: boolean
  skip?: SkipImages
}) {
  const im = state.images
  if (!im || skip === 'all') return null
  const rounds = (im.rounds ?? []).filter((r) =>
    onlyCurrentRound ? r.roundId === state.phase?.roundId : skip === 'currentRound' ? r.roundId !== state.phase?.roundId : true,
  )
  // 사건 현장 그림은 rounds 에도 들어 있다. 두 번 보이지 않게 따로 이름 붙여 보여 준다.
  const others = rounds.filter((r) => r.image.url !== im.scene?.url)
  const scene = onlyCurrentRound || (skip === 'currentRound' && state.phase?.type === 'scene') ? null : im.scene
  if (!scene && (onlyCurrentRound || (!im.victimPortrait && !im.briefing)) && others.length === 0) return null
  return (
    <Card aria-label="사건 자료">
      <h2>사건 자료</h2>
      <div className="gm-gallery">
        {!onlyCurrentRound && <Figure image={im.victimPortrait} token={token} alt="피해자 초상화" caption="피해자" />}
        {!onlyCurrentRound && <Figure image={im.briefing} token={token} alt="사건 브리핑 이미지" caption="사건 브리핑" />}
        <Figure image={scene} token={token} alt="사건 현장" caption="사건 현장" />
        {others.map((r) => (
          <Figure key={r.roundId} image={r.image} token={token} alt="라운드 이미지" caption="이번 라운드 자료" />
        ))}
      </div>
    </Card>
  )
}

export function PeoplePanel({ state, token, skipImages }: { state: StateDTO; token: string; skipImages?: SkipImages }) {
  const me = state.you.playerId
  const [opened, setOpened] = useState<string | null>(null)
  const card = boardAvailable(state) && opened
    ? [...(state.evidence?.mine ?? []), ...(state.evidence?.shared ?? [])].find(item => item.ref === opened)
    : undefined
  return (
    <>
      <Card aria-label="등장인물">
        <h2>등장인물</h2>
        <SecondsGroup source={[state.victim, state.players.map((p) => [p.publicBio, p.victimTie, p.publicRelations])]}>
        {state.victim && (
          <p className="gm-victim">
            <strong>피해자 {state.victim.name}</strong>
            {state.victim.intro && <> — <Tm text={state.victim.intro} /></>}
          </p>
        )}
        <ul className="gm-people">
          {[...state.players]
            .sort((a, b) => a.seatNo - b.seatNo)
            .map((p) => (
              <li key={p.playerId} className={`gm-person${p.playerId === me ? ' gm-person--me' : ''}`}>
                <div className="gm-person__pic">
                  <ProfileImage player={p} token={token} />
                </div>
                <div className="gm-person__body">
                  <p className="gm-person__name">
                    <strong>{playerLabel(p)}</strong>{' '}
                    {p.playerId === me && <Badge tone="host">나</Badge>}{' '}
                    {p.isHost && <Badge>방장</Badge>}
                  </p>
                  <p className="muted">
                    좌석 {p.seatNo}
                    {p.job && <> · {p.job}</>}
                    {p.age != null && <> · {p.age}세</>}
                  </p>
                  <p className="gm-person__conn">
                    <Icon name="wifi" size={14} /> {p.connected ? '접속 중' : '접속 끊김'}
                  </p>
                  {p.publicBio && <p><Tm text={p.publicBio} /></p>}
                  {p.victimTie && <p className="gm-victim-tie">피해자와의 관계: <Tm text={p.victimTie} /></p>}
                  {p.publicRelations && p.publicRelations.length > 0 && (
                    <div className="gm-rels">
                      <p className="gm-rels__title">공개된 관계</p>
                      <ul aria-label="공개된 관계">
                        {p.publicRelations.map((r, i) => (
                          <li key={i}>
                            <strong>→ {characterLabel(state, r.to)}</strong>
                            {r.label && <span className="muted"><Tm text={r.label} /></span>}
                            <span><Tm text={r.text} /></span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
                {boardAvailable(state) && (
                  <div className="gm-person__notes">
                    {p.characterId && (
                      <details>
                        <summary>관련 단서</summary>
                        <p className="muted">열람 가능한 자료에서 이름이 직접 언급된 경우만 표시합니다.</p>
                        {relatedEvidence(state, p.characterId).map(item => (
                          <Button small block key={item.ref} onClick={() => setOpened(item.ref)}>
                            {evidenceTitle(item)}
                          </Button>
                        ))}
                      </details>
                    )}
                    <CharacterMemo player={p} />
                  </div>
                )}
              </li>
            ))}
        </ul>
        </SecondsGroup>
      </Card>
      <details className="gm-more">
        <summary>전체 관계도 보기</summary>
        <PeopleMap state={state} token={token} />
      </details>
      <CaseImages token={token} state={state} skip={skipImages} />
      <Sheet open={!!card} title={card ? evidenceTitle(card) : '관련 단서'} onClose={() => setOpened(null)}>
        {card && <EvidenceDetail card={card} token={token} />}
      </Sheet>
    </>
  )
}

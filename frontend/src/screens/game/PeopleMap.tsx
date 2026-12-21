import { playerLabel } from '../../game/names.ts'
import type { PlayerDTO, StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { Paragraphs } from '../../components/Paragraphs.tsx'
import { RelationMap, type MapEdge } from '../../components/RelationMap.tsx'
import { characterLabel } from '../../game/names.ts'
import { Card } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'

/** 관계도의 피해자 자리. 인물 id 와 겹치지 않는 값. */
const VICTIM_NODE = ' victim'

const nameOf = (p: PlayerDTO) => playerLabel(p)
const idOf = (p: PlayerDTO) => p.characterId ?? p.playerId

/** 전체 관계도: 가운데 피해자, 참가자는 좌석 순. 선은 공개된 것만이다. 글 목록은 아래 "등장인물" 이다. */
export function PeopleMap({ state, token }: { state: StateDTO; token: string }) {
  const players = [...state.players].sort((a, b) => a.seatNo - b.seatNo)
  const victimName = state.victim?.name ?? '피해자'
  const portrait = state.images?.victimPortrait
  const edges: MapEdge[] = players.flatMap((p) => [
    ...(p.victimTie ? [{ from: idOf(p), to: VICTIM_NODE, label: p.victimTie }] : []),
    ...(p.publicRelations ?? []).map((r) => ({ from: idOf(p), to: r.to, label: r.label })),
  ])
  const detail = (id: string) => {
    if (id === VICTIM_NODE) {
      return (
        <SecondsGroup source={state.victim}>
          {portrait && <GameImage image={portrait} token={token} fallbackAlt="피해자 초상화" />}
          {state.victim?.intro ? <Paragraphs text={state.victim.intro} /> : <p className="muted">공개된 소개가 없습니다.</p>}
        </SecondsGroup>
      )
    }
    const p = players.find((x) => idOf(x) === id)
    if (!p) return null
    const rows = [
      ...(p.publicRelations ?? []).map((r) => ({ head: `→ ${characterLabel(state, r.to)}`, ...r })),
      ...players.flatMap((q) => (q.publicRelations ?? []).filter((r) => r.to === id).map((r) => ({ head: `← ${characterLabel(state, idOf(q))}`, ...r }))),
    ]
    return (
      <SecondsGroup source={[p.publicBio, p.victimTie, rows]}>
        <p className="muted">
          좌석 {p.seatNo}
          {p.job ? ` · ${p.job}${p.age != null ? `, ${p.age}세` : ''}` : ''}
        </p>
        {p.publicBio && <Paragraphs text={p.publicBio} />}
        {p.victimTie && <p>피해자와의 관계: <Tm text={p.victimTie} /></p>}
        {rows.map((r, i) => (
          <p key={i}>
            <strong>{r.head}</strong>
            {r.label && <> · <Tm text={r.label} /></>}
            <br />
            <Tm text={r.text} />
          </p>
        ))}
      </SecondsGroup>
    )
  }
  return (
    <Card aria-label="관계도">
      <h2>관계도</h2>
      <p className="muted">인물을 누르면 공개된 정보를 볼 수 있습니다. 위 인물 카드에서도 관계를 확인할 수 있습니다.</p>
      <RelationMap
        label="전체 관계도"
        token={token}
        center={{ id: VICTIM_NODE, name: victimName, image: portrait }}
        others={players.map((p) => ({ id: idOf(p), name: nameOf(p), image: p.portrait }))}
        edges={edges}
        detail={detail}
      />
    </Card>
  )
}

import { useState } from 'react'
import type { RoleCardDTO, RoleTimelineDTO, StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { Paragraphs } from '../../components/Paragraphs.tsx'
import { RelationMap, type MapEdge } from '../../components/RelationMap.tsx'
import { Badge } from '../../ui/index.tsx'
import { Tm } from '../../ui/TimeText.tsx'
import { NameText } from '../../ui/NameHighlight.tsx'

export type RoleSection = 'core' | 'relations' | 'movements' | 'secrets' | 'script'

function List({ items }: { items: string[] }) {
  if (items.length === 0) return <p className="muted">없음</p>
  return (
    <ul>
      {items.map((t, i) => (
        <li key={i} className="cf-pre"><Tm text={t} /></li>
      ))}
    </ul>
  )
}

function Block({ title, items, keepEmpty }: { title: string; items?: string[] | null; keepEmpty?: boolean }) {
  if (!keepEmpty && (!items || items.length === 0)) return null
  return (
    <>
      <h4>{title}</h4>
      <List items={items ?? []} />
    </>
  )
}

/**
 * 말하기 지침. 범인과 무고한 사람이 같은 위치·같은 모양이어야 어깨너머로 구별되지 않는다. 다른 것은 글뿐이다.
 */
function SpeakingGuide({ role }: { role: RoleCardDTO }) {
  const culprit = role.culpritBrief !== undefined && role.culpritBrief !== null
  const text = [role.actingNotes, role.answerGuide, role.culpritBrief].filter((t): t is string => !!t)
  return (
    <section className="gm-key gm-key--guide" aria-label="말하기 지침">
      <h4>말하기 지침</h4>
      <p>
        <strong>{culprit ? '당신은 범인입니다. 거짓말할 수 있습니다.' : '당신은 범인이 아닙니다. 질문받으면 아는 사실대로 답하세요.'}</strong>
      </p>
      <Paragraphs text={text} />
    </section>
  )
}

function Goal({ goal }: { goal: string }) {
  return (
    <section className="gm-key gm-key--goal" aria-label="개인 목표">
      <h4>개인 목표</h4>
      <Paragraphs text={goal} />
    </section>
  )
}

interface Props {
  role: RoleCardDTO
  state: StateDTO
  token: string
}

const nameOf = (state: StateDTO, id: string): string => state.players.find((p) => p.characterId === id)?.publicName ?? id

function Updates({ role, token }: { role: RoleCardDTO; token: string }) {
  if (role.privateUpdates.length === 0) return null
  return (
    <>
      <h4>추가 정보</h4>
      {role.privateUpdates.map((u) => (
        <div key={u.id} className="gm-update">
          <strong><NameText text={u.title} /></strong>
          <Paragraphs text={u.body} />
          {u.image && <GameImage image={u.image} token={token} fallbackAlt={u.title} />}
        </div>
      ))}
    </>
  )
}

function Identity({ role, state, token }: Props) {
  const portrait = state.players.find((p) => p.characterId === state.you.characterId)?.portrait
  return (
    <div className="gm-ident">
      {portrait && (
        <div className="gm-ident__pic">
          <GameImage image={portrait} token={token} fallbackAlt={`${role.character.name} 초상화`} />
        </div>
      )}
      <h3>
        {role.character.name}
        <span className="cf-doc__meta"> ({role.character.age}세, {role.character.job})</span>
      </h3>
    </div>
  )
}

function Relations({ role, state }: { role: RoleCardDTO; state: StateDTO }) {
  if (role.relations.length === 0) return <p className="muted">없음</p>
  return (
    <ul>
      {role.relations.map((r, i) => (
        <li key={i}>
          <strong>{nameOf(state, r.to)}</strong>
          {r.public !== undefined && (
            <>
              {' '}
              <Badge tone={r.public ? 'ok' : 'default'}>{r.public ? '공개' : '나만 봄'}</Badge>
            </>
          )}
          {r.label && <p className="gm-rel-label"><Tm text={r.label} /></p>}
          <Paragraphs text={r.text} />
        </li>
      ))}
    </ul>
  )
}

function OthersRelations({ state }: { state: StateDTO }) {
  const rows = state.players
    .filter((p) => p.characterId !== state.you.characterId)
    .flatMap((p) => (p.publicRelations ?? []).map((r) => ({ from: p.publicName ?? p.nickname, to: nameOf(state, r.to), text: r.text })))
  if (rows.length === 0) return null
  return (
    <>
      <h4>다른 인물의 공개 관계</h4>
      <ul>
        {rows.map((r, i) => (
          <li key={i}>
            <strong>{r.from} → {r.to}</strong>
            <Paragraphs text={r.text} />
          </li>
        ))}
      </ul>
    </>
  )
}

const ME_VICTIM = ' victim'

/** 개인 관계도: 나를 중심으로 피해자와 다른 참가자(좌석 순). 역할 카드를 연 동안에만 그려진다. */
function MyMap({ role, state, token }: Props) {
  const me = state.you.characterId ?? role.character.id
  const others = [...state.players].sort((a, b) => a.seatNo - b.seatNo).filter((p) => p.characterId && p.characterId !== me)
  const victimName = state.victim?.name ?? '피해자'
  const edges: MapEdge[] = [
    ...(role.relationToVictim ? [{ from: me, to: ME_VICTIM, own: true }] : []),
    ...role.relations.map((r) => ({ from: me, to: r.to, label: r.label, own: r.public === false })),
  ]
  const detail = (id: string) => {
    if (id === ME_VICTIM) return <Paragraphs text={role.relationToVictim} />
    if (id === me) return <Paragraphs text={role.character.persona} />
    const mine = role.relations.filter((r) => r.to === id)
    const bio = others.find((p) => p.characterId === id)?.publicBio
    return (
      <>
        {bio && <Paragraphs text={bio} />}
        {mine.length === 0 && <p className="muted">내 역할 카드에 적힌 관계가 없습니다.</p>}
        {mine.map((r, i) => (
          <div key={i}>
            {r.public !== undefined && <Badge tone={r.public ? 'ok' : 'default'}>{r.public ? '공개' : '나만 봄'}</Badge>}
            <Paragraphs text={r.text} />
          </div>
        ))}
      </>
    )
  }
  return (
    <RelationMap
      label="내 관계도"
      token={token}
      center={{ id: me, name: role.character.name, image: state.players.find((p) => p.characterId === me)?.portrait }}
      others={[
        { id: ME_VICTIM, name: victimName, image: state.images?.victimPortrait },
        ...others.map((p) => ({ id: p.characterId!, name: p.publicName ?? p.nickname, image: p.portrait })),
      ]}
      edges={edges}
      detail={detail}
    />
  )
}

/** 글에 그 인물의 이름(전체 또는 성을 뺀 이름)이 나오는가. */
function mentions(text: string, name: string): boolean {
  if (text.includes(name)) return true
  const given = name.includes(' ') ? name.split(' ').pop()! : /^[가-힣]{3,4}$/.test(name) ? name.slice(1) : ''
  return given.length >= 2 && text.includes(given)
}

function TimelineItem({ entry, people }: { entry: RoleTimelineDTO; people: string[] }) {
  const [open, setOpen] = useState(false)
  return (
    <li>
      <button type="button" className="gm-timeline__when" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <strong><Tm text={entry.time} /></strong>
        {entry.place && <span className="cf-doc__meta"><Tm text={entry.place} /></span>}
        <span className="gm-timeline__more">{open ? '접기' : '펼치기'}</span>
      </button>
      <div className={open ? 'gm-timeline__body' : 'gm-timeline__body gm-timeline__body--folded'}>
        <Paragraphs text={entry.text} />
      </div>
      {people.length > 0 && <p className="gm-timeline__people">관련 인물: {people.join(', ')}</p>}
    </li>
  )
}

/** 세로 행적 타임라인. `met` 이 없으면 본문에 나온 출연자 이름으로 관련 인물을 표시한다 (좌석 순). */
function Timeline({ entries, state }: { entries: RoleTimelineDTO[]; state: StateDTO }) {
  const cast = [...state.players].sort((a, b) => a.seatNo - b.seatNo).filter((p) => p.characterId !== state.you.characterId && p.publicName)
  const people = (t: RoleTimelineDTO) =>
    t.met?.length ? t.met.map((id) => nameOf(state, id)) : cast.filter((p) => mentions(t.text, p.publicName!)).map((p) => p.publicName!)
  return (
    <ol className="gm-timeline">
      {entries.map((t, i) => (
        <TimelineItem key={i} entry={t} people={people(t)} />
      ))}
    </ol>
  )
}

/** 구조화된 역할인지. 범인과 무고한 사람의 행적 탭이 같은 모양이 되도록, 구조화된 역할은 빈 칸도 제목을 남긴다. */
const isStructured = (r: RoleCardDTO): boolean =>
  !!(r.summary || r.timeline || r.heard || r.guesses || r.unknowns || r.answerGuide || r.fullScript)

export function RoleSections({ section, role, state, token }: Props & { section: RoleSection }) {
  switch (section) {
    case 'core':
      return (
        <>
          <Identity role={role} state={state} token={token} />
          <Paragraphs text={role.character.persona} />
          <Updates role={role} token={token} />
          <h4>피해자와의 관계</h4>
          <Paragraphs text={role.relationToVictim} />
          <Block title="요약" items={role.summary} />
          <Goal goal={role.goal} />
          <SpeakingGuide role={role} />
        </>
      )
    case 'relations':
      return (
        <>
          <MyMap role={role} state={state} token={token} />
          <h4>피해자와의 관계</h4>
          <Badge>나만 봄</Badge>
          <Paragraphs text={role.relationToVictim} />
          <h4>다른 인물과의 관계</h4>
          <Relations role={role} state={state} />
          <OthersRelations state={state} />
        </>
      )
    case 'movements':
      return (
        <>
          <h4>사건 당시 행적</h4>
          {role.timeline && role.timeline.length > 0 ? (
            <Timeline entries={role.timeline} state={state} />
          ) : (
            <Paragraphs text={role.whereabouts} />
          )}
          <Block title="직접 아는 것" items={role.knownFacts} keepEmpty={isStructured(role)} />
          <Block title="들은 것" items={role.heard} keepEmpty={isStructured(role)} />
          <Block title="추측" items={role.guesses} keepEmpty={isStructured(role)} />
          <Block title="모르는 것" items={role.unknowns} keepEmpty={isStructured(role)} />
        </>
      )
    case 'secrets':
      return (
        <section className="gm-key gm-key--secret" aria-label="나만의 비밀">
          <h4>나만의 비밀</h4>
          {role.secrets.length > 0 ? <List items={role.secrets} /> : <p>따로 표시된 비밀이 없습니다. 원문을 확인하세요.</p>}
        </section>
      )
    case 'script':
      if (role.fullScript && role.fullScript.length > 0) return <Paragraphs text={role.fullScript} />
      return (
        <>
          <Identity role={role} state={state} token={token} />
          <Paragraphs text={role.character.persona} />
          <h4>피해자와의 관계</h4>
          <Paragraphs text={role.relationToVictim} />
          <h4>다른 인물과의 관계</h4>
          <Relations role={role} state={state} />
          <h4>사건 당시 행적</h4>
          <Paragraphs text={role.whereabouts} />
          <h4>내가 아는 사실</h4>
          <List items={role.knownFacts} />
          <h4>나만의 비밀</h4>
          <List items={role.secrets} />
          <Goal goal={role.goal} />
          <SpeakingGuide role={role} />
          <Updates role={role} token={token} />
        </>
      )
  }
}

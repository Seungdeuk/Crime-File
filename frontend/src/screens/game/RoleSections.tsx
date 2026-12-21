import { useState } from 'react'
import type { RoleCardDTO, RoleTimelineDTO, StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { FactList } from '../../components/FactList.tsx'
import { Paragraphs } from '../../components/Paragraphs.tsx'
import { RelationMap, type MapEdge } from '../../components/RelationMap.tsx'
import { playerLabel } from '../../game/names.ts'
import { Badge } from '../../ui/index.tsx'
import { Tm } from '../../ui/TimeText.tsx'
import { NameText } from '../../ui/NameHighlight.tsx'

export type RoleSection = 'core' | 'relations' | 'secrets' | 'movements' | 'acting'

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
function SpeakingRule({ role }: { role: RoleCardDTO }) {
  const culprit = role.culpritBrief !== undefined && role.culpritBrief !== null
  return <p><strong>{culprit ? '당신은 범인입니다. 거짓말할 수 있습니다.' : '당신은 범인이 아닙니다. 질문받으면 아는 사실대로 답하세요.'}</strong></p>
}

function SpeakingGuide({ role }: { role: RoleCardDTO }) {
  const text = [role.actingNotes, role.answerGuide, role.culpritBrief].filter((t): t is string => !!t)
  return (
    <section className="gm-key gm-key--guide" aria-label="말하기 지침">
      <h4>말하기 지침</h4>
      <SpeakingRule role={role} />
      <FactList text={text.join('\n')} />
    </section>
  )
}

function Goal({ goal }: { goal: string }) {
  return (
    <section className="gm-key gm-key--goal" aria-label="개인 목표">
      <h4>개인 목표</h4>
      <FactList text={goal} />
    </section>
  )
}

interface Props {
  role: RoleCardDTO
  state: StateDTO
  token: string
}

const nameOf = (state: StateDTO, id: string): string => state.players.find((p) => p.characterId === id)?.publicName ?? id
const labelOf = (state: StateDTO, id: string): string => {
  const player = state.players.find((p) => p.characterId === id)
  return player ? playerLabel(player) : id
}

/** 예시 대사에는 공개된 이름·직업만 사용한다. 비공개 서술은 대사로 변환하지 않는다. */
function Acting({ role, state }: { role: RoleCardDTO; state: StateDTO }) {
  const { character, relations, relationToVictim } = role
  const other = relations.filter((r) => r.public === true)
    .map((r) => state.players.find((p) => p.characterId === r.to)?.publicName).find(Boolean)
    ?? state.players.find((p) => p.characterId !== character.id && p.publicName)?.publicName
  const victim = state.victim?.name ?? '피해자'
  return (
    <>
      <h4>연기 힌트 · 선택</h4>
      <ul>
        <li><strong>성격과 말투</strong> · 한 가지 특징을 골라 말의 속도나 길이로 표현해 보세요.<FactList text={character.persona} /></li>
        <li><strong>피해자를 떠올릴 때</strong> · 이 관계에서 느낀 감정을 한 단어로 정해 보세요.<FactList text={relationToVictim} /></li>
        <li><strong>사건 직후</strong> · {victim} 이야기가 나오면 잠시 숨을 고르고, 사건 전과 달라진 기분을 목소리에 담아 보세요.</li>
        <li><strong>다른 인물을 대할 때</strong> · 관계 카드에서 확인한 친밀도에 맞춰 호칭과 말투를 골라 보세요.</li>
        <li><strong>의심받을 때</strong> · 어떤 대목이 의심스러운지 물은 뒤, 직접 본 일과 전해 들은 말을 구분하세요.</li>
        <li><strong>비밀을 물으면</strong> · 먼저 밝힐 필요는 없어요. 직접 질문에는 아는 대로 답하세요. 범인만 거짓말할 수 있고, 누구도 없는 사실이나 증거를 만들 수 없어요.</li>
      </ul>
      <h4>대화 예시</h4>
      <ul>
        <li>“저는 {character.name}입니다. 직업은 {character.job}입니다.”</li>
        <li>“{other ? `${other} 씨, ` : ''}그때 직접 보신 건가요? 제가 기억하는 순서와 맞춰 보고 싶어요.”</li>
      </ul>
    </>
  )
}

function Updates({ role, token }: { role: RoleCardDTO; token: string }) {
  if (role.privateUpdates.length === 0) return null
  return (
    <>
      <h4>추가 정보</h4>
      {role.privateUpdates.map((u) => (
        <div key={u.id} className="gm-update">
          <strong><NameText text={u.title} /></strong>
          <FactList text={u.body} />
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
        {playerLabel({ ...state.you, publicName: role.character.name })}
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
          <strong>{labelOf(state, r.to)}</strong>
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
    .flatMap((p) => (p.publicRelations ?? []).map((r) => ({ from: playerLabel(p), to: labelOf(state, r.to), text: r.text })))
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
      center={{ id: me, name: playerLabel({ ...state.you, publicName: role.character.name }), image: state.players.find((p) => p.characterId === me)?.portrait }}
      others={[
        { id: ME_VICTIM, name: victimName, image: state.images?.victimPortrait },
        ...others.map((p) => ({ id: p.characterId!, name: playerLabel(p), image: p.portrait })),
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
          <FactList text={role.character.persona} />
          {role.character.publicBio && (
            <details className="role-original">
              <summary>공개된 인물 소개</summary>
              <FactList text={role.character.publicBio} />
            </details>
          )}
          <SpeakingRule role={role} />
          <Updates role={role} token={token} />
          <Block title="요약" items={role.summary} />
          <Goal goal={role.goal} />
        </>
      )
    case 'relations':
      return (
        <>
          <MyMap role={role} state={state} token={token} />
          <h4>피해자와의 관계</h4>
          <Badge>나만 봄</Badge>
          <FactList text={role.relationToVictim} />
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
            <>
              <Timeline entries={role.timeline} state={state} />
              {role.whereabouts && <Statement text={role.whereabouts} />}
            </>
          ) : (
            <FactList text={role.whereabouts} />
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
          {role.secrets.length > 0 ? <List items={role.secrets} /> : <p>따로 표시된 비밀이 없습니다. 연기 카드에서 원문을 확인하세요.</p>}
        </section>
      )
    case 'acting':
      return (
        <>
          <SpeakingGuide role={role} />
          <Acting role={role} state={state} />
          <Original role={role} state={state} token={token} />
        </>
      )
  }
}

function Statement({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="role-original" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>행적 진술 원문</summary>
      {open && <FactList text={text} />}
    </details>
  )
}

function Original({ role, state, token }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <details className="role-original" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>역할 대본 원문</summary>
      {open && (role.fullScript?.length ? <Paragraphs text={role.fullScript} /> : (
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
          <Updates role={role} token={token} />
        </>
      ))}
    </details>
  )
}

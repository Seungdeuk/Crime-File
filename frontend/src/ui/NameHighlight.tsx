import { createContext, useContext, useMemo, type ReactNode } from 'react'
import type { StateDTO } from '../api/types.ts'

const Names = createContext<RegExp | null>(null)

function namePattern(names: string[]) {
  const words = new Set(names)
  // 성을 뺀 두 글자 이름은 공개 인물 중 한 사람만 가리킬 때 사용한다.
  for (const name of names) {
    if (!/^[가-힣]{3}$/.test(name)) continue
    const given = name.slice(1)
    if (names.filter((n) => n.endsWith(given)).length === 1) words.add(given)
  }
  if (!words.size) return null
  const alternatives = [...words]
    .sort((a, b) => b.length - a.length)
    .map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('|')
  // 조사와 호칭은 글자색을 그대로 둔다. 단어 중간이나 다른 인물의 성명 안에서는 매치하지 않는다.
  const boundary = '[^\\p{L}\\p{N}_]'
  const suffix = '(?:씨|님|아|야)?(?:이|가|은|는|의|을|를|과|와|에게서?|한테서?|께서?|으로|로|도|만|부터|까지|처럼|보다|조차|마저|하고|이?랑|이?라[고는]?|이?다|입니다|이었다|였다)?(?:도|만|은|는)?'
  return new RegExp('(?<![\\p{L}\\p{N}_])(' + alternatives + ')(?=' + suffix + '(?:' + boundary + '|$))', 'u')
}

/** 해당 방에서 이미 공개된 인물만 사용한다. 닉네임이나 비공개 역할 정보는 참조하지 않는다. */
export function NameHighlights({ state, children }: { state: Pick<StateDTO, 'players' | 'victim'>; children: ReactNode }) {
  const { players, victim } = state
  const pattern = useMemo(() => namePattern(
    [...players.map((p) => p.publicName), victim?.name].map((n) => n?.trim() ?? '').filter(Boolean),
  ), [players, victim?.name])
  return <Names.Provider value={pattern}>{children}</Names.Provider>
}

export function NameText({ text }: { text: string }) {
  const pattern = useContext(Names)
  if (!pattern || !text) return text
  return text.split(pattern).map((part, i) =>
    i % 2 ? <mark key={i} className="cf-name-mark">{part}</mark> : part,
  )
}

import { useState } from 'react'
import type { CharacterSecretDTO, StateDTO } from '../../../api/types.ts'
import { characterLabel } from '../../../game/names.ts'
import { Button } from '../../../ui/index.tsx'
import { Tm } from '../../../ui/TimeText.tsx'

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null
  return (
    <>
      <h4>{title}</h4>
      <ul>
        {items.map((t, i) => (
          <li key={i}><Tm text={t} /></li>
        ))}
      </ul>
    </>
  )
}

/** 종료 후 인물별 공개. 서버가 보낸 순서(출연 순서) 그대로, 처음에는 접어 둔다. */
export function CharacterSecrets({ state, secrets }: { state: StateDTO; secrets: CharacterSecretDTO[] }) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set<string>())
  const set = (id: string, on: boolean) =>
    setOpen((prev) => {
      if (prev.has(id) === on) return prev
      const next = new Set(prev)
      if (on) next.add(id)
      else next.delete(id)
      return next
    })
  return (
    <>
      <div className="rec-tools">
        <Button small disabled={open.size === secrets.length} onClick={() => setOpen(new Set(secrets.map((c) => c.characterId)))}>
          인물 모두 펼치기
        </Button>
        <Button small disabled={open.size === 0} onClick={() => setOpen(new Set())}>
          인물 모두 접기
        </Button>
      </div>
      {secrets.map((c) => (
        <details key={c.characterId} className="rs-ending rs-person" open={open.has(c.characterId)} onToggle={(e) => set(c.characterId, e.currentTarget.open)}>
          <summary>
            <strong>{characterLabel(state, c.characterId)}</strong>
          </summary>
          <List title="비밀" items={c.secrets} />
          <List title="숨겨진 관계" items={c.relationships} />
          {c.motive && (
            <>
              <h4>품고 있던 동기</h4>
              <p><Tm text={c.motive} /></p>
            </>
          )}
          <List title="그 밖의 사실" items={c.notes} />
        </details>
      ))}
    </>
  )
}

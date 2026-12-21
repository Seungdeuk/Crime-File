import { useContext, useState, type ReactNode } from 'react'
import { Button } from './index.tsx'
import { NameText } from './NameHighlight.tsx'
import { SecondsCtx, TIME_TOKEN, hasSeconds, useTimeFormat } from './time.ts'

/** 시각은 한 덩어리로 유지하고, 그 밖의 본문에 등장하는 공개 인물 이름을 강조한다. */
export function Tm({ text }: { text: string | null | undefined }): ReactNode {
  const format = useTimeFormat()
  const shown = format(text ?? '')
  const parts = shown.split(TIME_TOKEN)
  if (parts.length === 1) return <NameText text={shown} />
  return parts.map((p, i) =>
    i % 2 === 1 ? (
      <span key={i} className="cf-time">{p}</span>
    ) : (
      <NameText key={i} text={p} />
    ),
  )
}

/**
 * 글 묶음. `source` 에 초가 있으면 "초 단위 보기" 전환을 둔다. 어느 카드든 같은 모양이고,
 * 이미 바깥 묶음이 전환을 가지고 있으면 새로 만들지 않는다.
 */
export function SecondsGroup({ source, children }: { source: unknown; children: ReactNode }) {
  const outer = useContext(SecondsCtx)
  const [full, setFull] = useState(false)
  const own = outer === null && hasSeconds(source)
  return (
    <SecondsCtx.Provider value={own ? full : outer}>
      {own && (
        <Button small className="cf-secs" aria-pressed={full} onClick={() => setFull((v) => !v)}>
          초 단위 보기
        </Button>
      )}
      {children}
    </SecondsCtx.Provider>
  )
}

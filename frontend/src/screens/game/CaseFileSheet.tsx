import type { CaseFileDTO, ImageDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { Badge, Button, Sheet } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { GameRules } from './GameRules.tsx'
import './casefile.css'

/**
 * 게임 중 언제든 여는 사건 기록. 서버가 지금까지 공개한 것만 담겨 오며, 라운드가 바뀌면 열린 채로 갱신된다.
 */
export function CaseFileSheet({
  open,
  onClose,
  caseFile,
  currentRoundIndex,
  sceneImage,
  token,
}: {
  open: boolean
  onClose: () => void
  caseFile: CaseFileDTO
  /** 진행 중인 라운드. 결과 화면에서는 null. */
  currentRoundIndex: number | null
  /** 사건 현장 그림. 현장 단계에 도달한 뒤부터 온다. */
  sceneImage?: ImageDTO | null
  token?: string
}) {
  const { synopsis, rules, records, rounds } = caseFile
  return (
    <Sheet open={open} onClose={onClose} title="사건 기록">
      <div className="case">
        <SecondsGroup source={caseFile}>
        <section aria-label="사건 브리핑">
          <h4>사건 브리핑</h4>
          <p><Tm text={synopsis} /></p>
        </section>

        {open && sceneImage && token && (
          <section aria-label="사건 현장">
            <h4>사건 현장</h4>
            <GameImage image={sceneImage} token={token} fallbackAlt="사건 현장" />
          </section>
        )}

        <section aria-label="감식·공통 정보">
          <h4>감식·공통 정보</h4>
          {records.length === 0 && <p className="muted">지금까지 공개된 감식·공통 정보가 없습니다.</p>}
          {records.map((r, i) => (
            <article key={i} className="case-entry">
              <h5><Tm text={r.title} /></h5>
              {r.paragraphs.map((p, j) => (
                <p key={j}><Tm text={p} /></p>
              ))}
            </article>
          ))}
        </section>

        <section aria-label="지난 진행 멘트">
          <h4>지난 진행 멘트</h4>
          {rounds.map((r) => (
            <article key={r.roundIndex} className="case-entry">
              <h5>
                {r.title}
                {r.roundIndex === currentRoundIndex && <Badge tone="host">지금</Badge>}
              </h5>
              <p><Tm text={r.mcText} /></p>
            </article>
          ))}
        </section>

        <section aria-label="게임 규칙">
          <h4>게임 규칙</h4>
          <GameRules rules={rules} />
        </section>

        </SecondsGroup>

        <Button block onClick={onClose}>
          사건 기록 닫기
        </Button>
      </div>
    </Sheet>
  )
}

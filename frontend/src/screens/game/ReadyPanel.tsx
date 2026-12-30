import { useCallback, useState } from 'react'
import { StageAction } from './StageAction.tsx'
import type { StateDTO } from '../../api/types.ts'
import { characterLabel, consentLabel, objectParticle, untimedOpening } from '../../game/names.ts'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { hotspotLeft } from './hotspot.ts'
import { Badge, Banner, Button, Icon, Sheet } from '../../ui/index.tsx'

/** 동의 안내 영역의 고정 식별자. */
export const READY_PANEL_ID = 'ready-panel'

/**
 * 전원 동의로 진행하는 all_ready 라운드. 제한 시간이 없는 도입부도 지원한다.
 * 안내 카드(StepGuide) 안에 놓인다. 조사 기회가 남은 채 누르면 확인창을 거친다.
 */
export function ReadyPanel({
  code,
  token,
  state,
  onState,
  refresh,
  openUnreadRole, allowStart,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
  allowStart?: boolean
  openUnreadRole?: () => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  // 확인창을 연 라운드. 그 사이 라운드가 넘어가면 창은 닫힌다.
  const [asking, setAsking] = useState<number | null>(null)
  const closeAsk = useCallback(() => setAsking(null), [])
  const phase = state.phase
  const rr = state.roundReady
  if (!phase || phase.advanceMode !== 'all_ready' || phase.stage === 'revote') return null
  const paused = phase.paused
  const roundIndex = phase.roundIndex
  const inv = state.investigation
  const chargesLeft = inv?.chargesLeft ?? 0
  // hotspot 방식은 장소와 오브젝트 기회를 따로 알린다.
  const hotspot = inv?.mode === 'hotspot' ? hotspotLeft(inv) : null
  const unused = hotspot ? hotspot.places > 0 || hotspot.objects > 0 : chargesLeft > 0
  const unusedText = hotspot
    ? [`남은 장소 ${hotspot.places}곳`, `다녀온 장소의 남은 조사 ${hotspot.objects}회`].join(', ')
    : `남은 조사 기회 ${chargesLeft}회`
  const missing = rr ? (rr.requiredCount ?? rr.total) - rr.count : 0
  const investigating = phase.type === 'investigation'
  const last = investigating && !rr?.you && missing === 1
  const allDone = rr != null && rr.total > 0 && missing === 0
  const guided = untimedOpening(state) || state.players.some(p=>p.publicAlibi)
  const label = allowStart !== undefined ? '게임 시작하기' : !guided || untimedOpening(state) ? consentLabel(state) : '다음 단계'
  const buttonLabel = guided && rr && rr.count > 0 ? `${label} ${rr.count}/${rr.total}` : label
  const untimed = untimedOpening(state)
  const blocked = (!rr?.you && allowStart === false) || paused || act.busy || allDone || !rr
  const reason = paused ? '일시정지' : allDone ? '전환 중' : !rr ? '동의 정보 확인 중' : null
  const send = () => void act.run('/round/ready', { roundIndex })
  return (
    <section className="gm-ready" id={READY_PANEL_ID} aria-label="다음 단계로 진행">
      <h3><span className="sr-only">다음 단계로 진행</span></h3>
      {!investigating && !(untimed && phase.type === 'briefing') && <p className="gm-step__how">
        {openUnreadRole && !rr?.you && <>혼자 화면을 볼 수 있을 때 역할을 열어 주세요. </>}
        전원이 &apos;{label}&apos;{objectParticle(label)} 누르면 넘어갑니다.
        {rr && <strong> 현재 {rr.count}/{rr.total}</strong>}
      </p>}
      {paused && <Banner tone="warn">일시정지 중에는 동의하거나 취소할 수 없습니다. 방장이 재개하면 다시 사용할 수 있습니다.</Banner>}
      {allDone && (
        <Banner tone="ok" role="status">
          <strong>전원 동의 완료</strong> — 곧 다음 라운드로 넘어갑니다.
        </Banner>
      )}
      {!investigating && (rr?.you ? (
        <p aria-live="polite">
          <strong>&apos;{label}&apos;{objectParticle(label)} 눌렀습니다.</strong>{' '}
          {missing > 0 && `아직 ${missing}명이 남았습니다.`}
        </p>
      ) : unused && (
        <Banner tone="warn">{hotspot ? `${unusedText} — 다음 라운드로 이월되지 않습니다.` : `남은 조사 기회 ${chargesLeft}회는 다음 라운드로 이월되지 않습니다.`}</Banner>
      ))}
      <StageAction status={<>{rr && <>{guided ? (rr.you ? '다시 눌러 취소' : '전원 동의 시 진행') : `동의 ${rr.count}/${rr.total}명`}{investigating && !reason && <small className="gm-skip-info">{rr.you ? '추가 조사 시 동의 취소' : last ? '내가 동의하면 종료' : '전원 동의 시 종료'}</small>}</>}{reason && <span> {reason}</span>}</>}>
        {rr?.you ? (
          <Button block aria-pressed={rr?.you} disabled={blocked} onClick={() => void act.run('/round/unready', { roundIndex })}>
            {act.busy ? '처리 중...' : guided ? buttonLabel : '동의 취소'}
          </Button>
        ) : openUnreadRole ? (
          <Button tone="primary" block onClick={openUnreadRole}>내 역할 먼저 열기</Button>
        ) : (
          <Button tone={investigating && unused ? 'default' : 'primary'} block aria-pressed={rr?.you} disabled={blocked} onClick={unused || last ? () => setAsking(roundIndex) : send}>
            {act.busy ? '처리 중...' : buttonLabel}
          </Button>
        )}
      </StageAction>
      {phase.type === 'role_read' && (
        <p className="gm-step__private">서로의 완료 순서는 공개하지 않아요.</p>
      )}
      {rr && !investigating && phase.type !== 'role_read' && !untimed && (
        <details className="gm-more">
          <summary aria-live="polite">
            동의 {rr.count} / {rr.total}명 · 참가자별 현황
          </summary>
          <p className="muted">접속이 끊긴 참가자는 자동으로 동의 처리되지 않습니다.</p>
          <ul className="gm-ready-list" aria-label="참가자별 동의 상태">
            {rr.members.map((m) => (
              <li key={m.characterId}>
                <span>{characterLabel(state, m.characterId)}</span>
                <span className="gm-ready-list__state">
                  {!m.connected && <Badge tone="case">접속 끊김</Badge>}
                  {m.ready ? (
                    <span className="cf-pop">
                      <Badge tone="ok">
                        <Icon name="check" size={14} /> 동의
                      </Badge>
                    </span>
                  ) : (
                    <Badge>
                      <Icon name="clock" size={14} /> 대기 중
                    </Badge>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {act.error && <p className="error" role="alert">{act.error}</p>}
      <Sheet open={asking === roundIndex && !rr?.you} onClose={closeAsk} title={last ? '모두의 조사를 끝낼까요?' : '조사를 마칠까요?'}>
        {last && <Banner tone="warn">마지막 동의 · 즉시 종료 · 취소 불가</Banner>}
        {unused && <p>
          <strong>{hotspot ? unusedText : `남은 조사 ${chargesLeft}회가 사라집니다.`}</strong>
        </p>}
        {hotspot && hotspot.places > 0 && <p>새 장소는 한 곳당 최대 {inv?.objectsPerLocation ?? 3}회 조사할 수 있어요.</p>}
        {unused && <p className="muted">조사 종료 시 남은 기회는 사라집니다.</p>}
        {!last && <p>전원 동의 전에는 취소할 수 있어요. 새 장소에 입장하거나 물건을 조사하면 내 동의가 자동으로 취소됩니다.</p>}
        <div className="gm-confirm">
          <Button
            tone="primary"
            disabled={blocked}
            onClick={() => {
              setAsking(null)
              send()
            }}
          >
            {last ? '동의하고 즉시 종료' : `그래도 ${label}`}
          </Button>
          <Button onClick={closeAsk}>{unused ? '계속 조사하기' : '돌아가기'}</Button>
        </div>
      </Sheet>
    </section>
  )
}

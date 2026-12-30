import { useState } from 'react'
import { StageAction } from './StageAction.tsx'
import type { StateDTO } from '../../api/types.ts'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { characterLabel, playerLabel } from '../../game/names.ts'
import { ProfileImage } from '../../components/ProfileImage.tsx'
import { Badge, Banner, Button, Card, ProgressBar, Sheet } from '../../ui/index.tsx'
import './result/result.css'

function candidateInfo(state: StateDTO, id: string) {
  const p = state.players.find((x) => x.characterId === id)
  const name = p ? playerLabel(p) : characterLabel(state, id)
  const sub = [p?.job, p?.age != null ? `${p.age}세` : null].filter(Boolean).join(' · ')
  return { name, sub, player: p }
}

export function VotePanel({
  code,
  token,
  state,
  onState,
  refresh,
  onOpenBoard,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
  onOpenBoard?: () => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  // UI selection only. target null = explicit abstain, no selection = null state.
  // 개인 임시 지목(증거보드)은 읽지도 반영하지도 않는다.
  const [selRaw, setSel] = useState<{ target: string | null; round: number } | null>(null)
  const [confirming, setConfirming] = useState<number | null>(null)
  const vote = state.vote
  // A selection from an earlier vote round (or a target no longer a candidate) is dropped.
  const sel =
    vote && selRaw && selRaw.round === vote.voteRound && (selRaw.target === null || vote.candidates.includes(selRaw.target))
      ? selRaw
      : null
  if (!vote) {
    return (
      <Card>
        <p>투표 정보를 불러오는 중...</p>
      </Card>
    )
  }
  const paused = state.phase?.paused ?? false
  const revote = vote.voteRound === 2 || state.phase?.stage === 'revote'
  const myId = state.you.characterId
  // 서버가 준 후보 중 본인은 어떤 경우에도 표시하지 않는다.
  const candidates = vote.candidates.filter((id) => id !== myId)

  if (vote.youVoted) {
    return (
      <Card aria-live="polite">
        <h2>{revote ? '재투표 완료' : '투표 완료'}</h2>
        <p>
          내 선택: <strong>{vote.youTarget ? characterLabel(state, vote.youTarget) : '기권'}</strong> <Badge tone="ok">제출됨</Badge>
        </p>
        <p className="vp-count">
          <span key={vote.votedCount} className="cf-pop">{vote.votedCount} / {vote.total}명 제출</span>
        </p>
        <ProgressBar value={vote.total ? vote.votedCount / vote.total : 0} label="투표 제출 현황" />
        {paused && <Banner tone="warn">게임이 일시정지 중입니다. 재개되면 이어서 진행합니다.</Banner>}
        <p className="vp-note">모두 제출하거나 시간이 끝나면 자동으로 개표합니다. 투표는 비밀이며 바꿀 수 없습니다.</p>
      </Card>
    )
  }

  const submit = async () => {
    if (!sel) return
    const ok = await act.run('/vote', { target: sel.target })
    if (ok) setConfirming(null)
  }
  const selName = sel?.target ? candidateInfo(state, sel.target).name : null

  return (
    <Card>
      <h2>{revote ? '재투표: 동률 후보 중에서' : '범인을 지목하세요'}</h2>
      {revote && (
        <Banner tone="warn">
          지난 투표가 동률이었습니다. 동률이 된 후보 중에서 다시 투표합니다. 이전 선택은 이어지지 않습니다.
        </Banner>
      )}
      <div className="vp-tools">
        <p className="vp-note">비밀 투표입니다. 본인은 제외되며 확정 후 바꿀 수 없습니다. 임시 지목과 별개로 선택하세요.</p>
        {onOpenBoard && <Button small onClick={onOpenBoard}>내 메모 다시 보기</Button>}
      </div>
      {paused && <Banner tone="warn">게임이 일시정지 중입니다. 재개된 뒤 제출할 수 있습니다.</Banner>}
      <div className="vp-list" role="radiogroup" aria-label="투표 대상">
        {candidates.map((id) => {
          const info = candidateInfo(state, id)
          const on = sel?.target === id
          return (
            <label key={id} className={`vp-card${on ? ' vp-card--on' : ''}`}>
              <input type="radio" name="vote" checked={on} onChange={() => setSel({ target: id, round: vote.voteRound })} aria-label={`${info.name} 선택`} />
              {info.player && (
                <span className="vp-photo" aria-hidden="true">
                  <ProfileImage player={info.player} token={token} />
                </span>
              )}
              <span className="vp-info">
                <span className="vp-name">{info.name}</span>
                {info.sub && <span className="vp-sub">{info.sub}</span>}
                {on && <span className="vp-selected">선택됨</span>}
              </span>
            </label>
          )
        })}
        <label className={`vp-card vp-card--abstain${sel && sel.target === null ? ' vp-card--on' : ''}`}>
          <input type="radio" name="vote" checked={sel !== null && sel.target === null} onChange={() => setSel({ target: null, round: vote.voteRound })} aria-label="기권 선택" />
          <span className="vp-name">기권</span><small>기권은 즉시 제출됩니다. 미제출은 시간 만료까지 기다립니다. 둘 다 득표수에서 제외됩니다.</small>
          {sel && sel.target === null && <span className="vp-selected">선택됨</span>}
        </label>
      </div>
      <p className="vp-count" aria-live="polite">
        {vote.votedCount} / {vote.total}명 제출
      </p>
      <ProgressBar value={vote.total ? vote.votedCount / vote.total : 0} label="투표 제출 현황" />
      {act.error && <Banner tone="error">{act.error}</Banner>}
      <StageAction status={paused ? '일시정지' : act.busy ? '제출 중' : <>투표 {vote.votedCount}/{vote.total}명</>}>
        <Button tone="primary" block disabled={!sel || act.busy || paused} onClick={() => setConfirming(vote.voteRound)}>
          {sel ? '투표하기' : '대상을 선택하세요'}
        </Button>
      </StageAction>
      <Sheet open={confirming === vote.voteRound && !!sel} onClose={() => setConfirming(null)} title="투표 확정">
        <p>{selName ? `${selName}에게 투표합니다.` : '기권합니다.'}</p>
        <p className="vp-note">확정 후에는 변경할 수 없습니다. 비밀 투표입니다.</p>
        {act.error && <Banner tone="error">{act.error}</Banner>}
        <div className="rs-actions">
          <Button tone="primary" disabled={act.busy || paused} onClick={() => void submit()}>
            투표 확정
          </Button>
          <Button onClick={() => setConfirming(null)}>취소</Button>
        </div>
      </Sheet>
    </Card>
  )
}

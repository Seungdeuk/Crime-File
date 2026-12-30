import { useState } from 'react'
import { loadPrefs, savePrefs, type Prefs } from '../../api/session.ts'
import { canVibrate, feedback, unlockSound } from '../../ui/haptics.ts'
import { Button, Sheet } from '../../ui/index.tsx'
import { GameRules } from './GameRules.tsx'
import './casefile.css'

const PAGES: { title: string; lines: string[] }[] = [
  {
    title: '당신은 용의자입니다',
    lines: ['당신은 이 사건의 용의자 중 한 명입니다.', '범인은 그중 한 명입니다.', '범인만 거짓말할 수 있습니다.'],
  },
  {
    title: '질문받으면 이렇게',
    lines: ['범인이 아니라면 질문받았을 때 아는 사실대로 답합니다.', '비밀을 먼저 말할 의무는 없습니다.'],
  },
  {
    title: '진행 순서',
    lines: [
      '증거를 조사하고 서로 심문합니다.',
      '이번 라운드에 조사할 수 있는 장소 수는 정해져 있습니다. 놓친 증거는 다음 라운드에도 조사할 수 있는 경우에만 얻을 수 있습니다.',
      '최종 투표에서 한 명을 지목하거나 기권합니다. 시간이 지나면 미제출로 마감되며 득표수에는 포함되지 않습니다.',
    ],
  },
]

const PRECEDENCE = '이 사건의 규칙이 공통 규칙과 다르면 이 사건의 규칙을 따릅니다.'

function Page({ page }: { page: (typeof PAGES)[number] }) {
  return (
    <>
      <h4>{page.title}</h4>
      <ul>
        {page.lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </>
  )
}

function Pager({ onClose }: { onClose: () => void }) {
  const [i, setI] = useState(0)
  const last = i === PAGES.length - 1
  return (
    <div className="case">
      <p className="muted" aria-live="polite">
        {i + 1} / {PAGES.length}
      </p>
      <Page page={PAGES[i]} />
      {last && <p className="case-precedence">{PRECEDENCE}</p>}
      <div className="case-actions">
        {i > 0 && <Button onClick={() => setI(i - 1)}>이전</Button>}
        {!last && <Button tone="ghost" onClick={onClose}>건너뛰기</Button>}
        <Button tone="primary" onClick={last ? onClose : () => setI(i + 1)}>
          {last ? '알겠습니다' : '다음'}
        </Button>
      </div>
    </div>
  )
}

/** 대기실의 3장짜리 안내. 열 때마다 첫 장부터 보인다. */
export function TutorialSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Sheet open={open} onClose={onClose} title="진행 방법">
      <Pager onClose={onClose} />
    </Sheet>
  )
}

/** 이 기기의 소리·진동. 켜면 한 번 들려 준다. */
function FeedbackSettings() {
  const [prefs, setPrefs] = useState<Prefs>(loadPrefs)
  const change = (next: Prefs) => {
    savePrefs(next)
    setPrefs(next)
    unlockSound()
    window.setTimeout(() => feedback('done'), 60)
  }
  const vibrates = canVibrate()
  return (
    <section aria-label="소리와 진동">
      <h4>소리와 진동</h4>
      <label className="case-toggle">
        <input type="checkbox" checked={prefs.sound} onChange={(e) => change({ ...prefs, sound: e.target.checked })} />
        효과음
      </label>
      <label className="case-toggle">
        <input type="checkbox" checked={vibrates && prefs.vibrate} disabled={!vibrates} onChange={(e) => change({ ...prefs, vibrate: e.target.checked })} />
        진동
      </label>
      {!vibrates && <p className="muted">이 기기·브라우저는 진동을 지원하지 않습니다.</p>}
    </section>
  )
}

/** 게임 중 도움말: 안내 3장의 내용 + 규칙 전체 + 소리·진동 설정. */
export function HelpSheet({ open, onClose, rules }: { open: boolean; onClose: () => void; rules: string[] }) {
  return (
    <Sheet open={open} onClose={onClose} title="도움말">
      <div className="case">
        <section aria-label="진행 방법">
          {PAGES.map((p) => (
            <Page key={p.title} page={p} />
          ))}
        </section>
        <section aria-label="규칙 전체">
          <h4>규칙 전체</h4>
          <GameRules rules={rules} />
        </section>
        <FeedbackSettings />
        <Button block onClick={onClose}>
          도움말 닫기
        </Button>
      </div>
    </Sheet>
  )
}

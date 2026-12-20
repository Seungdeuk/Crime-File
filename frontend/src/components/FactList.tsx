import { Tm } from '../ui/TimeText.tsx'
import './facts.css'

// 명시적 줄바꿈과 종결 부호만 경계로 삼아 금액, 시각, 식별번호는 보존한다.
export function FactList({ text }: { text: string }) {
  const facts = text.split(/\r?\n|(?<=[.!?。])\s+(?=[가-힣A-Za-z0-9“‘])/u).filter(s => s.trim())
  if (!facts.length) return null
  if (facts.length === 1) return <p><Tm text={text} /></p>
  return (
    <ul className="cf-facts">
      {facts.map((fact, i) => <li key={i}><Tm text={fact} /></li>)}
    </ul>
  )
}

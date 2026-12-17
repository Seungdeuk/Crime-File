import type { ReactNode } from 'react'
import './result.css'

/** 결과 문서의 한 단계. 새로 나타날 때만 짧은 페이드 (reduced-motion 이면 CSS 가 끈다). */
export function RevealSection({ title, children, animate = true }: { title: string; children: ReactNode; animate?: boolean }) {
  return (
    <section className={`rs-section${animate ? ' rs-in' : ''}`} aria-label={title}>
      <h3>{title}</h3>
      {children}
    </section>
  )
}

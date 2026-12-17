import { useEffect, useRef } from 'react'
import { Banner, Button } from '../../ui/index.tsx'

/** 지난 라운드의 조사 요청이 거절됐을 때(stale_round). 조사하던 자리에서도 알아챌 수 있게 화면 안으로 끌어온다. */
export function StaleNotice({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: 'nearest' })
  }, [])
  return (
    <div ref={ref}>
      <Banner tone="warn" role="alert">
        <p>이미 다음 단계로 넘어갔습니다. 방금 요청한 조사는 처리되지 않았고 조사 기회도 쓰지 않았습니다.</p>
        <Button small onClick={onClose}>확인</Button>
      </Banner>
    </div>
  )
}

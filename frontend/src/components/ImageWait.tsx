import { useEffect, useState } from 'react'

/** 이 시간이 지나도 이미지를 못 받으면 느리다는 안내를 덧붙인다. */
const IMAGE_SLOW_MS = 8000

/** 큰 이미지를 받는 동안 보이는 글자 (스켈레톤만으로는 멈춘 것처럼 보인다). */
export function ImageWait() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const id = window.setTimeout(() => setSlow(true), IMAGE_SLOW_MS)
    return () => window.clearTimeout(id)
  }, [])
  return (
    <p className="img-wait">
      이미지를 불러오는 중
      {slow && <span className="img-wait__slow">오래 걸리고 있습니다. 네트워크가 느릴 수 있으니 잠시 더 기다려 주세요.</span>}
    </p>
  )
}

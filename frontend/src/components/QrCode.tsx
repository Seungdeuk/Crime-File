import QRCode from 'qrcode'
import { useMemo } from 'react'
import { Spinner } from '../ui/index.tsx'
import './components.css'

const MARGIN = 2

/** 모듈 행렬을 SVG path 로. data: URL·canvas 없이 그려서 CSP `img-src 'self' blob:` 에서도 보인다. */
function qrShape(value: string): { size: number; d: string } | null {
  try {
    const { size, data } = QRCode.create(value, { errorCorrectionLevel: 'M' }).modules
    let d = ''
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) if (data[y * size + x]) d += `M${x + MARGIN} ${y + MARGIN}h1v1h-1z`
    }
    return { size: size + MARGIN * 2, d }
  } catch {
    return null
  }
}

// QR is generated locally in the browser; the URL is never sent to a third party.
export function QrCode({ value, label }: { value: string; label: string }) {
  const shape = useMemo(() => qrShape(value), [value])
  if (!shape) return <div className="cf-qr cf-qr--empty"><Spinner label="QR 생성 중" /></div>
  return (
    <svg className="cf-qr" role="img" aria-label={label} width={240} height={240} viewBox={`0 0 ${shape.size} ${shape.size}`} shapeRendering="crispEdges">
      <rect width={shape.size} height={shape.size} />
      <path d={shape.d} />
    </svg>
  )
}

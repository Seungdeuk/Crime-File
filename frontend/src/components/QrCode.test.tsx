import { render, screen } from '@testing-library/react'
import QRCode from 'qrcode'
import { describe, expect, it } from 'vitest'
import { QrCode } from './QrCode.tsx'

describe('QrCode (CSP: data: URL 없음)', () => {
  it('img 가 아니라 SVG 로 그리고, 어두운 모듈 수가 QR 행렬과 같다', () => {
    const url = 'https://example.test/r/ABCDEF'
    const { container } = render(<QrCode value={url} label="방 참가 QR 코드" />)
    const svg = screen.getByRole('img', { name: '방 참가 QR 코드' })
    expect(svg.tagName.toLowerCase()).toBe('svg')
    expect(container.querySelector('img, canvas')).toBeNull()
    expect(container.innerHTML).not.toContain('data:')
    const { size, data } = QRCode.create(url, { errorCorrectionLevel: 'M' }).modules
    expect(container.querySelector('path')!.getAttribute('d')!.split('M').length - 1).toBe(data.filter(Boolean).length)
    expect(svg.getAttribute('viewBox')).toBe(`0 0 ${size + 4} ${size + 4}`)
  })
})

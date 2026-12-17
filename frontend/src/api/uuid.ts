/**
 * UUID v4. `crypto.randomUUID` 는 보안 컨텍스트(https, localhost)에만 있어, 같은 Wi-Fi 의 `http://` 접속에서는
 * `crypto.getRandomValues`(어디서나 사용 가능한 암호학적 난수)로 만든다. 요청 ID 는 반드시 이 함수를 쓴다.
 */
export function randomUUID(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  const b = crypto.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40 // version 4
  b[8] = (b[8] & 0x3f) | 0x80 // variant 10
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

/**
 * 클립보드 복사. `navigator.clipboard` 는 보안 컨텍스트에만 있으므로 없거나 거절되면 임시 입력칸 + execCommand 로 시도한다.
 * 둘 다 안 되면 false (화면에서 직접 선택하도록 안내).
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // 권한 거절 등: 아래 방법으로 한 번 더
  }
  const prev = document.activeElement as HTMLElement | null
  const area = document.createElement('textarea')
  area.value = text
  area.readOnly = true // 모바일 키보드가 올라오지 않게
  area.className = 'sr-only'
  document.body.appendChild(area)
  try {
    area.select()
    area.setSelectionRange(0, text.length) // iOS
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    area.remove()
    prev?.focus?.()
  }
}

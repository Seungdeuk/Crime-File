import { useCallback, useEffect, useRef } from 'react'
import { useToast } from '../ui/toast.ts'

/** 쓰던 입력창을 벗어난 뒤 저장이 끝나면 한 번만 알린다 (입력 중 자동 저장마다 알리지 않는다). */
export function useSavedToast(saved: boolean): { edit: () => void; focus: () => void; blur: () => void } {
  const { show } = useToast()
  const edited = useRef(false)
  const focused = useRef(false)
  const savedRef = useRef(saved)
  const flush = useCallback(() => {
    if (!edited.current || !savedRef.current) return
    edited.current = false
    show('메모를 저장했습니다.', 'ok', 2500)
  }, [show])
  useEffect(() => {
    savedRef.current = saved
    if (!focused.current) flush()
  }, [saved, flush])
  useEffect(() => flush, [flush])
  return {
    edit: () => {
      edited.current = true
      savedRef.current = false
    },
    focus: () => {
      focused.current = true
    },
    blur: () => {
      focused.current = false
      flush()
    },
  }
}

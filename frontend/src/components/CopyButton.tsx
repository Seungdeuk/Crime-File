import { useState } from 'react'
import { Button } from '../ui/index.tsx'
import { copyText } from './copyText.ts'

export function CopyButton({ text, label = '복사' }: { text: string; label?: string }) {
  const [done, setDone] = useState<'idle' | 'ok' | 'fail'>('idle')
  const onClick = async () => {
    setDone((await copyText(text)) ? 'ok' : 'fail')
    window.setTimeout(() => setDone('idle'), 2000)
  }
  return (
    <Button onClick={() => void onClick()} aria-live="polite">
      {done === 'ok' ? '복사됨' : done === 'fail' ? '복사 실패 (직접 선택해 주세요)' : label}
    </Button>
  )
}

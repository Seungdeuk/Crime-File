import { Tm } from '../ui/TimeText.tsx'

/** 긴 글은 줄바꿈 단위로 문단을 나눈다. 글자는 바꾸지 않는다. */
export function Paragraphs({ text }: { text: string | string[] | null | undefined }) {
  const lines = (Array.isArray(text) ? text : [text ?? '']).flatMap((t) => t.split(/\r?\n/)).filter((l) => l.trim() !== '')
  return (
    <>
      {lines.map((l, i) => (
        <p key={i}><Tm text={l} /></p>
      ))}
    </>
  )
}

import { useEffect, useRef, useState } from 'react'


function clock(value: number) {
  const seconds = Math.floor(value)
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
}

// No URL is given to a media element. A buffer exists only while this card is open.
export function ListeningDesk({ url, token, caption }: { url: string; token: string; caption?: string | null }) {
  const boundary = Number(caption?.match(/^\[A\/B (\d+\.\d+)\]/)?.[1])
  const [channel, setChannel] = useState(0)
  const lines = caption?.replace(/^\[A\/B [\d.]+\]\n/, '').split('\n')
  const [status, setStatus] = useState<'idle' | 'loading' | 'playing' | 'paused' | 'failed'>('idle')
  const [position, setPosition] = useState(0)
  const [duration, setDuration] = useState(0)
  const current = useRef<{ ctx: AudioContext; abort: AbortController; data?: AudioBuffer; node?: AudioBufferSourceNode; start: number; timer?: number } | null>(null)
  useEffect(() => {
    function stop() {
      const player = current.current
      current.current = null
      if (!player) return
      player.abort.abort()
      window.clearInterval(player.timer)
      player.node?.stop()
      void player.ctx.close()
    }
    function hide() {
      if (document.hidden) {
        stop()
        setPosition(0)
        setDuration(0)
        setStatus('idle')
      }
    }
    document.addEventListener('visibilitychange', hide)
    return () => { document.removeEventListener('visibilitychange', hide); stop() }
  }, [token, url])

  function pause() {
    const p = current.current
    if (!p?.node) return
    window.clearInterval(p.timer)
    p.node.onended = null
    p.node.stop()
    p.node = undefined
    setPosition(Math.min(duration, p.ctx.currentTime - p.start))
    setStatus('paused')
  }

  async function play(at: number) {
    try {
      if (!/^\/api\/rooms\/[A-Za-z0-9_-]+\/assets\/audio\/[A-Za-z0-9_-]+$/.test(url)) throw Error()
      if (!current.current) current.current = { ctx: new AudioContext(), start: 0, abort: new AbortController() }
      const p = current.current
      setStatus('loading')
      await p.ctx.resume()
      if (!p.data) {
        const response = await fetch(url, {
          headers: { Authorization: 'Bearer ' + token }, signal: p.abort.signal, cache: 'no-store', redirect: 'error',
        })
        if (!response.ok || response.headers.get('Content-Type')?.split(';')[0] !== 'audio/mpeg') throw Error()
        const bytes = await response.arrayBuffer()
        if (bytes.byteLength > 5 * 1024 * 1024) throw Error()
        p.data = await p.ctx.decodeAudioData(bytes)
      }
      if (p !== current.current) return
      const from = channel === 2 ? boundary : 0
      const length = (channel === 1 ? boundary : p.data.duration) - from
      setDuration(length)
      const offset = at >= length ? 0 : at
      const node = p.ctx.createBufferSource()
      node.buffer = p.data
      node.connect(p.ctx.destination)
      p.node = node
      p.start = p.ctx.currentTime - offset
      node.onended = () => {
        if (p !== current.current || p.node !== node) return
        window.clearInterval(p.timer)
        p.node = undefined
        setStatus('paused')
        setPosition(length)
      }
      node.start(0, from + offset, length - offset)
      p.timer = window.setInterval(() => setPosition(Math.min(length, p.ctx.currentTime - p.start)), 75)
      setStatus('playing')
    } catch {
      if (!document.hidden) setStatus('failed')
    }
  }

  return <section className="ie-device" aria-label="음성 자료">
    <strong>AI 음성 · 효과음 재연</strong>
    {!!boundary && <div className="ie-transport">{['전체','채널 A','채널 B'].map((name, i) =>
      <button key={name} type="button" disabled={status === 'loading'} aria-pressed={channel === i}
        onClick={() => { pause(); setChannel(i); setDuration(0); setPosition(0) }}>{name}</button>)}</div>}
    <div className="ie-transport">
      <button type="button" disabled={status === 'loading'} onClick={() => status === 'playing' ? pause() : void play(position)}>
        {status === 'playing' ? '일시정지' : status === 'loading' ? '준비 중' : status === 'failed' ? '다시 시도' : '▶ 재생'}
      </button>
      <output>{clock(position)} / {clock(duration)}</output>
    </div>
    <input type="range" aria-label="재생 위치" min={0} max={duration || 1} disabled={!duration}
      step="0.01" value={position} onChange={e => {
        const next = Number(e.target.value)
        if (status === 'playing') pause()
        setPosition(next)
      }} />
    <button type="button" disabled={status === 'loading'} onClick={() => { pause(); setPosition(0); void play(0) }}>처음부터 듣기</button>
    {lines && <details><summary>자막과 판독문</summary>
      {lines.map((line,i) => <p key={i}>{line}</p>)}</details>}
    {status === 'failed' && <p role="alert">재생할 수 없습니다. 다시 시도해 주세요.</p>}

  </section>
}

import { readdirSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

/** Phase 4 QA 수정: CSS 계약(토큰만 사용, 터치 48px, 종이 위 대비)을 소스로 검사한다. */
// vitest 는 CSS 를 비워서 돌려주므로 파일 시스템에서 직접 읽는다 (테스트는 frontend/ 에서 실행된다).
function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(`${dir}/${e.name}`) : e.name.endsWith('.css') ? [`${dir}/${e.name}`] : []))
}
const css: Record<string, string> = Object.fromEntries(walk('src').map((f) => [`/${f}`, readFileSync(f, 'utf-8')]))
const tokens = css['/src/styles/tokens.css']
const others = Object.entries(css).filter(([p]) => p !== '/src/styles/tokens.css')
const sheet = (name: string) => css[`/src/${name}`]

function token(name: string): string {
  const m = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(tokens)
  if (!m) throw new Error(`token ${name}`)
  return m[1]
}
function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
}
function contrast(a: string, b: string): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}

describe('CSS 토큰 계약', () => {
  it('tokens.css 밖에는 #hex·rgb() 색이 없다', () => {
    const hits = others.flatMap(([p, t]) => t.split('\n').flatMap((l, i) => (/#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(l) ? [`${p}:${i + 1}`] : [])))
    expect(hits).toEqual([])
  })

  it('죽은 구 클래스가 남아 있지 않다', () => {
    const all = others.map(([, t]) => t).join('\n')
    for (const sel of ['.confirm', '.sealed', '.img-ph', '.lightbox', '.choice.selected', '.bar-track', '.ending.mine', '.btn.primary', '.dot.off']) {
      expect(all, sel).not.toContain(`${sel} {`)
      expect(all, sel).not.toContain(`${sel},`)
    }
    expect(sheet('index.css')).not.toMatch(/\.btn\b|\.card\b|:root\s*\{/)
  })

  it('작은 버튼도 터치 48px 이상(--cf-tap)이다', () => {
    const ui = sheet('ui/ui.css')
    expect(ui).toMatch(/\.cf-btn--sm\s*\{[^}]*min-height:\s*var\(--cf-tap\)/)
    expect(ui).not.toMatch(/min-height:\s*(40|42|44)px/)
    expect(tokens).toMatch(/--cf-tap:\s*48px/)
  })

  it('입력 글자는 16px 이상 토큰이고 검색 입력도 공통 Input 스타일이다', () => {
    expect(tokens).toMatch(/--cf-input-fs:\s*max\(1rem,\s*16px\)/)
    expect(sheet('ui/forms.css')).toContain('font-size: var(--cf-input-fs)')
  })

  it('종이 위 배지·배너 색은 종이용 토큰이고 모두 대비 4.5:1 이상이다', () => {
    const paper = token('cf-paper')
    for (const t of ['cf-ink', 'cf-ink-soft', 'cf-paper-ok', 'cf-paper-gold', 'cf-case']) {
      expect(contrast(token(t), paper), t).toBeGreaterThanOrEqual(4.5)
    }
    const ui = sheet('ui/ui.css')
    for (const v of ['badge--ok', 'badge--host', 'badge--case']) expect(ui).toContain(`.cf-doc .cf-${v}`)
    expect(ui).toMatch(/\.cf-doc \.cf-badge--ok\s*\{[^}]*--cf-paper-ok/)
    expect(ui).toMatch(/\.cf-doc \.cf-banner\s*\{[^}]*color:\s*var\(--cf-ink\)/)
  })

  it('탭 줄에 가로 스크롤 힌트(그림자)와 연결 배너 보정 변수가 있다', () => {
    expect(sheet('ui/ui.css')).toMatch(/\.cf-tabs\s*\{[^}]*local/s)
    expect(sheet('game.css')).toMatch(/\.gm-head\s*\{[^}]*top:\s*var\(--cf-conn-h\)/)
    expect(tokens).toContain('--cf-conn-h')
  })

  it('라운드 안내의 닫기 버튼은 줄바꿈하지 않는다', () => {
    expect(sheet('game.css')).toMatch(/\.gm-intro \.cf-btn\s*\{[^}]*white-space:\s*nowrap/)
  })
})

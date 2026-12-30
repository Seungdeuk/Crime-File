import { describe, expect, it } from 'vitest'

/**
 * Phase 4 Security (프런트 정적 검사): 소스·빌드 산출물에서 위험 패턴을 찾는다. 합성 값만 사용.
 * - frontend/src 의 비테스트 파일 전수
 * - frontend/dist (있을 때만; `npm run build` 후)
 */
const all = import.meta.glob('/src/**/*.{ts,tsx,css}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const sources = Object.entries(all).filter(([p]) => !/\.test\.tsx?$/.test(p) && !p.includes('/src/test/'))
const dist = import.meta.glob('/dist/**/*.{js,css,html}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>

const find = (re: RegExp, files = sources) =>
  files.flatMap(([p, t]) => t.split('\n').flatMap((line, i) => (re.test(line) ? [`${p}:${i + 1}: ${line.trim()}`] : [])))

describe('프런트 소스 정적 검사', () => {
  it('소스 파일을 읽었다', () => {
    expect(sources.length).toBeGreaterThan(40)
  })

  it('HTML 주입·동적 코드 실행 API 가 없다', () => {
    expect(find(/dangerouslySetInnerHTML|\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write|\beval\(|new Function\(|setTimeout\(\s*['"`]/)).toEqual([])
  })

  it('console.* 와 debugger 를 쓰지 않는다 (토큰·상태 로그 방지)', () => {
    expect(find(/\bconsole\.(log|info|warn|error|debug|trace|dir)\b|\bdebugger\b/)).toEqual([])
  })

  it('토큰은 URL·쿼리·해시·location 으로 가지 않는다', () => {
    const hits = find(/token/i).filter((l) => /(\?|&)token=|\$\{[^}]*token[^}]*\}[^`]*`?.*(url|href|search)|location\.(search|hash)\s*=|searchParams\.set\(|history\.(push|replace)State\([^)]*token/i.test(l))
    expect(hits).toEqual([])
    // WebSocket 주소에는 토큰이 없다 (첫 메시지 auth 로만 보낸다)
    expect(find(/new WebSocket\(/).filter((l) => /token/i.test(l))).toEqual([])
  })

  it('토큰 저장은 api/session.ts 한 곳 (localStorage), 다른 곳은 storage 에 쓰지 않는다', () => {
    const hits = find(/(local|session)Storage\.(setItem|getItem|removeItem)|document\.cookie/).map((l) => l.split(':')[0])
    for (const p of hits) expect(p).toBe('/src/api/session.ts')
  })

  it('이미지 <img> 는 허용된 컴포넌트에서만 쓰고, src 는 blob URL, 공개 포스터, 고정된 공개 로고로 한정한다 (QR 은 SVG)', () => {
    const hits = find(/<img\b/)
    const files = new Set(hits.map((h) => h.split(':')[0]))
    expect([...files].sort()).toEqual([
      '/src/components/CompareDesk.tsx',
      '/src/components/EpisodePoster.tsx',
      '/src/components/GameImage.tsx',
      '/src/components/ImageViewer.tsx',
      '/src/components/ProfileImage.tsx',
      '/src/screens/Home.tsx',
    ])
    for (const [p, t] of sources.filter(([p]) => /components\/(CompareDesk|GameImage|ImageViewer)\.tsx$/.test(p))) {
      for (const m of t.matchAll(/<img\b[\s\S]*?\/>/g)) expect(m[0], p).toMatch(/src=\{(objectUrl|src)\}/)
    }
    const home = sources.find(([p]) => p === '/src/screens/Home.tsx')?.[1] ?? ''
    expect(home).toContain("import desk from '../brand/case-desk.webp'")
    const profile = sources.find(([p]) => p === '/src/components/ProfileImage.tsx')?.[1] ?? ''
    expect(profile).toContain("const { objectUrl } = useAuthImage(url ?? '', token, !!url)")
    for (const [body, value] of [[home, 'desk'], [profile, 'objectUrl']]) {
      const tags = body.match(/<img\b[\s\S]*?\/>/g) ?? []
      expect(tags).toHaveLength(1)
      expect(tags[0]).toContain('src={' + value + '}')
      expect(tags[0]).not.toMatch(/srcset|\.\.\./i)
    }
    // 포스터는 고정된 공개 자산 또는 공개 라우트에서만 표시한다.
    const cover = sources.find(([p]) => p === '/src/components/EpisodePoster.tsx')?.[1] ?? ''
    expect(cover).toContain('scenario.hasPoster ? catalogFeature(scenario)?.poster ?? posterUrl(scenario.id) : null')
    const catalog = sources.find(([p]) => p === '/src/api/catalog.ts')?.[1] ?? ''
    expect(catalog).toContain("import clinicDoor from '../brand/clinic-door.webp'")
    expect(catalog.match(/poster: [^,]+/g)).toEqual(['poster: clinicDoor'])

    const poster = sources.find(([p]) => p === '/src/api/scenarios.ts')?.[1] ?? ''
    expect(poster).toMatch(/scenarios\/\$\{encodeURIComponent\(id\)\}\/poster|\/poster/)
    expect(poster).not.toMatch(/assets\//)
  })

  it('방 이미지 요청은 useAuthImage(fetch + Authorization) 한 곳에서만 나가고 /api/ 로 시작하는 URL 에만 토큰을 붙인다', () => {
    const body = sources.find(([p]) => p === '/src/components/useAuthImage.ts')?.[1] ?? ''
    expect(body).toContain("Authorization: `Bearer ${token}`")
    expect(body).toMatch(/startsWith\('\/api\/'\)/)
    expect(find(/\/assets\//).filter((l) => !l.startsWith('/src/api/') && !l.includes('//'))).toEqual([])
  })

  it('<link rel=preload|prefetch>, <picture>/<source>/<video>/<iframe>, new Image(), CSS url(/api/...) 가 없다', () => {
    expect(find(/<link\b|<picture\b|<source\b|<video\b|<audio\b|<iframe\b|<embed\b|<object\b|new Image\(|\bPreload\b|prefetch/i)).toEqual([])
    expect(find(/url\(\s*['"]?\/api\//)).toEqual([])
    expect(find(/background(-image)?\s*:\s*[^;]*url\(\s*['"]?(?!data:)/)).toEqual([])
  })

  it('alt / aria-label / title 에 id·ref·url·path·file 값을 넣지 않는다', () => {
    const hits = find(/\b(alt|aria-label|title)=\{?[`'"][^`'"]*\$\{[^}]*\b(id|Id|ref|url|path|file|asset|image\.url)\b/)
    expect(hits).toEqual([])
    expect(find(/aria-label=\{?[`'"][^`'"]*\/api\//)).toEqual([])
  })

  it('오류·실패 문구에 경로·ID·파일명·서버 사유를 쓰지 않는다 (이미지 실패는 단일 일반 문구)', () => {
    const t = sources.find(([p]) => p === '/src/components/useAuthImage.ts')?.[1] ?? ''
    expect(t).toContain("IMAGE_FAIL_TEXT = '이미지를 불러오지 못했습니다.'")
    expect(find(/IMAGE_FAIL_TEXT|이미지를 불러오지 못했습니다/).filter((l) => /\$\{/.test(l) && !l.includes('IMAGE_FAIL_TEXT}'))).toEqual([])
  })

  it('target=_blank 링크는 rel=noopener 를 쓴다', () => {
    const hits = find(/target=["']_blank["']/).filter((l) => !/noopener/.test(l))
    expect(hits).toEqual([])
  })
})

describe('빌드 산출물 (frontend/dist)', () => {
  const files = Object.entries(dist)
  const maybe = files.length ? it : it.skip

  maybe('합성 시나리오 텍스트·센티널·테스트 ID·본편 식별자가 번들에 없다', () => {
    const bad = /SENTINEL|PUBLICMARK|syn-location|syn-sec|syn-slow|\bev-[a-z]+-[a-z]+|\bpu-[a-z]+-[a-z]+|decisive-photo|plain-photo|ep00|lost-trophy|SERVER_SECRET|realserver-test-secret|pointsTo|mandatoryRevealBy|availableRounds/
    const hits = files.flatMap(([p, t]) => (bad.test(t) ? [p + ': ' + (t.match(bad) ?? [])[0]] : []))
    expect(hits).toEqual([])
  })

  maybe('소스맵 참조와 .map 파일이 없다', () => {
    expect(files.filter(([, t]) => /sourceMappingURL/.test(t)).map(([p]) => p)).toEqual([])
    expect(Object.keys(import.meta.glob('/dist/**/*.map'))).toEqual([])
  })

  maybe('번들에 평문 http 개발 주소(localhost/127.0.0.1)가 박혀 있지 않다', () => {
    expect(files.filter(([, t]) => /https?:\/\/(localhost|127\.0\.0\.1)/.test(t)).map(([p]) => p)).toEqual([])
  })
})

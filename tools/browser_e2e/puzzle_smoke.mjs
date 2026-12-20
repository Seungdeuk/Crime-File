// 저장소 루트에서 node tools/browser_e2e/puzzle_smoke.mjs
// Chrome, Node 22+, backend/.venv, frontend/node_modules 필요. 본편 경로는 사용하지 않는다.
import { execFileSync, spawn } from 'node:child_process'
import { randomBytes, randomUUID } from 'node:crypto'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { Browser, sleep, stopChild } from './cdp.mjs'
import { measure } from './mobile_smoke.mjs'

const root = resolve(import.meta.dirname, '../..')
const python = join(root, 'backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const frontend = join(root, 'frontend')
const vite = join(frontend, 'node_modules/vite/bin/vite.js')
const tmp = mkdtempSync(join(tmpdir(), 'cf-puzzle-'))
const dist = join(tmp, 'dist')
const scenarios = join(tmp, 'scenarios')
const fixture = join(scenarios, 'syn-puzzle')
const api = 'http://127.0.0.1:18721'
const site = 'http://127.0.0.1:18722'
const browser = new Browser()
let server, preview, step = '포트 확인'
const check = (ok) => { if (!ok) throw new Error('검증 실패') }
const mark = (name) => { step = name; console.log('검증 중 · ' + name) }
const json = (file) => JSON.parse(readFileSync(join(fixture, file), 'utf8'))

async function waitServer(child, url) {
  for (let n = 0; n < 150; n++) {
    check(child.exitCode === null)
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(1000) })
      if (r.ok) return
    } catch {}
    await sleep(100)
  }
  throw new Error('시작 시간 초과')
}

async function request(path, player, body) {
  const headers = { 'Content-Type': 'application/json' }
  if (player) headers.Authorization = 'Bearer ' + player.token
  const res = await fetch(api + '/api/rooms' + path, {
    method: body ? 'POST' : 'GET', headers, signal: AbortSignal.timeout(8000),
    body: body ? JSON.stringify({ requestId: randomUUID(), ...body }) : undefined,
  })
  if (!res.ok) { console.error('API 응답', res.status); throw new Error('API 오류') }
  return res.json()
}

try {
  for (const port of [18721, 18722, 18723]) {
    await new Promise((ok, fail) => {
      const probe = createServer()
      probe.once('error', fail).listen(port, '127.0.0.1', () => probe.close(ok))
    })
  }
  mark('임시 합성 시나리오 및 빌드')
  execFileSync(python, [join(root, 'tools/synthetic/hotspot.py'), fixture, '--puzzles'], { stdio: 'ignore' })
  const scenario = json('scenario.json')
  const variant = json('variants/4.json')
  const puzzle = variant.puzzles.find(p => p.id === 'pz-math')
  const reward = variant.evidence.find(e => e.id === puzzle.rewards[0])
  const place = scenario.locations.find(l => l.id === puzzle.locationId)
  const spot = place.hotspots.find(h => h.id === puzzle.hotspotId)
  check(scenario.id === 'syn-puzzle' && place.name && spot && reward)
  for (const round of scenario.rounds) {
    if (round.type === 'investigation') { round.durationSec = 120; round.advance = { mode: 'all_ready' }; break }
    round.durationSec = 5
  }
  writeFileSync(join(fixture, 'scenario.json'), JSON.stringify(scenario))
  const env = {
    ...process.env, SCENARIO_DIR: scenarios, DB_PATH: join(tmp, 'game.db'),
    SERVER_SECRET: randomBytes(32).toString('hex'), PUBLIC_BASE_URL: site, CORS_ORIGINS: site,
    CF_API_TARGET: api, PYTHONDONTWRITEBYTECODE: '1',
  }
  execFileSync(process.execPath, [vite, 'build', '--bypass-lock', '--outDir', dist], { cwd: frontend, env, stdio: 'ignore' })
  mark('격리 서버 기동')
  // Windows 가상환경 실행기가 자식 프로세스를 남기지 않도록 stdin 종료로 uvicorn을 정리한다.
  const boot = `
import sys, threading, uvicorn
server = uvicorn.Server(uvicorn.Config("app.main:create_app", factory=True, host="127.0.0.1",
                                       port=18721, access_log=False, log_level="error"))
def stop():
    sys.stdin.read()
    server.should_exit = True
threading.Thread(target=stop, daemon=True).start()
server.run()
`
  server = spawn(python, ['-c', boot], { cwd: join(root, 'backend'), env, stdio: ['pipe', 'ignore', 'ignore'], windowsHide: true })
  await waitServer(server, api + '/api/scenarios')
  preview = spawn(process.execPath, [vite, 'preview', '--host', '127.0.0.1', '--port', '18722', '--strictPort', '--bypass-lock', '--outDir', dist],
    { cwd: frontend, env, stdio: 'ignore', windowsHide: true })
  await waitServer(preview, site)
  mark('모바일 Chrome 및 4인 방 준비')
  await browser.start({ port: 18723, profile: join(tmp, 'chrome') })
  for (const [width, height] of [[360,740], [390,844], [430,932]]) {
    await play(width, height)
  }
  async function play(width, height) {
    const tab = await browser.tab('host' + width)
    tab.captureBodies = false
    await tab.viewport(width, height)
    await tab.goto(site)
    const host = await request('', null, { scenarioId: scenario.id, players: 4, nickname: '테스터' })
    const room = '/' + host.roomCode
    const state = (player = host) => request(room + '/state', player)
    const players = [host]
    for (let i = 1; i <= 3; i++) players.push(await request(room + '/join', null, { nickname: '참가자' + i }))
    for (const player of players) await request(room + '/ready', player, { ready: true })
    await request(room + '/start', host, {})
    await tab.fn(({ roomCode, token, playerId, seatNo }) => {
      localStorage.setItem('crimefile:' + roomCode, JSON.stringify({ token, playerId, seatNo }))
    }, host)
    await tab.goto(site + '/r' + room)
    const see = (css, timeout = 5000) => tab.waitFor('!!document.querySelector(' + JSON.stringify(css) + ')?.getClientRects().length', timeout)
    const tap = async (css) => { await see(css); await sleep(300); await tab.tap(css) }
    const fit = async () => {
      check(await tab.fn(w => innerWidth === w && document.documentElement.scrollWidth <= innerWidth, width))
      await measure(tab, step)
    }
    mark('첫 조사 라운드 진입 및 장소 카드 확인')
    await see('.hs-place-button', 40000)
    check(await tab.eval('!document.querySelector(".hs-map-toggle, .hs-spot, .hs-tools, [aria-label*=배치도], [aria-label*=평면도]")'))
    await fit()
    mark('장소 카드 선택·확정')
    const confirm = '.inv-confirm .inv-actions button:first-child'
    await tap('.hs-place-button[aria-label=' + JSON.stringify(place.name) + ']')
    await tap(confirm)
    await see('.hs-hit')
    mark('장소 내부 그림 확대·복원')
    await tap('.hs-tools button:first-child')
    await tab.waitFor('parseInt(document.querySelector(".hs-scale").innerText) > 100')
    await tap('.hs-tools button:nth-child(3)')
    await tab.waitFor('document.querySelector(".hs-scale").innerText === "100%"')
    await fit()
    const loc = s => s.investigation.locations.find(l => l.id === place.id)
    const entered = await state()
    check(entered.investigation.chargesLeft === 1 && loc(entered).detail.objectsLeft === 3)
    mark('그림에서 오브젝트 조사·퍼즐 발견')
    const hit = '.hs-hit[style*="left: ' + spot.x * 100 + '%"][style*="top: ' + Math.round(spot.y * 100000) / 1000 + '%"]'
    await tap(hit)
    await tap(confirm)
    await see('.pz-form')
    const locked = await state()
    check(loc(locked).detail.objectsLeft === 2 && locked.puzzles.length === 1 && !locked.puzzles[0].solved)
    await fit()
    mark('퍼즐 그림 전체화면 확대·닫기')
    await tap('.pz .gi-btn')
    await see('.iv-full')
    await tap('.iv-bar [aria-label="확대"]')
    const zoom = await tab.waitFor('parseInt(document.querySelector(".iv-zoom-text").innerText) > 100 && document.querySelector(".iv-zoom-text").innerText')
    await tap('.iv-bar [aria-label="원래 크기로"]')
    await tab.waitFor('document.querySelector(".iv-zoom-text").innerText === "100%"')
    const center = await tab.rect('.iv-stage')
    for (let i = 0; i <= 6; i++) {
      const touchPoints = [-1, 1].map((dir, id) => ({ id, x: center.x + dir * (30 + i * 10), y: center.y }))
      await tab.send('Input.dispatchTouchEvent', { type: i ? 'touchMove' : 'touchStart', touchPoints })
      await sleep(35)
    }
    await tab.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    const pinch = await tab.waitFor('parseInt(document.querySelector(".iv-zoom-text").innerText) > 150 && document.querySelector(".iv-zoom-text").innerText')
    await fit()
    await tap('.iv-bar [aria-label="닫기"]')
    mark('입력 포커스와 가상 키보드 높이에서 진행 영역 숨김·복원')
    await see('.gm-action button')
    await tap('.pz-form input')
    await tab.viewport(width, height - 280)
    check(await tab.eval('document.activeElement.matches(".pz-form input") && !document.querySelector(".gm-action").getClientRects().length'))
    await tab.viewport(width, height)
    await tab.eval('document.activeElement.blur()')
    await see('.gm-action button')
    const submit = async value => {
      await tab.type('.pz-form input', value)
      await tap('.pz-form button[type="submit"]:enabled')
    }
    mark('오답 거부 및 보상 미지급')
    const wrong = '0'.repeat(puzzle.input.length)
    check(!puzzle.answers.includes(wrong))
    await submit(wrong)
    await tab.waitFor('document.body.innerText.includes("정답이 아닙니다")')
    await fit()
    const refused = await state()
    check(!refused.puzzles[0].solved && !refused.evidence.mine.some(e => e.title === reward.title))
    mark('정답 제출 및 보상 1건 지급')
    await submit(puzzle.answers[0])
    await see('.pz-done')
    await see('.pz .hs-evidence')
    await fit()
    const solved = await state()
    check(solved.puzzles[0].solved && solved.evidence.mine.filter(e => e.title === reward.title).length === 1)
    check(loc(solved).detail.objectsLeft === 2 && solved.investigation.chargesLeft === 1)
    mark('개인 증거함·다른 참가자와 격리')
    await tap('.pz-board')
    await see('.eb-item-title')
    check(await tab.fn(title => [...document.querySelectorAll('.eb-item-title')].some(e => e.innerText === title), reward.title))
    await tap('.eb-item-toggle')
    await see('[role="dialog"] .eb-doc-meta')
    check(await tab.fn(line => document.querySelector('[role="dialog"]').innerText.includes(line), reward.content.lines[0]))
    await fit()
    for (const player of players.slice(1)) {
      const other = await state(player)
      check(![...other.evidence.mine, ...other.evidence.shared].some(e => e.title === reward.title))
    }
    check(tab.errors.length === 0)
    console.log('통과', browser.chrome.version.Browser, width + '×' + height, '버튼 확대', zoom, '핀치 확대', pinch, '미처리 예외 0건', '화면 측정', tab.measures, '터치 대상 누적', tab.touchCount)
    await browser.closeTab(tab.name)
  }
} catch (err) {
  // 평가식이나 응답에는 인증 정보가 들어갈 수 있어 원문은 기록하지 않는다.
  console.error('실패 ·', step, err.name, err.code ?? '', '위치', err.stack?.match(/puzzle_smoke\.mjs:(\d+)/)?.[1] ?? '-')
  process.exitCode = 1
} finally {
  const results = await Promise.allSettled([browser.cdp ? browser.quit() : stopChild(browser.chrome?.proc), stopChild(preview)])
  if (results.some(r => r.status === 'rejected')) process.exitCode = 1
  server?.stdin.end()
  for (let i = 0; i < 100 && server?.exitCode === null; i++) await sleep(100)
  if (server?.exitCode === null) { await stopChild(server); process.exitCode = 1 }
  rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 })
}

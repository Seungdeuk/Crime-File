// 저장소 루트에서 node tools/browser_e2e/recovery_smoke.mjs
// Chrome 1명과 REST 참가자 3명. 모든 서버·DB·프로필은 이 실행에서만 사용한다.
import { spawn, execFileSync } from 'node:child_process'
import { randomBytes, randomUUID } from 'node:crypto'
import { isDeepStrictEqual } from 'node:util'
import { once } from 'node:events'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { resolve, join } from 'node:path'
import { createServer } from 'node:net'
import { Browser, sleep } from './cdp.mjs'
import { measure } from './mobile_smoke.mjs'

const backend = resolve(import.meta.dirname, '../../backend')
const frontend = resolve(backend, '../frontend')
const python = process.env.CF_PYTHON || join(backend, '.venv', 'Scripts', 'python.exe')
const vite = join(frontend, 'node_modules/vite/bin/vite.js')
const api = 'http://127.0.0.1:18731'
const web = 'http://127.0.0.1:18732'
const dir = mkdtempSync(join(tmpdir(), 'cf-recovery-'))
const scenarios = join(dir, 'scenarios')
const env = { ...process.env, PUBLIC_BASE_URL: web, CORS_ORIGINS: web, SERVER_SECRET: randomBytes(32).toString('hex'),
  SCENARIO_DIR: scenarios, DB_PATH: join(dir, 'game.db'), PYTHONDONTWRITEBYTECODE: '1' }
const browser = new Browser()
let server, preview, stage
function step(name) { stage = name; console.log(name) }
function check(ok) { if (!ok) throw new Error() }
async function until(test, timeout = 18000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    if (await test()) return
    await sleep(150)
  }
  throw new Error()
}
function start(cmd, args, cwd, vars) {
  const child = spawn(cmd, args, { cwd, env: vars, windowsHide: true, stdio: 'ignore' })
  child.on('error', () => { child.failed = true })
  return child
}
async function ready(proc, url) {
  await until(async () => {
    check(!proc.failed && proc.exitCode === null)
    return fetch(url, { signal: AbortSignal.timeout(1500) }).then(r => r.ok, () => false)
  })
}
async function stop(proc) {
  if (!proc?.pid || proc.exitCode !== null || proc.signalCode !== null) return
  const done = once(proc, 'exit')
  proc.kill('SIGKILL')
  await done
}
async function startApi() {
  server = start(python, ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1',
    '--port', '18731', '--ws-max-size', '4096', '--no-access-log', '--log-level', 'warning'], backend, env)
  await ready(server, api + '/api/health')
}
async function request(path, player, body) {
  const r = await fetch(api + '/api/rooms' + path, {
    method: body ? 'POST' : 'GET', signal: AbortSignal.timeout(5000),
    headers: { 'Content-Type': 'application/json', ...(player && { Authorization: 'Bearer ' + player.token }) },
    body: body && JSON.stringify({ ...body, requestId: randomUUID() }),
  })
  if (!r.ok) { console.error('HTTP', r.status); throw new Error() }
  return r.json()
}

async function run() {
  step('전용 포트 확인 및 합성 데이터 생성')
  for (const port of [18731, 18732, 18733]) {
    const probe = createServer().listen(port, '127.0.0.1')
    await once(probe, 'listening')
    await new Promise(resolveClose => probe.close(resolveClose))
  }
  execFileSync(python, [join(import.meta.dirname, 'make_scenarios.py'), scenarios], { cwd: backend, env, stdio: 'ignore' })
  step('임시 빌드와 로컬 서버 실행')
  const dist = join(dir, 'dist')
  const opts = { cwd: frontend, windowsHide: true, stdio: 'ignore', env: { ...process.env, CF_API_TARGET: api } }
  execFileSync(process.execPath, [vite, 'build', '--bypass-lock', '--outDir', dist], opts)
  await startApi()
  preview = start(process.execPath, [vite, 'preview', '--outDir', dist, '--host', '127.0.0.1', '--port', '18732', '--strictPort', '--bypass-lock'], frontend, opts.env)
  await ready(preview, web)
  step('Chrome 실행 및 4인 게임 준비')
  await browser.start({ port: 18733, profile: join(dir, 'chrome') })
  console.log(browser.chrome.version.Browser)
  const t = await browser.tab('host')
  const resetLogs = () => {
    check(!t.errors.length)
    t.clearLogs()
  }
  t.captureBodies = false
  await t.viewport(390, 844)
  // 뒤로가기로 처음 방문한 문서가 복원돼도 소켓을 추적할 수 있도록 첫 방문 전에 등록한다.
  await t.send('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(target, args) {
        if (window.blockWs) throw new Error('QA')
        return window.gameSocket = Reflect.construct(target, args)
      }
    })` })
  await t.goto(web)
  const host = await request('', null, { scenarioId: 'syn-slow', players: 4, nickname: '방장' })
  const code = host.roomCode
  const action = (path, body, p = host) => request('/' + code + '/' + path, p, body)
  const state = () => action('state')
  const players = [host]
  for (let i = 1; i < 4; i++) players.push(await action('join', { nickname: '참가자' + i }, null))
  for (const p of players) await action('ready', { ready: true }, p)
  await action('start', {})
  for (const id of ['r-read', 'r-intro']) {
    await until(async () => (await state()).phase.roundId === id)
    const { roundIndex } = (await state()).phase
    for (const p of players) await action('round/ready', { roundIndex }, p)
  }
  await until(async () => (await state()).phase.roundId === 'r-inv1')
  const initial = await state()
  await action('investigate', { roundIndex: initial.phase.roundIndex, locationId: 'atrium' })
  const before = await state()
  check(before.evidence.mine.length > 0 && before.investigation.chargesLeft === initial.investigation.chargesLeft - 1)
  await t.fn(({ roomCode, token, playerId, seatNo }) => {
    localStorage.setItem('crimefile:' + roomCode, JSON.stringify({ token, playerId, seatNo }))
  }, host)
  const connected = () => t.eval("window.gameSocket?.readyState === 1 && document.querySelector('.gm-status')?.textContent.includes('연결됨') && !document.querySelector('.cf-conn')")
  const received = () => t.ws.some(f => f.event === 'frame' && JSON.parse(f.data).type === 'state')
  const polls = () => t.net.filter(r => r.url.endsWith('/state') && r.status === 200)
  const tap = async sel => {
    check(await t.rect(sel))
    await sleep(320)
    await t.tap(sel)
  }
  const tab = exact => tap({ tag: '[role=tab]', exact })
  const role = async () => {
    await tab('내 역할')
    await t.waitFor("!!document.querySelector('.gm-cover')?.getClientRects().length")
    await tap('.gm-role__toggle')
    await t.waitFor("document.querySelector('.gm-script')?.innerText.length > 0")
    // 합성 배역 중 일부만 초상화가 있다. 내 공개 프로필과 카드 표시가 일치해야 한다.
    const me = before.players.find(p => p.characterId === before.you.characterId)
    check(me)
    if (me.portrait) {
      await t.waitFor("!!document.querySelector('.gm-script .gm-ident__pic .gi-img')?.naturalWidth")
    } else {
      check(await t.eval("!document.querySelector('.gm-script .gm-ident__pic')"))
    }
    return t.eval("document.querySelector('.gm-script').innerText")
  }
  const note = 'QA-' + randomUUID()
  const memo = 'textarea[aria-label="개인 메모"]'
  const pick = '.eb-suspects button:nth-child(2)'
  const boardOk = () => t.fn((memo, pick, note) =>
    document.querySelector(memo)?.value === note &&
    document.querySelector(pick)?.getAttribute('aria-checked') === 'true' &&
    !!document.querySelector('.eb-star[aria-pressed=true]'), memo, pick, note)
  step('역할 가림·열람과 개인 메모·별표·임시 지목 저장')
  await t.goto(web + '/r/' + code)
  await until(async () => received() && await connected())
  step('역할 카드 열기')
  const originalRole = await role()
  step('개인 증거 별표')
  await tab('증거함')
  await t.waitFor("!!document.querySelector('.eb-star:not(:disabled)')?.getClientRects().length")
  await tap('.eb-star')
  await t.waitFor("!!document.querySelector('.eb-star[aria-pressed=true]')")
  step('임시 지목')
  await tap(pick)
  await t.waitFor("!!document.querySelector('.eb-suspects button:nth-child(2)[aria-checked=true]')")
  step('개인 메모 저장 확인')
  await t.rect(memo)
  await sleep(350)
  await t.type(memo, note)
  await until(async () => {
    const b = await action('me/board')
    return b.note === note && b.starred.length === 1 && b.suspectId && await boardOk()
  })
  const board = await action('me/board')
  const card = await action('me/role')
  step('WebSocket 단절 후 HTTP 폴링으로 일시정지 수신')
  resetLogs()
  await t.eval('window.blockWs = true; window.gameSocket.close()')
  await until(() => t.ws.some(f => f.event === 'closed') && polls().length > 0)
  await action('pause', {})
  await until(async () => polls().length >= 2 && await t.eval("document.querySelector('.gm-status')?.textContent.includes('일시정지') && !!document.querySelector('.cf-conn--polling')"))
  check(!received())
  console.log('폴링 성공 횟수', polls().length)
  step('WebSocket 자동 재연결과 폴링 중단 확인')
  resetLogs()
  await t.eval('window.blockWs = false')
  await until(async () => received() && await connected())
  resetLogs()
  await action('resume', {})
  await until(async () => received() && await t.eval("!document.querySelector('.gm-status')?.textContent.includes('일시정지')"))
  await sleep(3600)
  check(polls().length === 0)
  step('서버 강제 종료와 실제 연결 실패 확인')
  resetLogs()
  await stop(server)
  await until(async () => t.ws.some(f => f.event === 'closed') &&
    t.net.some(r => r.url.endsWith('/state') && (r.failed || r.status >= 500)) &&
    await t.eval("!!document.querySelector('.cf-conn--reconnecting')"))
  step('같은 DB와 키로 서버 재기동 후 자동 복구 확인')
  resetLogs()
  await startApi()
  await until(async () => received() && await connected())
  check(await boardOk())
  async function verify() {
    const s = await state()
    check(s.phase.roundId === before.phase.roundId && !s.phase.paused && s.you.playerId === host.playerId &&
      s.you.characterId === before.you.characterId && s.investigation.chargesLeft === before.investigation.chargesLeft &&
      isDeepStrictEqual(s.evidence.mine, before.evidence.mine))
    check(isDeepStrictEqual(card, await action('me/role')) && isDeepStrictEqual(board, await action('me/board')))
    for (const p of players.slice(1)) {
      const other = await action('me/board', undefined, p)
      check(!other.note && !other.suspectId && !other.starred.length)
    }
  }
  await verify()
  step('새로고침 후 세션·역할·증거·개인 보드와 다른 좌석 분리 확인')
  resetLogs()
  await t.reload()
  await until(async () => received() && await connected())
  check(await role() === originalRole)
  await tab('증거함')
  await until(boardOk)
  await verify()
  for (const [width, height] of [[360,740], [390,844], [430,932]]) {
    step(width + 'px 백그라운드 동결·복귀, 뒤로가기·이어하기')
    await t.viewport(width, height)
    await measure(t, stage)
    await t.send('Page.setWebLifecycleState', { state: 'frozen' })
    await sleep(1500)
    await t.send('Page.setWebLifecycleState', { state: 'active' })
    await t.send('Page.bringToFront')
    await until(async () => await connected() && await boardOk())
    const { entries, currentIndex } = await t.send('Page.getNavigationHistory')
    const previous = entries[currentIndex - 1]
    check(previous?.url === web + '/')
    await t.send('Page.navigateToHistoryEntry', { entryId: previous.id })
    await t.waitFor('!!document.querySelector("#home-resume-h")')
    await measure(t, stage)
    resetLogs()
    await tap({ tag: 'button', exact: '이 방으로 돌아가기' })
    await until(async () => received() && await connected())
    check(await role() === originalRole)
    await tab('증거함')
    await until(boardOk)
    await verify()
    await t.reload()
    await until(connected)
    await tab('증거함')
    await until(boardOk)
    await verify()
  }
  check(!t.errors.length)
}

try {
  await run()
} catch (err) {
  // 오류 객체에는 요청·세션 데이터가 들어 있을 수 있다.
  console.error('실패 단계', stage, err.name, err.stack?.match(/recovery_smoke\.mjs:(\d+)/g)?.slice(0, 3))
  process.exitCode = 1
} finally {
  const results = await Promise.allSettled([stop(server), stop(preview), browser.cdp ? browser.quit() : stop(browser.chrome?.proc)])
  if (results.some(r => r.status === 'rejected')) process.exitCode = 1
  rmSync(dir, { recursive: true, force: true, maxRetries: 8, retryDelay: 300 })
}
if (!process.exitCode) console.log('브라우저 복구 검증 통과')

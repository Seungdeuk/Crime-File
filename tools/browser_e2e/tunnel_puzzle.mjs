// node tools/browser_e2e/tunnel_puzzle.mjs <외부 QA 서버의 HTTPS 원점>
// 서버는 tools/synthetic/hotspot.py --puzzles로 만든 syn-puzzle을 제공해야 한다.
// 첫 조사 전 각 5초, 첫 조사 120초 이상. 방장만 모바일 Chrome, 나머지 세 명은 API로 참여한다.
import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { Browser, sleep, stopChild } from './cdp.mjs'

const root = resolve(import.meta.dirname, '../..')
const python = join(root, 'backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const browser = new Browser()
const port = 18929
const check = ok => { if (!ok) throw new Error('검증 실패') }
let step = '외부 QA 주소 확인', tmp
const mark = name => { step = name; console.log('검증 중 · ' + name) }

try {
  check(process.argv.length === 3 && /^https:\/\/[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com\/?$/.test(process.argv[2]))
  const site = new URL(process.argv[2]).origin
  const api = async (path, player, body) => {
    const headers = { Accept: 'application/json' }
    if (body) headers['Content-Type'] = 'application/json'
    if (player) headers.Authorization = 'Bearer ' + player.token
    const res = await fetch(site + '/api/' + path, {
      method: body ? 'POST' : 'GET', headers, redirect: 'error', signal: AbortSignal.timeout(20000),
      body: body ? JSON.stringify({ requestId: randomUUID(), ...body }) : undefined,
    })
    if (!res.ok) { console.error('API 응답', res.status); throw new Error('API 오류') }
    check(res.headers.get('content-type')?.includes('application/json'))
    return res.json()
  }
  const request = (path, player, body) => api('rooms' + path, player, body)

  mark('합성 시나리오 대조')
  tmp = mkdtempSync(join(tmpdir(), 'cf-qa-tunnel-puzzle-'))
  const fixture = join(tmp, 'syn-puzzle')
  const json = file => JSON.parse(readFileSync(join(fixture, file), 'utf8'))
  execFileSync(python, ['-B', join(root, 'tools/synthetic/hotspot.py'), fixture, '--puzzles'], { stdio: 'ignore' })
  const scenario = json('scenario.json')
  const variant = json('variants/4.json')
  const puzzle = variant.puzzles.find(p => p.id === 'pz-math')
  const reward = variant.evidence.find(e => e.id === puzzle.rewards[0])
  const place = scenario.locations.find(l => l.id === puzzle.locationId)
  const spot = place.hotspots.find(h => h.id === puzzle.hotspotId)
  check(scenario.id === 'syn-puzzle' && place.name && spot && reward)
  const remote = await api('scenarios/syn-puzzle')
  check(remote.id === scenario.id && remote.availability === 'available' && Number(remote.episode) === scenario.episode &&
    remote.title === scenario.title && remote.publicSynopsis === scenario.publicSynopsis &&
    remote.supportedPlayers.length === 1 && remote.supportedPlayers[0] === 4)
  mark('모바일 Chrome 기동')
  await new Promise((ok, fail) => {
    const probe = createServer()
    probe.once('error', fail).listen(port, '127.0.0.1', () => probe.close(ok))
  })
  await browser.start({ port, profile: join(tmp, 'chrome') })
  const tab = await browser.tab('host')
  tab.captureBodies = false
  await tab.viewport(360, 740)
  await tab.goto(site + '/episodes/syn-puzzle')
  check(await tab.eval('location.origin') === site)
  await tab.waitFor('!!document.getElementById("ep-create-h")', 20000)
  mark('합성 4인 방 준비')
  const host = await request('', null, { scenarioId: scenario.id, players: 4, nickname: '테스터' })
  check(/^[A-Z0-9]{4,12}$/.test(host.roomCode))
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
  check(await tab.eval('location.origin') === site)
  const see = (css, timeout = 20000) => tab.waitFor('!!document.querySelector(' + JSON.stringify(css) + ')?.getClientRects().length', timeout)
  const tap = async (css) => { await see(css); await sleep(300); await tab.tap(css) }
  const fit = async () => check(await tab.eval('innerWidth === 360 && document.documentElement.scrollWidth <= innerWidth'))
  mark('첫 조사 라운드 진입 및 장소 카드 확인')
  await see('.hs-place-button', 60000)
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
  const loc = s => s.investigation.locations.find(l => l.id === place.id)
  const entered = await state()
  check(entered.investigation.chargesLeft === 1 && loc(entered).detail.objectsLeft === 3)
  mark('그림에서 오브젝트 조사·퍼즐 발견')
  const hit = '.hs-hit[style*="left: ' + spot.x * 100 + '%"][style*="top: ' + Math.round(spot.y * 100000) / 1000 + '%"]'
  await tap(hit)
  await tap(confirm)
  await see('.pz-form')
  const locked = await state()
  check(!JSON.stringify(locked).includes(reward.content.lines[0]))
  check(locked.puzzles[0].rewardRefs.length === 0 && !locked.puzzles[0].hints?.length)
  check(!('answers' in locked.puzzles[0]) && !('explanation' in locked.puzzles[0]))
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
  const submit = async value => {
    await tab.type('.pz-form input', value)
    await tap('.pz-form button[type="submit"]:enabled')
  }
  mark('오답 거부 및 보상 미지급')
  const wrong = '0'.repeat(puzzle.input.length)
  check(!puzzle.answers.includes(wrong))
  await submit(wrong)
  await tab.waitFor('document.body.innerText.includes("정답이 아닙니다")', 20000)
  const refused = await state()
  check(!refused.puzzles[0].solved && !refused.evidence.mine.some(e => e.title === reward.title))
  check(refused.puzzles[0].rewardRefs.length === 0 && !JSON.stringify(refused).includes(reward.content.lines[0]))
  check(loc(refused).detail.objectsLeft === 2 && refused.investigation.chargesLeft === 1)
  mark('정답 제출 및 보상 1건 지급')
  await submit(puzzle.answers[0])
  await see('.pz-done')
  await see('.pz .hs-evidence')
  const solved = await state()
  check(solved.puzzles[0].solved && solved.evidence.mine.filter(e => e.title === reward.title).length === 1)
  check(solved.puzzles[0].rewardRefs.length === 1 && solved.evidence.mine.some(e =>
    e.title === reward.title && !e.shared && e.ref === solved.puzzles[0].rewardRefs[0]))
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
    check(!JSON.stringify(other).includes(reward.content.lines[0]))
    check(!other.puzzles?.some(p => p.ref === locked.puzzles[0].ref))
    check(![...other.evidence.mine, ...other.evidence.shared].some(e => e.title === reward.title))
  }
  check(tab.errors.length === 0)
  check(tab.net.filter(r => r.method === 'POST' && r.url.endsWith('/answer') && r.status === 200).length === 2)
  console.log('통과', browser.chrome.version.Browser, '360×740', '버튼 확대', zoom, '핀치 확대', pinch, '미처리 예외 0건')
} catch (err) {
  // 요청 주소·본문·브라우저 로그·예외 원문은 출력하지 않는다.
  console.error('실패 ·', step, '위치', err.stack?.match(/tunnel_puzzle\.mjs:(\d+)/)?.[1] ?? '-')
  process.exitCode = 1
} finally {
  try {
    if (browser.cdp) await browser.quit()
    else await stopChild(browser.chrome?.proc)
    if (tmp) rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 })
  } catch {
    console.error('임시 환경 정리 실패')
    process.exitCode = 1
  }
}

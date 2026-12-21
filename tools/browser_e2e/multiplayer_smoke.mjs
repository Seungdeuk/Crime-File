// 실제 headless Chrome: 참가자마다 별도 컨텍스트. 테스트 자료와 DB는 매번 새로 생성한다.
import { Browser, sleep, stopChild } from './cdp.mjs'
import { measure } from './mobile_smoke.mjs'
import assert from 'node:assert/strict'
import { spawn, execFileSync } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import net from 'node:net'
import { randomBytes } from 'node:crypto'

const root = path.resolve(import.meta.dirname, '../..')
const backend = path.join(root, 'backend')
const front = path.join(root, 'frontend')
const python = path.join(backend, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const vite = path.join(front, 'node_modules/vite/bin/vite.js')
const sizes = process.argv.slice(2).map(Number)
if (!sizes.length) sizes.push(4, 5, 6)
assert(sizes.every(n => [4, 5, 6].includes(n)))
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'cf-multi-'))
const dist = path.join(out, 'dist')
const scenarios = path.join(out, 'scenarios')
const api = 'http://127.0.0.1:18711'
const web = 'http://127.0.0.1:18712'
const children = []
const b = new Browser()
const widths = [[360, 740], [390, 844], [430, 932], [768, 1024], [1280, 800], [375, 667]]
const all = (tabs, fn) => Promise.all(tabs.map(fn))
let stage = '시작'
const mark = s => { stage = s; console.log(s) }
async function wait(fn, label, timeout = 12000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    if (await fn()) return
    await sleep(120)
  }
  throw Error('시간 초과: ' + label)
}

async function checkPorts() {
  for (const port of [18711, 18712, 18713]) {
    const probe = net.createServer().listen(port, '127.0.0.1')
    await once(probe, 'listening')
    await new Promise(resolve => probe.close(resolve))
  }
}
async function start() {
  await checkPorts()
  execFileSync(python, ['-B', path.join(import.meta.dirname, 'make_scenarios.py'), scenarios], { cwd: backend })
  const file = path.join(scenarios, 'syn-slow/scenario.json')
  const data = JSON.parse(fs.readFileSync(file))
  // 동의할 수 없는 두 라운드의 실제 만료와 다음 단계 전환을 기다린다.
  for (const r of data.rounds) {
    if (r.id === 'r-inv1') r.durationSec = 22
    if (r.id === 'r-talk2') r.durationSec = 5
  }
  fs.writeFileSync(file, JSON.stringify(data))
  execFileSync(process.execPath, [vite, 'build', '--bypass-lock', '--outDir', dist], { cwd: front, stdio: 'pipe' })
  const env = { ...process.env, CORS_ORIGINS: web, SCENARIO_DIR: scenarios, DB_PATH: path.join(out, 'game.db'),
    PUBLIC_BASE_URL: web, SERVER_SECRET: randomBytes(32).toString('hex'), CF_API_TARGET: api }
  children.push(spawn(python, ['-B', '-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1',
    '--port', '18711', '--no-access-log', '--ws-max-size', '4096'], { cwd: backend, env, stdio: 'ignore' }))
  children.push(spawn(process.execPath, [vite, 'preview', '--bypass-lock', '--host', '127.0.0.1', '--port', '18712', '--strictPort',
    '--outDir', dist], { cwd: front, env, stdio: 'ignore' }))
  await wait(async () => {
    assert(children.every(p => p.exitCode === null), '테스트 서버 종료 ' + children.map(p => p.exitCode).join('/'))
    try { return (await fetch(web + '/api/scenarios/syn-slow')).ok } catch { return false }
  }, '합성 서버', 30000)
  await b.start({ port: 18713, profile: path.join(out, 'chrome') })
  console.log(b.chrome.version.Browser)
}

const btn = exact => ({ tag: 'button', exact })
async function press(t, sel) {
  await wait(async () => {
    const rect = await t.rect(sel)
    return rect && !rect.disabled
  }, JSON.stringify(sel))
  await sleep(280)
  if (t.mobile) await t.tap(sel)
  else await t.click(sel)
}
const visible = (t, text) => t.waitFor('document.body.innerText.includes(' + JSON.stringify(text) + ')')
const has = (t, selector) => t.waitFor('!!document.querySelector(' + JSON.stringify(selector) + ')')
async function state(t) {
  const res = await fetch(api + '/api/rooms/' + t.code + '/state', { headers: { Authorization: 'Bearer ' + t.token } })
  assert.equal(res.status, 200)
  return res.json()
}
async function checkLayout(t) {
  const m = await t.eval('({overflow:document.documentElement.scrollWidth-innerWidth,small:[...document.querySelectorAll("input:not([type=radio]),textarea")].filter(x=>x.offsetWidth&&parseFloat(getComputedStyle(x).fontSize)<16).length})')
  assert(m.overflow <= 1, t.name + ' 가로 넘침 ' + m.overflow)
  assert.equal(m.small, 0, t.name + ' 작은 입력 글자')
  await measure(t, stage)
}
async function lobby(t) {
  await press(t, btn('건너뛰기'))
  await has(t, '.cf-code')
  t.code = await t.eval('document.querySelector(".cf-code").innerText.trim()')
  t.token = JSON.parse((await t.ls())['crimefile:' + t.code]).token
  await checkLayout(t)
}
async function consent(t, unused = false) {
  await press(t, '.gm-action > button')
  if (unused) await press(t, { tag: 'button', text: '그래도 ' })
}
async function phase(tabs, id, timeout = 15000) {
  await all(tabs, t => wait(async () => (await state(t)).phase?.roundId === id, id, timeout))
  await sleep(400)
  mark(tabs.length + '인 ' + id)
  await all(tabs, checkLayout)
}
async function scan(t, finished = false) {
  // 종료 시점과 상관없이 각 응답 자체의 상태로 공개 범위를 판단한다.
  const json = t.net.filter(r => r.url.startsWith(web + '/api/') && r.mime?.includes('json'))
  await wait(() => json.every(r => r.body !== undefined || r.bodyError), 'JSON 응답 수집')
  if (json.some(r => r.bodyError)) console.error('수집 누락 종류', json.filter(r => r.bodyError).map(r =>
    ['config', 'scenarios', 'preview', 'state', 'role', 'board'].find(k => r.url.endsWith('/' + k)) || '기타'))
  assert.equal(json.filter(r => r.bodyError).length, 0, 'API 본문 수집 실패')
  const frames = t.ws.filter(w => w.event === 'frame')
  const sources = finished ? [] : [await t.html()]
  const steps = new Set()
  let closed = false
  for (const body of [...json.map(r => r.body), ...frames.map(w => w.data)]) {
    const data = JSON.parse(body)
    const s = data.type === 'state' ? data.payload : data.state ?? data
    if (s.room?.status === 'FINISHED') {
      closed = true
      assert(s.result?.final && s.result.truth, '종료 상태에 진상 누락')
      continue
    }
    if (s.room?.status === 'RESULT') {
      const r = s.result
      steps.add(r.step)
      assert(!r.final && !r.truth)
      if (r.step < 1) assert(!r.counts && !r.ballots)
      if (r.step < 2) assert(!r.accusedId)
      if (r.step < 3) assert(!r.culpritId)
      if (r.step < 4) assert(!r.winner)
    }
    sources.push(body)
  }
  if (finished) assert(closed && [1, 2, 3, 4].every(step => steps.has(step)), '결과 또는 종료 프레임 누락')
  const tokens = sources.join('\n').match(/SENTINEL_[A-Z0-9_]+/g) || []
  assert(tokens.some(v => v.startsWith('SENTINEL_ROLE_')), '개인 역할 센티널 수집 실패')
  for (const token of new Set(tokens)) {
    assert(!/^SENTINEL_(MOTIVE|TRUTH|TIMELINE|KEYEXPL|ENDING)/.test(token), '종료 전 정답 노출')
    const m = token.match(/^SENTINEL_(ROLE|SECRET|PU|REL)_V\d_([A-Z]+)/)
    if (m && !token.endsWith('_PUBLIC')) assert(m[2].toLowerCase() === t.cid, '다른 참가자 비밀 노출')
    if (token.startsWith('SENTINEL_CULPRITBRIEF')) assert(t.cid === t.culprit, '타인 전용 브리핑 노출')
  }
  for (const body of sources) {
    assert(!/ev-smoking-gun|ev-culprit-hint|pu-hidden-twist|mandatoryRevealBy|availableRounds|"pointsTo"/.test(body), '내부 분류 노출')
  }
  assert(t.ws.some(w => w.event === 'frame'), 'WS 수신 없음')
  return sources.length
}
async function vote(t, target) {
  await has(t, '.vp-list')
  const names = await t.eval('[...document.querySelectorAll(".vp-name")].map(x=>x.innerText.trim())')
  assert(!names.includes(t.publicName), '자기 투표 후보 노출')
  await press(t, { tag: 'label.vp-card', text: target.publicName })
  await press(t, btn('투표하기'))
  await has(t, '[role=dialog]')
  await checkLayout(t)
  await press(t, btn('투표 확정'))
}
async function run(n) {
  mark(n + '인 방 생성·초대')
  const tabs = await Promise.all(widths.slice(0, n).map(async ([w, h], i) => {
    const t = await b.tab('group' + n + 'player' + i)
    t.mobile = w < 768
    t.measures = 0
    await t.viewport(w, h)
    return t
  }))
  const [host, ...guests] = tabs
  // 문서가 바뀌면 Chrome이 이전 응답을 폐기한다. 이동 전에 실제 수집까지 확인한다.
  const publicResponses = (t, count) => wait(() => t.net.filter(r =>
    r.url.startsWith(web + '/api/') && r.mime?.includes('json') && r.body !== undefined
  ).length >= count, '공개 화면 API 수집')
  await all(tabs.slice(0, 3), async t => {
    await t.goto(web)
    await has(t, '.cf-case')
    await publicResponses(t, 2)
    await checkLayout(t)
    await t.goto(web + '/episodes/syn-slow')
    await has(t, '#ep-create-h')
    await publicResponses(t, 3)
    await checkLayout(t)
  })
  await press(host, 'label.cf-chip:has(input[value="' + n + '"])')
  await host.type('input[maxlength="12"]', '조사반장')
  await press(host, btn('방 만들기'))
  await lobby(host)
  await has(host, 'svg.cf-qr[aria-label="방 참가 QR 코드"] path')
  const invite = await host.eval('document.querySelector(".cf-url").textContent.trim()')
  assert.equal(invite, web + '/r/' + host.code)
  await all(guests, async (t, i) => {
    await t.goto(invite)
    await has(t, 'input[maxlength="12"]')
    await checkLayout(t)
    await t.type('input[maxlength="12"]', '참가자' + (i + 1))
    await press(t, btn('참가'))
    await lobby(t)
    assert(t.code === host.code)
  })
  assert.equal(new Set(tabs.map(t => t.token)).size, n)
  // 입장하면서 참가자 목록 아래의 준비 버튼이 이동한다. 전원 표시에 맞춰 실제 탭한다.
  await all(tabs, async t => {
    await visible(t, '참가자' + (n - 1))
    await press(t, btn('준비 완료'))
    await visible(t, '준비 취소')
  })
  await press(host, btn('게임 시작'))
  await phase(tabs, 'r-read')
  await all(tabs, async t => {
    const s = await state(t)
    t.cid = s.you.characterId
    t.culprit = ({ 4: 'charlie', 5: 'echo', 6: 'foxtrot' })[n]
    t.publicName = s.players.find(p => p.characterId === t.cid).publicName
    await visible(t, '역할 정보가 가려져 있습니다')
    await press(t, btn('역할 열기'))
    await has(t, '.gm-script')
    assert(await t.eval('parseFloat(getComputedStyle(document.querySelector(".gm-script")).fontSize) >= 18'))
    await checkLayout(t)
    await press(t, btn('가리기'))
  })
  assert.equal(new Set(tabs.map(t => t.cid)).size, n)
  // 360px 화면에서 큰 글자로 세로 스크롤한 뒤에도 남은 시간이 보이는지 검사한다.
  await all(tabs.slice(0, 3), async host => {
    await host.eval('document.documentElement.style.fontSize="200%"; window.scrollTo(0,document.body.scrollHeight)')
    await sleep(550)
    await checkLayout(host)
    await host.waitFor('[...document.querySelectorAll(".gm-mini__time,.gm-status__time")].some(el=>{const r=el.getBoundingClientRect();return r.width>0&&r.top>=0&&r.bottom<=innerHeight&&el.scrollWidth<=el.clientWidth+1})')
    await host.eval('document.documentElement.style.removeProperty("font-size"); window.scrollTo(0,0)')
  })
  await sleep(350)
  await consent(host)
  await press(host, btn('동의 취소'))
  await wait(async () => !(await state(host)).roundReady.you, '동의 취소')
  await all(tabs, t => consent(t))
  await phase(tabs, 'r-brief')
  await phase(tabs, 'r-intro')
  await all(tabs, t => consent(t))
  await phase(tabs, 'r-inv1')
  await all(tabs, async t => {
    const bodies = t.net.filter(r => r.url.includes('/api/')).map(r => r.body || '')
    const frames = t.ws.map(f => f.data || '')
    assert(!/SENTINEL_EV(TEXT|CHAT|REC|IMGCAP|TRANSCRIPT)/.test([...bodies, ...frames].join('')), '조사 전 증거 노출')
  })
  await all(tabs, async (t, i) => {
    const initial = (await state(t)).investigation.chargesLeft
    assert.equal(initial, n === 6 ? 3 : 2)
    await checkLayout(t)
    await press(t, { tag: 'button', exact: '이 장소 조사하기', nth: i % 4 })
    await has(t, '.inv-confirm')
    await checkLayout(t)
    await press(t, btn('조사 확정'))
    await wait(async () => (await state(t)).investigation?.chargesLeft === initial - 1, '조사 차감')
    assert((await state(t)).evidence.mine.length > 0, '개인 증거 없음')
  })
  const card = (await state(host)).evidence.mine[0]
  assert(!(await state(guests[0])).evidence.mine.some(c => c.ref === card.ref), '공개 전 타인 증거 노출')
  await press(host, '.inv-found button')
  await press(host, btn('공용 증거함에 공개'))
  await press(host, btn('공개하기'))
  await all(tabs, t => wait(async () => (await state(t)).evidence.shared.some(c => c.ref === card.ref), '공유 반영'))
  await phase(tabs, 'r-talk1', 30000)
  await all(tabs.slice(0, 3), async t => {
    await press(t, { tag: '.gm-nav [role=tab]', text: '증거함' })
    await has(t, '.eb-item-toggle')
    await checkLayout(t)
    await press(t, '.eb-item-toggle')
    await has(t, '[role=dialog] .eb-doc-meta')
    await checkLayout(t)
    await press(t, '.cf-sheet [aria-label="닫기"]')
    await press(t, { tag: '[role=tab]', exact: '진행' })
  })
  await all(tabs, t => consent(t))
  await phase(tabs, 'r-inv2')
  await all(tabs, async t => {
    const s = await state(t)
    assert.equal(s.investigation.chargesLeft, 2)
    assert(s.evidence.mine.length > 0)
    await consent(t, true)
  })
  await phase(tabs, 'r-talk2')
  await phase(tabs, 'r-vote')
  await all(tabs, checkLayout)
  const guilty = tabs.find(t => t.cid === host.culprit)
  const other = tabs.find(t => t !== guilty)
  const primary = n === 5 ? other : guilty
  const choice = t => t === primary ? (primary === guilty ? other : guilty) : primary
  const tie = n === 4
  const spectators = tabs.filter(t => t !== guilty && t !== other)
  const target = t => tie && t === spectators[0] ? other : choice(t)
  await vote(host, target(host))
  await visible(host, '투표 완료')
  await all(guests, async t => {
    const v = (await state(t)).vote
    assert(v.votedCount === 1 && !v.youVoted && !v.youTarget && !v.counts, '비밀 투표 상태 오류')
  })
  console.log('종료 전 검사 대상', (await all(tabs, t => scan(t))).reduce((a, v) => a + v, 0))
  await all(guests, t => vote(t, target(t)))
  if (tie) {
    await wait(async () => (await state(host)).phase?.stage === 'revote_discussion', '동률 재토론')
    await all(tabs, t => wait(async () => (await state(t)).vote?.voteRound === 2, '재투표', 18000))
    mark('4인 동률 재투표')
    await all(tabs, t => vote(t, choice(t)))
  }
  await all(tabs, async t => {
    await wait(async () => (await state(t)).room.status === 'FINISHED', '게임 종료', 20000)
    const s = await state(t)
    assert(s.result.final && s.result.winner === (n === 5 ? 'culprit' : 'suspects') && s.result.accusedId === primary.cid)
    await visible(t, '사건의 진상')
    for (let i = 0; i < 8 && !(await t.text()).includes('내 엔딩'); i++) {
      await checkLayout(t)
      await press(t, { tag: 'button', text: '다음:' })
    }
    await visible(t, '내 엔딩')
    t.checked = await scan(t, true)
    await checkLayout(t)
    assert.equal(t.errors.length, 0, '처리되지 않은 브라우저 예외')
    assert.equal(t.net.filter(r => r.url.includes('/api/') && r.status >= 400).length, 0, 'API 오류')
  })
  console.log(n + '인 완료, 레이아웃 검사', tabs.reduce((a, t) => a + t.measures, 0),
    '터치 대상 누적', tabs.reduce((a, t) => a + t.touchCount, 0),
    '종료 이전 응답 및 프레임', tabs.reduce((a, t) => a + t.checked, 0))
  await all(tabs, t => b.closeTab(t.name))
}

try {
  await start()
  for (const n of sizes) await run(n)
} catch (e) {
  console.error('실패 단계', stage, e.name, '검사 위치', e.stack?.match(/multiplayer_smoke\.mjs:(\d+)/)?.[1],
    'HTTP 오류', [...b.tabs.values()].flatMap(t => t.net.filter(r => r.status >= 400).map(r => r.status)))
  process.exitCode = 1
} finally {
  const results = await Promise.allSettled([b.cdp ? b.quit() : stopChild(b.chrome?.proc), ...children.map(stopChild)])
  if (results.some(r => r.status === 'rejected')) process.exitCode = 1
  if (path.dirname(out) === path.resolve(os.tmpdir()) && path.basename(out).startsWith('cf-multi-'))
    fs.rmSync(out, { recursive: true, force: true, maxRetries: 8, retryDelay: 300 })
  if (children.length) await checkPorts()
}

// node tools/browser_e2e/tunnel_smoke.mjs <합성 전용 QA 서버 주소>
// 서버를 시작하지 않는다. 실험용 방 하나를 만들고 4개의 격리된 Chrome 세션으로 진행한다.
import { createRequire } from 'node:module'
import { once } from 'node:events'
import { createServer } from 'node:net'
import { Browser, sleep, stopChild } from './cdp.mjs'

const qr = createRequire(new URL('../../frontend/package.json', import.meta.url))('qrcode')
const browser = new Browser()
const all = (tabs, fn) => Promise.all(tabs.map(fn))
const button = exact => ({ tag: 'button', exact })
let stage = '주소 확인'
function mark(s) { stage = s; console.log(s) }
function check(ok) { if (!ok) throw new Error('검사 실패') }
async function until(test, ms = 25000) {
  const end = Date.now() + ms
  do {
    if (await test()) return
    await sleep(200)
  } while (Date.now() < end)
  throw new Error('시간 초과')
}

async function preflight() {
  const url = new URL(process.argv[2])
  check(!url.username && !url.password && url.pathname === '/' && !url.search && !url.hash)
  check((url.protocol === 'https:' && !url.port && /^[a-z0-9-]+\.trycloudflare\.com$/.test(url.hostname)) ||
    (url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname) && url.port))
  mark('합성 전용 목록 확인')
  const get = async path => {
    const r = await fetch(url.origin + path, { redirect: 'error', signal: AbortSignal.timeout(20000) })
    check(r.ok && r.headers.get('content-type')?.includes('application/json'))
    return r.json()
  }
  const entries = await get('/api/scenarios')
  check(Array.isArray(entries) && entries.length === 2)
  for (const id of ['syn-location', 'syn-puzzle']) {
    const s = entries.find(entry => entry.id === id)
    check(s && s.availability === 'available' && s.publicSynopsis.startsWith('PUBLICMARK_SYNOPSIS'))
    check(s.supportedPlayers.length === 1 && s.supportedPlayers[0] === 4)
  }
  mark('공개 URL 확인')
  check((await get('/api/config')).publicBaseUrl === url.origin)
  return url.origin
}

async function open(name, dest) {
  const t = await browser.tab(name)
  t.captureBodies = false
  await t.viewport(360, 740)
  await t.goto(dest)
  check(await t.eval('location.origin') === new URL(dest).origin)
  return t
}
async function tap(t, sel) {
  await until(async () => {
    const r = await t.rect(sel)
    return r && !r.disabled && r.w > 0 && r.h > 0
  })
  await sleep(350)
  await t.tap(sel)
}
async function verifyQR(t, value) {
  // 실제 렌더링된 QR의 모든 검정 모듈 위치와 크기를 URL로부터 재생성한 행렬과 대조한다.
  await t.waitFor('!!document.querySelector("svg.cf-qr path")', 20000)
  const { data, size } = qr.create(value, { errorCorrectionLevel: 'M' }).modules
  const matrix = await t.eval(`(() => {
    const svg = document.querySelector('svg.cf-qr')
    const rect = svg.getBoundingClientRect()
    return [svg.viewBox.baseVal.width, rect.width, rect.height, svg.querySelector('path').getAttribute('d')]
  })()`)
  check(matrix[0] === size + 4 && matrix[1] > 0 && matrix[1] === matrix[2])
  let d = ''
  for (let i = 0; i < data.length; i++) {
    if (data[i]) d += 'M' + (i % size + 2) + ' ' + (Math.floor(i / size) + 2) + 'h1v1h-1z'
  }
  check(d && d === matrix[3])
}
async function lobby(t, nick, create) {
  const field = 'input[maxlength="12"]'
  await t.waitFor('!!document.querySelector(\'input[maxlength="12"]\')', 20000)
  await t.rect(field)
  await sleep(350)
  await t.type(field, nick)
  check(await t.eval('document.querySelector(\'input[maxlength="12"]\').value') === nick)
  await tap(t, button(create ? '방 만들기' : '참가'))
  await tap(t, button('건너뛰기'))
  await tap(t, button('준비 완료'))
  await t.waitFor('document.body.innerText.includes("준비 취소")', 20000)
}
function lastState(t) {
  for (let i = t.ws.length - 1; i >= 0; --i) {
    if (t.ws[i].event !== 'frame') continue
    const frame = JSON.parse(t.ws[i].data)
    if (frame.type === 'state') return frame.payload
  }
}
async function synced(tabs, predicate) {
  await all(tabs, t => until(() => {
    const s = lastState(t)
    return s && predicate(s)
  }))
}
async function advance(tabs, id, investigate = false) {
  mark('전원 동의 · ' + id)
  await synced(tabs, s => s.phase?.roundId === id && s.roundReady && !s.roundReady.you)
  await all(tabs, async t => {
    await tap(t, '.gm-action > button')
    if (investigate) await tap(t, { tag: 'button', text: '그래도 ' })
  })
}
async function asset(t, code, path, status) {
  check(path.startsWith('/api/rooms/' + code + '/assets/evidence/'))
  const ok = await t.fn(async (code, path, status) => {
    const { token } = JSON.parse(localStorage.getItem('crimefile:' + code))
    const r = await fetch(path, { redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(15000),
      headers: { Authorization: 'Bearer ' + token } })
    if (r.status !== status) return false
    if (status === 404) return r.headers.get('content-type')?.includes('application/json') && (await r.json()).error.code === 'not_found'
    return r.headers.get('cache-control')?.includes('no-store') && r.headers.get('content-type')?.startsWith('image/') && (await r.blob()).size > 0
  }, code, path, status)
  check(ok)
}

async function run() {
  const base = await preflight()
  mark('모바일 Chrome 4세션 · 서비스 QR')
  const probe = createServer().listen(0, '127.0.0.1')
  await once(probe, 'listening')
  const port = probe.address().port
  await new Promise(done => probe.close(done))
  await browser.start({ port })
  const host = await open('host', base)
  await verifyQR(host, base)
  mark('방 생성 · 초대 QR 및 링크')
  await host.goto(base + '/episodes/syn-location')
  await tap(host, 'label.cf-chip:has(input[value="4"])')
  await lobby(host, '연습방장', true)
  const code = await host.eval('document.querySelector(".cf-code").innerText.trim()')
  check(/^[A-Z0-9]{4,12}$/.test(code))
  const invite = await host.eval('document.querySelector(".cf-url").textContent.trim()')
  check(invite === base + '/r/' + code)
  await verifyQR(host, invite)
  mark('링크 참가 · 대기실 실시간 동기화')
  const guests = await all(['guest1', 'guest2', 'guest3'], async (name, i) => {
    const t = await open(name, invite)
    await lobby(t, '테스터' + (i + 1), false)
    return t
  })
  const tabs = [host, ...guests]
  await synced(tabs, s => s.players.length === 4 && s.players.every(p => p.ready && p.connected))
  check(tabs.every(t => lastState(t).room.joinUrl === invite))
  check(new Set(tabs.map(t => lastState(t).you.playerId)).size === 4)
  await tap(host, button('게임 시작'))
  mark('역할 확인 · 전원 동의')
  await synced(tabs, s => s.phase?.roundId === 'r-read')
  check(new Set(tabs.map(t => lastState(t).you.characterId)).size === 4)
  await all(tabs, async t => {
    await tap(t, button('역할 열기'))
    await t.waitFor('!!document.querySelector(".gm-script")', 20000)
    await tap(t, button('가리기'))
  })
  for (const id of ['r-read', 'r-brief', 'r-intro']) await advance(tabs, id)
  mark('조사 · 개인 증거 원문과 이미지 권한')
  await synced(tabs, s => s.phase?.roundId === 'r-inv1')
  const player = tabs[1]
  await tap(player, button('이 장소 조사하기'))
  await tap(player, button('조사 확정'))
  await synced([player], s => s.evidence?.mine.some(c => c.content.image))
  const before = lastState(player)
  const image = before.evidence.mine.find(c => c.content.image)
  check(before.investigation.chargesLeft === 1)
  await synced(tabs, s => s.version >= before.version)
  await asset(player, code, image.content.image.url, 200)
  await all([host, tabs[2], tabs[3]], async t => {
    check(t.ws.every(w => w.event !== 'frame' || (!w.data.includes(image.ref) && !w.data.includes('SENTINEL_EVIMGCAP'))))
    await asset(t, code, image.content.image.url, 404)
  })
  mark('한 좌석 연결 종료 · 같은 세션 복귀')
  check(!player.errors.length)
  await browser.closeTab(player.name)
  const connected = s => s.players.find(p => p.playerId === before.you.playerId)?.connected
  await synced([host], s => connected(s) === false)
  tabs[1] = await open(player.name, invite)
  await synced(tabs, s => connected(s) === true && s.phase?.roundId === 'r-inv1')
  const after = lastState(tabs[1])
  check(after.you.playerId === before.you.playerId && after.you.characterId === before.you.characterId)
  check(after.evidence.mine.some(c => c.ref === image.ref) && after.investigation.chargesLeft === 1)
  mark('조사·토론 동기화')
  await advance(tabs, 'r-inv1', true)
  await advance(tabs, 'r-talk1')
  await advance(tabs, 'r-inv2', true)
  await advance(tabs, 'r-talk2')
  mark('비밀 투표 · 결과와 엔딩')
  await synced(tabs, s => s.vote?.voteRound === 1)
  const cast = lastState(host).players
  async function vote(t) {
    const s = lastState(t)
    const target = cast.find(p => p.characterId !== s.you.characterId)
    check(target && !s.vote.candidates.includes(s.you.characterId))
    await tap(t, { tag: 'label.vp-card', text: target.publicName })
    await tap(t, button('투표하기'))
    await tap(t, button('투표 확정'))
  }
  await vote(host)
  await synced(tabs.slice(1), s => s.vote?.votedCount === 1)
  for (const t of tabs.slice(1)) {
    const vote = lastState(t).vote
    check(!vote.youVoted && !vote.youTarget && !vote.counts)
  }
  await all(tabs.slice(1), vote)
  await synced(tabs, s => s.room.status === 'FINISHED' && s.result?.final && s.result.truth)
  await all(tabs, async t => {
    const socketOrigin = base.replace(/^http/, 'ws')
    check(t.ws.some(w => w.event === 'created' && new URL(w.url).origin === socketOrigin))
    for (const frame of t.ws) {
      if (frame.event !== 'frame') continue
      const state = JSON.parse(frame.data).payload
      if (state?.room?.status === 'FINISHED') continue
      check(!state?.result?.truth && !/SENTINEL_(MOTIVE|TRUTH|TIMELINE|KEYEXPL|ENDING)/.test(frame.data))
    }
    const result = lastState(t).result
    check(result.accusedId === cast[0].characterId && result.winner === (result.accusedId === result.culpritId ? 'suspects' : 'culprit'))
    await t.waitFor('document.body.innerText.includes("사건의 진상")', 20000)
    for (let i = 0; i < 8 && !(await t.text()).includes('내 엔딩'); ++i) await tap(t, { tag: 'button', text: '다음:' })
    check((await t.text()).includes('내 엔딩') && !t.errors.length)
    check(await t.eval('innerWidth === 360 && document.documentElement.scrollWidth <= innerWidth + 1'))
  })
  console.log('4인 합성 검증 통과 · QR 2건 · 권한 거부 3건 · 재접속 1건 · 엔딩 4건 · 미처리 예외 0건')
}

try {
  await run()
} catch (e) {
  // 원문, 토큰, 방 코드와 URL은 오류에도 출력하지 않는다.
  console.error('실패 단계', stage, '검사 위치', e.stack?.match(/tunnel_smoke\.mjs:(\d+)/g)?.slice(0, 3))
  for (const t of browser.tabs.values()) {
    console.error(t.name, 'POST 상태', t.net.filter(r => r.method === 'POST').map(r => r.status),
      'HTTP 오류', t.net.filter(r => r.status >= 400).map(r => r.status),
      '수신 프레임', t.ws.filter(w => w.event === 'frame').length, '예외', t.errors.length)
  }
  process.exitCode = 1
} finally {
  if (browser.cdp) await browser.quit()
  else await stopChild(browser.chrome?.proc)
}

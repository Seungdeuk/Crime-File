// Caddy(HTTPS) 뒤의 실제 빌드를 헤드리스 Chrome 으로 열어 CSP 위반·콘솔 오류·QR·blob 이미지·WSS 를 확인한다.
// 직접 실행하지 말고 `browser_check.py` 로 실행한다 (스택 기동 + NODE_EXTRA_CA_CERTS 설정).
// 인증서 오류 무시는 이 임시 프로필의 헤드리스 Chrome 에만 적용한다.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { randomUUID } from 'node:crypto'
import { Browser, Cdp, CHROME, sleep } from '../browser_e2e/cdp.mjs'

const [base, scenario, shotDir, debugPort = '8261'] = process.argv.slice(2)
const out = { checks: {}, violations: [], consoleErrors: [] }

async function api(method, p, token, body) {
  const headers = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (body) headers['Content-Type'] = 'application/json'
  const r = await fetch(base + p, { method, headers, body: body && JSON.stringify({ requestId: randomUUID(), ...body }) })
  if (!r.ok) throw new Error(`${method} ${p} ${r.status} ${await r.text()}`)
  return r.json()
}

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'cf-deploy-chrome-'))
const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${profile}`,
  '--ignore-certificate-errors', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync',
  '--disable-background-networking', '--no-proxy-server', '--mute-audio', 'about:blank'], { stdio: 'ignore' })
const b = new Browser()
try {
  let version
  for (let i = 0; i < 100 && !version; i++) {
    try { version = await (await fetch(`http://127.0.0.1:${debugPort}/json/version`)).json() } catch { await sleep(100) }
  }
  b.chrome = { proc, profile }
  b.cdp = await new Cdp(version.webSocketDebuggerUrl).connect()
  const t = await b.tab('host')
  await t.send('Page.addScriptToEvaluateOnNewDocument', { source:
    `window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+e.blockedURI.slice(0,40)))` })
  await t.viewport(390, 844)
  const collect = async () => out.violations.push(...(await t.eval('window.__csp.splice(0)')))
  const waitFor = async (expr, ms = 20000) => {
    for (let i = 0; i < ms / 200; i++) { if (await t.eval(expr)) return true; await sleep(200) }
    return false
  }
  const text = () => t.eval('document.body.innerText')

  await t.goto(base + '/')
  out.checks.homeRenders = await waitFor(`document.querySelector('#root').innerText.length > 20`)
  out.checks.secureContext = await t.eval('window.isSecureContext')
  await collect()

  const host = await api('POST', '/api/rooms', null, { scenarioId: scenario, players: 4, nickname: '방장' })
  const code = host.roomCode
  const others = []
  for (let i = 1; i < 4; i++) others.push(await api('POST', `/api/rooms/${code}/join`, null, { nickname: `참가자${i}` }))
  await t.eval(`localStorage.setItem('crimefile:${code}', ${JSON.stringify(JSON.stringify({ token: host.token, playerId: host.playerId, seatNo: host.seatNo }))})`)
  await t.goto(`${base}/r/${code}`)
  out.checks.lobbyRenders = await waitFor(`document.body.innerText.includes('${code}')`)
  // QR 은 접혀 있으면 버튼을 눌러 펼친다
  await t.eval(`[...document.querySelectorAll('button,summary')].filter(e=>/QR/i.test(e.innerText)).forEach(e=>e.click())`)
  out.checks.qrRendered = await waitFor(`(()=>{const q=document.querySelector('.cf-qr');if(!q)return false;const r=q.getBoundingClientRect();return r.width>=100&&r.height>=100&&(q.tagName.toLowerCase()==='svg'?!!q.querySelector('path')?.getAttribute('d'):q.naturalWidth>0)})()`, 10000)
  await t.shot(path.join(shotDir, 'lobby.png'))
  await collect()

  const all = [host, ...others]
  for (const p of all) await api('POST', `/api/rooms/${code}/ready`, p.token, { ready: true })
  await api('POST', `/api/rooms/${code}/start`, host.token, {})
  const state = () => api('GET', `/api/rooms/${code}/state`, host.token)

  // 이미지: 화면의 모든 <img> 를 모아 blob: 로 디코딩되었는지 본다. 각 단계에서 보이는 버튼·탭을 눌러 본다.
  const blobSeen = new Set()
  const brokenImgs = new Set()
  const sweep = async () => {
    const imgs = await t.eval(`[...document.images].map(i=>({s:i.src.slice(0,200),ok:i.complete&&i.naturalWidth>0,done:i.complete}))`)
    for (const i of imgs) { if (i.ok && i.s.startsWith('blob:')) blobSeen.add(i.s); if (i.done && !i.ok) brokenImgs.add(i.s.slice(0, 12)) }
    await collect()
  }
  const poke = async () => {
    const labels = /역할|카드|보기|열기|증거|공용|장소|단서|지도|사진|탭|정보|인물/
    const n = await t.eval(`[...document.querySelectorAll('[role=tab],button,summary')].length`)
    for (let k = 0; k < Math.min(n, 30); k++) {
      await t.eval(`(()=>{const e=[...document.querySelectorAll('[role=tab],button,summary')][${k}];if(e&&!e.disabled&&(e.getAttribute('role')==='tab'||${labels}.test(e.innerText||e.getAttribute('aria-label')||'')))e.click()})()`)
      await sleep(250)
      await sweep()
    }
  }
  let investigated = false
  const rounds = new Set()
  const end = Date.now() + 150000
  while (Date.now() < end) {
    const s = await state()
    if (s.room.status !== 'RUNNING') break
    if (!rounds.has(s.phase.roundId)) {
      rounds.add(s.phase.roundId)
      await sleep(800)
      if (s.investigation) {
        for (const loc of s.investigation.locations.slice(0, s.investigation.chargesLeft))
          await api('POST', `/api/rooms/${code}/investigate`, host.token, { roundIndex: s.phase.roundIndex, locationId: loc.id })
        investigated = true
        await sleep(800)
      }
      await poke()
      if (s.investigation) await t.shot(path.join(shotDir, 'investigation.png'))
      if (s.phase.advanceMode === 'all_ready')
        for (const p of all) await api('POST', `/api/rooms/${code}/round/ready`, p.token, { roundIndex: s.phase.roundIndex })
    }
    if (investigated && blobSeen.size > 0 && s.phase.type !== 'investigation') break
    await sleep(500)
  }
  await sweep()
  out.checks.roundsSeen = [...rounds]
  out.checks.blobImagesDecoded = blobSeen.size
  out.checks.brokenImages = [...brokenImgs]
  out.checks.wsUrlIsWss = t.net.length > 0 && (await t.eval(`location.protocol`)) === 'https:'
  out.checks.wsStateFrames = t.ws.filter((f) => String(f.data).includes('"state"')).length
  out.checks.connectionTextHasPolling = /주기적 갱신/.test(await text())
  out.consoleErrors = [...t.errors.map((e) => e.text), ...t.console.filter((c) => /error/i.test(c.type) || /Content Security Policy|Refused to/i.test(c.text)).map((c) => c.text)]
    .map((s) => s.replaceAll(code, '<code>').slice(0, 200))

  // 대조: CSP 가 실제로 적용되는지 (인라인 스크립트는 차단되어야 한다)
  await t.eval(`(()=>{const s=document.createElement('script');s.textContent='window.__inline=1';document.head.appendChild(s)})()`)
  await sleep(300)
  out.checks.inlineScriptBlocked = !(await t.eval('window.__inline === 1')) && (await t.eval('window.__csp.length > 0'))
} finally {
  await b.quit().catch(() => {})
  try { proc.kill() } catch {}
}
console.log(JSON.stringify(out, null, 1))
process.exit(0)

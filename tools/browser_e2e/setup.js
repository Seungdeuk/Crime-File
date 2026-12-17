// 드라이버에 공용 도우미를 등록한다: node run.mjs setup.js
const DIR = store.scriptRoot
const AUD = fs.readFileSync(DIR + '/audit.js', 'utf8')
{ const P = Object.getPrototypeOf(await b.tab('host')); if (!P.fn) P.fn = function (f, ...args) { return this.eval(`(${f.toString()})(...${JSON.stringify(args)})`) } }
store.SHOT = path.resolve(DIR, '../../reports/browser-e2e')
fs.mkdirSync(store.SHOT, { recursive: true })
store.WIDTHS = [[360, 740], [390, 844], [768, 1024], [1280, 800]]
store.report = store.report || { screens: {}, spoiler: [], notes: [] }
store.audit = (t) => t.eval(AUD)
const dedup = (arr) => { const m = new Map(); for (const x of arr) { const k = JSON.stringify(x); m.set(k, x) } return [...m.values()] }
// 현재 화면을 4개 폭에서 측정; shotAt 에 든 폭만 스크린샷을 저장한다 (파일명 <name>-<width>.png)
store.snap = async (t, name, { shotAt = [], full = false, note = '' } = {}) => {
  const res = {}
  for (const [w, h] of store.WIDTHS) {
    await t.viewport(w, h)
    await sleep(350)
    const a = await store.audit(t)
    a.small = dedup(a.small); a.lowContrast = dedup(a.lowContrast)
    res[w] = { hscroll: a.hscroll, scrollW: a.scrollW, small: a.small, smallInputs: a.smallInputs, lowContrast: a.lowContrast, unnamed: a.unnamed, clipped: a.clipped, overflowEls: a.overflowEls }
    if (shotAt.includes(w)) await t.shot(`${store.SHOT}/${name}-${w}.png`, { full })
  }
  store.report.screens[name] = { ...res, note }
  const sum = Object.entries(res).map(([w, a]) => `${w}:${a.hscroll ? 'HSCROLL ' : ''}small=${a.small.length} inp=${a.smallInputs.length} lowC=${a.lowContrast.length} unn=${a.unnamed.length} clip=${a.clipped.length}`).join(' | ')
  return `${name}: ${sum}`
}
const SOL = /SENTINEL_(MOTIVE|TRUTH|TIMELINE|KEYEXPL|ENDING)/
const RAW = ['ev-smoking-gun', 'ev-culprit-hint', 'ev-atrium', 'ev-vault', 'pu-hidden-twist', 'pu-final-push', 'pu-bravo-extra', 'decisive-photo', 'plain-photo', 'private/', 'pointsTo', 'mandatoryRevealBy', 'availableRounds', '_detail.png', 'isCulprit']
// 스포일러 검사: DOM 텍스트 + 이후 네트워크 본문 + WS 프레임. cid=내 캐릭터, finished=결과 전체 공개 여부
store.last = store.last || {}
store.scan = async (t, stage, { cid, culprit, finished = false, since } = {}) => {
  await sleep(500)
  since = since ?? store.last[t.name] ?? 0
  store.last[t.name] = Date.now() - t.t0
  const dom = await t.text()
  const nets = t.net.filter((r) => r.t >= since && r.body).map((r) => ({ where: `${r.method} ${r.url.replace(/^https?:\/\/[^/]+/, '')}`, text: r.body }))
  const wsf = t.ws.filter((f) => f.event === 'frame' && f.t >= since).map((f) => ({ where: 'ws', text: f.data }))
  const srcs = [{ where: 'DOM', text: dom }, ...nets, ...wsf]
  const viol = []; const toks = new Set()
  for (const s of srcs) {
    for (const tok of new Set(s.text.match(/SENTINEL_[A-Z0-9_]+/g) || [])) {
      toks.add(tok)
      const m = tok.match(/^SENTINEL_(ROLE|SECRET|PU|REL)_V\d_([A-Z]+)/)
      if (SOL.test(tok) && !finished) viol.push(`${s.where}: ${tok} (진상 센티널, 종료 전)`)
      if (tok.startsWith('SENTINEL_CULPRITBRIEF') && cid !== culprit) viol.push(`${s.where}: ${tok} (범인 브리프를 비범인에게)`)
      if (m && cid && m[2].toLowerCase() !== cid && !tok.includes('_PUBLIC')) viol.push(`${s.where}: ${tok} (타인 개인정보)`)
    }
    for (const f of RAW) if (s.text.includes(f)) viol.push(`${s.where}: 원본 조각 '${f}'`)
  }
  const out = { stage, tokens: [...toks].sort(), violations: [...new Set(viol)], srcCount: srcs.length }
  store.report.spoiler.push(out)
  return out
}
// UI 로 방 만들기: 시나리오 제목 일부, 인원, 닉네임. 성공하면 방 코드 반환
store.createRoom = async (t, titlePart, n, nick) => {
  await t.goto('http://localhost:5173/')
  await t.click({ tag: 'label', text: titlePart })
  await t.click({ tag: 'label', text: n + '명' })
  await t.type('input:not([type=radio])', nick)
  await t.click({ exact: '방 만들기', tag: 'button[type=submit]' })
  await t.waitFor("location.pathname.startsWith('/r/')", 8000)
  return (await t.eval('location.pathname')).split('/').pop()
}
store.consent = async (names) => { for (const n of names) { const t = await b.tab(n); await t.viewport(390, 844); await t.click({ text: '다음 단계로 진행 동의', tag: 'button' }); await sleep(200) } }
store.phase = async (t) => (await t.text()).split(String.fromCharCode(10)).slice(0, 14).join(' / ')
store.waitText = async (t, txt, ms = 60000) => { await t.waitFor(`document.body.innerText.includes(${JSON.stringify(txt)})`, ms); await sleep(500) }
store.quick = async (t, name) => { const a = await store.audit(t); const dd = (x) => [...new Map(x.map((y) => [JSON.stringify(y), y])).values()]; a.small = dd(a.small); a.lowContrast = dd(a.lowContrast); store.report.screens[name] = store.report.screens[name] || {}; store.report.screens[name]['q' + a.innerW] = a; return `${name}@${a.innerW}: ${a.hscroll ? 'HSCROLL ' : ''}small=${a.small.length} inp=${a.smallInputs.length} lowC=${a.lowContrast.length} unn=${a.unnamed.length}` }
store.api = async (t, code, path, init = {}) => { const ls = await t.ls(); const tok = JSON.parse(ls['crimefile:' + code]).token; const r = await fetch('http://localhost:8000/api/rooms/' + code + '/' + path, { ...init, headers: { Authorization: 'Bearer ' + tok, 'content-type': 'application/json', ...(init.headers || {}) } }); return r.json() }
store.me = () => ({})
return 'setup ok'

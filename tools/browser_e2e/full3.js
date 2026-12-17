const H = await b.tab('host'), G = await b.tab('guest'); const out = []; const CODE = store.code
const log = (m) => { out.push(m) }
await H.viewport(390, 844); await G.viewport(390, 844)
H.clearLogs(); G.clearLogs()
const vote = async (t, name) => { await t.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {}); await t.click({ tag: 'label', text: name }); await sleep(300); await t.click({ text: '투표하기', tag: 'button' }); await sleep(500); await t.click({ exact: '투표 확정' }); await sleep(600) }
await vote(G, 'Cal Charlie'); await vote(H, 'Alex Alpha')
// 결과 단계 관찰: 변화 때마다 기록
const seen = new Set(); let shots = 0; const t0 = Date.now(); const viol = []
const solTok = (s) => new Set(s.match(/SENTINEL_(MOTIVE|TRUTH|TIMELINE|KEYEXPL|ENDING)[A-Z0-9_]*/g) || [])
const netTok = (t) => { const s = new Set(); for (const r of t.net) for (const k of solTok(r.body || '')) s.add(k); for (const f of t.ws) for (const k of solTok(f.data || '')) s.add(k); return s }
while (Date.now() - t0 < 40000) {
  const txt = await H.text(); const key = txt.length + ':' + txt.slice(0, 400) + (txt.match(/SENTINEL_[A-Z_0-9]+/g) || []).length
  if (!seen.has(key)) {
    seen.add(key)
    const dom = solTok(txt); const net = netTok(H)
    const missing = [...dom].filter((x) => !net.has(x))
    if (missing.length) viol.push({ missing, at: Date.now() - t0 })
    const st = await store.api(H, CODE, 'state')
    log(`t=${Date.now() - t0} status=${st.room.status} step=${st.result?.step} final=${st.result?.final} dom-sol=${dom.size} head=${txt.split(String.fromCharCode(10)).filter(Boolean).slice(0, 8).join('/').slice(0, 140)}`)
    if (shots < 8) { await H.shot(`${store.SHOT}/result-step${shots}-390.png`); shots++ }
  }
  await sleep(500)
  if (txt.includes('복구 코드') && (await store.api(H, CODE, 'state')).room.status === 'FINISHED' && Date.now() - t0 > 12000) break
}
log('violations (DOM 진상 센티널이 서버 응답에 없음): ' + JSON.stringify(viol))
return out

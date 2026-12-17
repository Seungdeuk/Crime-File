const out = []; const CODE = store.codeC
const banner = async (t) => (await t.text()).split(String.fromCharCode(10)).filter((l) => /연결|오프라인|재접속|폴링|끊|불안정|네트워크|서버|실시간/.test(l)).slice(0, 8).join(' | ')
const P = await b.tab('poll', { context: 'host' }); await P.viewport(390, 844); await P.blockWebSocket()
await P.goto('http://localhost:5173/r/' + CODE); await sleep(4000)
out.push('ws-blocked: ' + await banner(P))
const n0 = P.net.filter((r) => r.url.includes('/state')).length; await sleep(8000)
out.push('state polls in 8s: ' + (P.net.filter((r) => r.url.includes('/state')).length - n0))
await P.shot(store.SHOT + '/polling-fallback-390.png')
out.push(await store.snap(P, 'conn-polling-fallback', { shotAt: [] })); await P.viewport(390, 844)
out.push((await P.text()).slice(0, 250))
return out

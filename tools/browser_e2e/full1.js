const H = await b.tab('host'), G = await b.tab('guest'); const out = []; const CODE = store.code
const log = (m) => { out.push(m) }
await H.viewport(390, 844); await G.viewport(390, 844)
H.clearLogs(); G.clearLogs(); store.last = {}
const sh = await store.api(H, CODE, 'state'), sg = await store.api(G, CODE, 'state')
const oh = { cid: sh.you.characterId, culprit: 'charlie' }, og = { cid: sg.you.characterId, culprit: 'charlie' }
log(`host=${oh.cid} guest=${og.cid}`)
const scan = async (name) => { const a = await store.scan(H, 'H:' + name, oh), c = await store.scan(G, 'G:' + name, og); if (a.violations.length || c.violations.length) log('VIOLATION ' + name + ' ' + JSON.stringify([a.violations, c.violations])) }
log(await store.quick(H, 'g1-role_read')); await scan('role_read')
await store.consent(['host', 'guest']); await sleep(2000)
await store.waitText(H, 'MC_BRIEF', 15000); log(await store.quick(H, 'g1-brief')); await scan('brief')
await store.waitText(H, 'MC_INTRO', 30000); log(await store.quick(H, 'g1-intro')); await scan('intro')
await store.consent(['host', 'guest']); await sleep(2000)
await store.waitText(H, 'MC_INV1', 15000); log(await store.quick(H, 'g1-inv1')); await scan('inv1-start')
// 조사: host atrium(0), guest garden
await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {}); await G.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
await H.click({ text: '이 장소 조사하기', nth: 0 }); await sleep(500); await H.click({ exact: '조사 확정' }); await sleep(1000)
await G.click({ text: '이 장소 조사하기', nth: 2 }); await sleep(500); await G.click({ exact: '조사 확정' }); await sleep(1000)
log(await store.quick(H, 'g1-inv1-after')); await scan('inv1-after')
// 타이머 만료로 talk1 로 전환 (동의 없이)
await store.waitText(H, 'MC_TALK1', 60000); log('timer expiry -> talk1 OK'); log(await store.quick(H, 'g1-talk1')); await scan('talk1')
return out

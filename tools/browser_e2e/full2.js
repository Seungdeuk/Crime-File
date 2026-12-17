const H = await b.tab('host'), G = await b.tab('guest'); const out = []; const CODE = store.code
const log = (m) => { out.push(m) }
const sh = await store.api(H, CODE, 'state'), sg = await store.api(G, CODE, 'state')
const oh = { cid: sh.you.characterId, culprit: 'charlie' }, og = { cid: sg.you.characterId, culprit: 'charlie' }
const scan = async (name) => { const a = await store.scan(H, 'H:' + name, oh), c = await store.scan(G, 'G:' + name, og); if (a.violations.length || c.violations.length) log('VIOLATION ' + name + ' ' + JSON.stringify([a.violations, c.violations])) }
await store.consent(['host', 'guest']); await sleep(2000)
await store.waitText(H, 'MC_INV2', 15000); log(await store.quick(H, 'g1-inv2')); await scan('inv2-start')
for (const t of [H, G]) { await t.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {}) }
await H.click({ text: '이 장소 조사하기', nth: 3 }); await sleep(500); await H.click({ exact: '조사 확정' }); await sleep(900)
await G.click({ text: '이 장소 조사하기', nth: 1 }); await sleep(500); await G.click({ exact: '조사 확정' }); await sleep(900)
log(await store.quick(H, 'g1-inv2-after')); await scan('inv2-after')
await store.consent(['host', 'guest']); await sleep(2000)
await store.waitText(H, 'MC_TALK2', 15000); log(await store.quick(H, 'g1-talk2')); await scan('talk2')
log('role card shows private update? host: ' + (await H.text()).includes('SENTINEL_PU'))
await store.waitText(H, 'MC_VOTE', 60000); log('timer expiry -> vote OK'); await scan('vote')
await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
log(await store.snap(H, 'vote-panel', { shotAt: [360, 390, 768, 1280] }))
await H.viewport(390, 844)
return out

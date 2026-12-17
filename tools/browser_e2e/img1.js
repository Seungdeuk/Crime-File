const H = await b.tab('host'); await H.viewport(390, 844); const out = []; const CODE = store.code2
await H.waitFor("document.body.innerText.includes('4/4명')", 20000); await sleep(600)
await H.click({ exact: '준비 완료' }); await sleep(900); await H.click({ exact: '게임 시작' }); await sleep(1500)
await H.click({ text: '다음 단계로 진행 동의', tag: 'button' }); await sleep(800)
await store.waitText(H, 'MC_INTRO', 40000)
await H.click({ text: '다음 단계로 진행 동의', tag: 'button' }); await sleep(800)
await store.waitText(H, 'MC_INV1', 20000)
const a = H.net.filter((r) => r.url.includes('/assets/')).map((r) => `${r.t} ${r.status} ${r.url.replace(/^https?:\/\/[^/]+\/api\/rooms\/[A-Z0-9]+/, '')}`)
out.push('assets before investigating: ' + JSON.stringify(a))
const stBefore = JSON.stringify(await store.api(H, CODE, 'state'))
out.push('state has detail/private url before? ' + /detail|private/.test(stBefore) + ' | urls in state: ' + JSON.stringify((stBefore.match(/\/api\/rooms\/[A-Z0-9]+\/assets\/[^"]+/g) || []).map((u) => u.replace(/^\/api\/rooms\/[A-Z0-9]+/, ''))))
await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
const tInv = Date.now() - H.t0
await H.click({ text: '이 장소 조사하기', nth: 0 }); await sleep(500); await H.click({ exact: '조사 확정' }); await sleep(2500)
const stAfter = JSON.stringify(await store.api(H, CODE, 'state'))
out.push('urls in state after: ' + JSON.stringify((stAfter.match(/\/api\/rooms\/[A-Z0-9]+\/assets\/[^"]+/g) || []).map((u) => u.replace(/^\/api\/rooms\/[A-Z0-9]+/, ''))))
const a2 = H.net.filter((r) => r.url.includes('/assets/') && r.t >= tInv).map((r) => `+${r.t - tInv}ms ${r.status} ${r.url.replace(/^https?:\/\/[^/]+\/api\/rooms\/[A-Z0-9]+/, '')}`)
out.push('assets after investigating atrium: ' + JSON.stringify(a2))
// 증거 카드 열기 -> 이미지
await H.click({ text: 'Instant photo', nth: 0 }).catch((e) => out.push('card click fail ' + e.message)); await sleep(1500)
out.push('assets after opening card: ' + JSON.stringify(H.net.filter((r) => r.url.includes('/assets/') && r.t >= tInv + 3000).map((r) => r.status + ' ' + r.url.replace(/^https?:\/\/[^/]+\/api\/rooms\/[A-Z0-9]+/, ''))))
// 이미지 요청에 Authorization 헤더가 필요한지: 토큰 없이 접근
const urls = (stAfter.match(/\/api\/rooms\/[A-Z0-9]+\/assets\/[^"]+/g) || [])
const anon = []
for (const u of urls.slice(0, 12)) { const r = await fetch('http://localhost:8000' + u); anon.push(r.status + ' ' + u.replace(/^\/api\/rooms\/[A-Z0-9]+/, '')) }
out.push('anonymous fetch of those urls: ' + JSON.stringify(anon))
// 다른 방(타인) 토큰으로 접근
return out

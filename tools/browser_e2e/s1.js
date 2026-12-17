const t = await b.tab('host')
await t.goto('http://localhost:5173/')
const out = []
out.push(await store.snap(t, 'home', { shotAt: [360, 390, 768, 1280] }))
await t.click({ text: '상세 보기' })
await sleep(500)
out.push(await store.snap(t, 'episode-detail', { shotAt: [390, 1280] }))
// 방 만들기 폼 (홈의 폼)
await t.goto('http://localhost:5173/')
await t.click({ text: '방 만들기', tag: 'button' })
out.push(await t.text().then(x=>x.slice(0,100)))
return out

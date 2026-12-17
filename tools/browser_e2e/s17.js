const t = await b.tab('host'); const g = await b.tab('guest'); const out = []
await t.viewport(390, 844); await g.viewport(390, 844)
const timer = async (x) => (await x.text()).match(/(\d+:\d\d)\n남음/)?.[1]
// 일시정지
await t.click({ text: '일시정지 (방장)' }); await sleep(1000)
out.push('paused txt: ' + (await t.text()).split(String.fromCharCode(10)).filter(l=>/일시|재개/.test(l)).join(' | '))
const a1 = await timer(t); await sleep(3000); const a2 = await timer(t)
out.push(`timer frozen? ${a1} -> ${a2}; guest sees: ` + (await g.text()).split(String.fromCharCode(10)).filter(l=>/일시|재개/.test(l)).join(' | '))
await t.shot(store.SHOT+'/paused-390.png')
out.push(await store.snap(t, 'paused', { shotAt: [] }))
await t.click({ text: '재개' }); await sleep(1000)
const b1 = await timer(t); await sleep(2500); const b2 = await timer(t)
out.push(`resumed timer ${b1} -> ${b2}`)
// 동의 -> 취소
await t.click({ text: '다음 단계로 진행 동의', tag: 'button' }); await sleep(800)
out.push('after consent: ' + (await t.text()).match(/동의 \d \/ 5명/)?.[0] + ' btn=' + await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/동의/.test(b.innerText)).map(b=>b.innerText)))
await t.click({ text: '동의 취소', tag: 'button' }); await sleep(800)
out.push('after cancel: ' + (await t.text()).match(/동의 \d \/ 5명/)?.[0])
return out

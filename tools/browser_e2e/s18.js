const t = await b.tab('host'); const g = await b.tab('guest'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
await store.consent(['host', 'guest']); await sleep(2500)
out.push(await store.phase(t))
await t.click({ exact: '진행', tag: '[role=tab],button' }); await sleep(500)
out.push(await store.snap(t, 'investigation2-start', { shotAt: [390] }))
// 이전 장소(atrium) 재열람 포함: 2차 조사 장소 선택
out.push(await t.fn(()=>[...document.querySelectorAll('h3,h4')].map(h=>h.innerText)))
out.push(await t.text().then(x=>x.slice(0,1600)))
return out

const t = await b.tab('host'); const g = await b.tab('guest'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
await t.click({ exact: '투표 확정' }); await sleep(1200)
out.push((await t.text()).match(/\d \/ 5명 제출/)?.[0] + ' | ' + await t.fn(()=>[...document.querySelectorAll('*')].filter(e=>e.children.length==0&&/투표(했|를)|제출/.test(e.innerText||'')).map(e=>e.innerText).slice(0,5)))
// guest 투표 (echo)
await g.viewport(390,844)
await g.click({ exact: '진행', tag: '[role=tab],button' }).catch(()=>{}); await sleep(400)
await g.click({ tag: 'label', text: 'Eli Echo' }); await sleep(300)
await g.click({ text: '투표하기', tag: 'button' }); await sleep(500); await g.click({ exact: '투표 확정' }); await sleep(1500)
out.push(await store.phase(t))
return out

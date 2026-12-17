const t = await b.tab('host'); const g = await b.tab('guest'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
out.push(await store.snap(t, 'vote-panel', { shotAt: [360, 390, 768, 1280] }))
await t.viewport(390, 844)
await t.click({ tag: 'label', text: 'Eli Echo' }); await sleep(500)
out.push(await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/제출|투표|확정/.test(b.innerText)).map(b=>b.innerText+':'+b.disabled)))
await t.shot(store.SHOT+'/vote-selected-390.png')
await t.click({ text: '투표', tag: 'button' }); await sleep(800)
out.push(await t.fn(()=>[(document.querySelector('[role=dialog]')||{}).innerText, document.activeElement.tagName]))
return out

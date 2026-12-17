const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
await store.consent(['host', 'guest']); await sleep(2500)
out.push(await store.phase(t))
await t.click({ exact: '증거함', tag: '[role=tab],button' }); await sleep(900)
out.push(await store.snap(t, 'evidence-board-shared', { shotAt: [390] , full: false}))
await t.eval('window.scrollTo(0, 700)'); await sleep(300); await t.shot(store.SHOT+'/evidence-board-shared-scrolled-390.png')
out.push(JSON.stringify((await store.scan(t, 'talk2', o)).violations))
return out

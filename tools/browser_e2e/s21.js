const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
await store.waitText(t, 'MC_VOTE', 90000).catch(async()=>out.push('wait fail '+await store.phase(t)))
await t.eval('window.scrollTo(0,0)')
out.push(await store.phase(t))
out.push(await t.text().then(x=>x.slice(0,1500)))
out.push(await store.snap(t, 'vote', { shotAt: [360, 390, 768, 1280] }))
out.push(JSON.stringify((await store.scan(t, 'vote', o)).violations))
return out

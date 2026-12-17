const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
await store.waitText(t, 'MC_TALK1', 60000).catch(async()=>out.push('wait fail '+await store.phase(t)))
await sleep(1500)
out.push(await store.phase(t))
out.push(await store.snap(t, 'discussion', { shotAt: [390, 1280] }))
out.push(JSON.stringify(await store.scan(t, 'discussion1', o)))
out.push(await t.text().then(x=>x.slice(0,1500)))
return out

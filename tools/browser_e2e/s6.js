const t = await b.tab('host'); const o = { cid: 'bravo', culprit: 'echo' }; const out = []
await store.consent(['host', 'guest']); await sleep(2500)
await t.viewport(390, 844)
out.push(await store.phase(t))
out.push(await store.snap(t, 'investigation-start', { shotAt: [360, 390, 768, 1280] }))
out.push(JSON.stringify(await store.scan(t, 'investigation-start', o)))
out.push(await t.text())
return out

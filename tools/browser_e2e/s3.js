const t = await b.tab('host'); const o = { cid: 'bravo', culprit: 'echo' }; const out = []
out.push(await store.snap(t, 'briefing', { shotAt: [390], full: true }))
out.push(JSON.stringify((await store.scan(t, 'briefing', o)).violations))
await store.consent(['host', 'guest']); await sleep(2500)
out.push(await store.phase(t))
out.push(await store.snap(t, 'introduction', { shotAt: [390], full: true }))
out.push(JSON.stringify((await store.scan(t, 'introduction', o)).violations))
await store.consent(['host', 'guest']); await sleep(2500)
out.push(await store.phase(t))
out.push(await store.snap(t, 'investigation-start', { shotAt: [360, 390, 768, 1280], full: true }))
const sc = await store.scan(t, 'investigation-start', o)
out.push(JSON.stringify(sc))
return out

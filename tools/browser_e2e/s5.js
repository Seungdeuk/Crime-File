const t = await b.tab('host'); const o = { cid: 'bravo', culprit: 'echo' }; const out = []
await store.waitText(t, '용의자 자기소개', 70000).catch(async () => out.push('NO INTRO: ' + await store.phase(t)))
out.push(await store.phase(t))
out.push(await store.snap(t, 'introduction', { shotAt: [390, 1280] }))
out.push(JSON.stringify((await store.scan(t, 'introduction', o)).violations))
return out
